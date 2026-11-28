/* Bookflix service worker — shell cache-first + cover thumbnails SWR.
 * Deliberately narrow scope: /static/ assets (css/js/fonts/lib bundles) are
 * cache-first, small cover thumbnails (/cover/<id>/sm|md) are
 * stale-while-revalidate. Everything else (HTML pages, /ajax, /opds,
 * full-size covers, /download,
 * /read, /send) is left untouched and goes straight to the network, so the
 * catalog, covers and file downloads/share can never go stale or get
 * intercepted by a caching bug. The only goal here is killing the
 * "reloading from scratch" flash when relaunching from the iOS home screen
 * icon — repeat loads of the app shell come from cache instead of the LAN.
 */
'use strict';

var CACHE_NAME = 'bookflix-shell-v1';
var COVER_CACHE = 'bookflix-covers-v1';
var COVER_MAX = 1500; // ~1500 thumbnails ≈ 60 MB worst case

var trimming = false;
function trimCovers(cache) {
  if (trimming) return;
  trimming = true;
  cache.keys().then(function (keys) {
    var extra = keys.length - COVER_MAX;
    return Promise.all(keys.slice(0, Math.max(0, extra)).map(function (k) { return cache.delete(k); }));
  }).then(function () { trimming = false; }, function () { trimming = false; });
}

self.addEventListener('install', function (event) {
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (names) {
      return Promise.all(
        names
          .filter(function (name) { return name.indexOf('bookflix-shell-') === 0 && name !== CACHE_NAME; })
          .map(function (name) { return caches.delete(name); })
      );
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;

  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Cover thumbnails (/cover/<id>/sm|md): stale-while-revalidate. Served
  // from cache instantly (covers barely change) and refreshed in the
  // background, so a fixed cover shows up on the next view. Full-size
  // covers (og/lg) and everything else stay network-only.
  if (/^\/cover\/\d+\/(sm|md)$/.test(url.pathname)) {
    event.respondWith(
      caches.open(COVER_CACHE).then(function (cache) {
        return cache.match(req).then(function (cached) {
          var net = fetch(req).then(function (res) {
            if (res.ok) cache.put(req, res.clone()).then(function () { trimCovers(cache); });
            return res;
          });
          if (cached) { event.waitUntil(net.catch(function () {})); return cached; }
          return net;
        });
      })
    );
    return;
  }

  if (url.pathname.indexOf('/static/') !== 0) return;

  event.respondWith(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.match(req).then(function (cached) {
        if (cached) return cached;
        return fetch(req).then(function (res) {
          if (res.ok) cache.put(req, res.clone());
          return res;
        });
      });
    })
  );
});
