  cachedJson('/library/read-progress', function (d) {
    if (d.total == null) { // request failed and nothing cached
      var section = document.getElementById('bookflix-read-progress');
      if (section) section.hidden = true;
      return;
    }
    var percent = d.percent || 0;
    fill.style.width = Math.min(100, percent) + '%';
    text.textContent = percent + '% leído · ' + (d.read || 0) + ' de ' + (d.total || 0) + ' libros';
  });/* bookflix.js — Calibre-Web Bookflix UI interactivity */
'use strict';

document.addEventListener('DOMContentLoaded', function () {
  initPwaViewportFix();
  initCoverFade(document);
  initViewTransitions();
  initInstantSearch();
  initDetailExtras();
  initSearchKbd();
  initRowArrows();
  initSidebarStorage();
  initReadProgress();
  initReadSync();
  initHeroRead();
  initHideRead();
  loadAjaxRows();
  loadBecauseRows();
  fixDetailToolbar();
  initMobileSidebar();
  initRevealAnimations();
  initShareDownload();
  if (!initExplorer()) initLibraryInfiniteScroll();
  initCopyTitles();
});

// Re-run after CaliBlur loads book detail into modal
document.addEventListener('shown.bs.modal', function () {
  setTimeout(fixDetailToolbar, 80);
});

/* ── iOS home-screen web app: tab bar sitting too high ───────
   With black-translucent, iOS (seen on 18.7) draws the page from the top
   of the screen but sizes the layout viewport as screen minus the status
   bar, so bottom:0 sits safe-area-top px above the real bottom and iOS
   paints nothing below it. Flag that with html.bf-pwa-short so the CSS
   drops the bottom safe-area padding (re-adding the icon clears the bug). ?bfdebug=1 shows the measurements on screen. */
function initPwaViewportFix() {
  var root = document.documentElement;
  var standalone = window.navigator.standalone === true ||
    (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches);
  var debug = /[?&]bfdebug=1/.test(location.search);
  if (!standalone && !debug) return;
  if (standalone) root.classList.add('bf-standalone');

  var probe = document.createElement('div');
  probe.style.cssText = 'position:fixed;left:0;top:0;width:0;visibility:hidden;pointer-events:none;' +
    'padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)';
  document.body.appendChild(probe);
  var box = null;
  if (debug) {
    box = document.createElement('div');
    box.style.cssText = 'position:fixed;left:8px;top:40%;z-index:99999;background:rgba(0,0,0,.85);' +
      'color:#0f0;font:12px/1.4 monospace;padding:8px;border:1px solid #0f0;white-space:pre;pointer-events:none';
    document.body.appendChild(box);
  }

  function rectStr(sel) {
    var el = document.querySelector(sel);
    if (!el) return '-';
    var r = el.getBoundingClientRect();
    return Math.round(r.top) + '..' + Math.round(r.bottom) + ' h' + Math.round(r.height);
  }
  function check() {
    var cs = getComputedStyle(probe);
    var safeTop = parseFloat(cs.paddingTop) || 0;
    var safeBottom = parseFloat(cs.paddingBottom) || 0;
    var portrait = window.innerHeight >= window.innerWidth;
    var screenH = portrait ? Math.max(screen.width, screen.height) : Math.min(screen.width, screen.height);
    var gap = screenH - window.innerHeight;
    // Observed on iOS 18.7 standalone: page drawn from the top of the screen,
    // but the layout viewport is screen minus the status bar (gap == safe top),
    // so bottom-anchored fixed elements float up by exactly that amount.
    var short = standalone && safeTop > 0 && gap > 0 && Math.abs(gap - safeTop) <= 2;
    root.classList.toggle('bf-pwa-short', short);
    if (box) {
      var vv = window.visualViewport;
      box.textContent = 'standalone ' + standalone + '\nscreen ' + screen.width + 'x' + screen.height +
        '\ninner ' + window.innerWidth + 'x' + window.innerHeight +
        '\nvv ' + (vv ? Math.round(vv.width) + 'x' + Math.round(vv.height) : '-') +
        '\nsafe top ' + safeTop + ' bottom ' + safeBottom + '\ngap ' + gap + '\nfix ' + short +
        '\nhtml h ' + root.clientHeight + ' body h ' + document.body.clientHeight +
        '\ntabbar ' + rectStr('.bookflix-tabbar') + '\nmain ' + rectStr('.bookflix-main') +
        '\ntopbar ' + rectStr('.bookflix-topbar') +
        '\ncss --bf-safe-bottom "' + getComputedStyle(root).getPropertyValue('--bf-safe-bottom').trim() + '"' +
        '\nv' + ((document.querySelector('link[href*="netflix.css"]') || {}).href || '').split('?')[1] +
        '\n' + navigator.userAgent.replace(/^.*OS ([\d_]+).*$/, 'iOS $1');
    }
  }
  check();
  var t;
  function later() { clearTimeout(t); t = setTimeout(check, 150); }
  window.addEventListener('resize', later);
  window.addEventListener('orientationchange', later);
  window.addEventListener('pageshow', later);
}

/* ── Covers fade in once decoded instead of popping in ───────
   Only images still loading get the fade, so covers already in the
   cache (or the SW cover cache) show instantly with no flash. ── */
function initCoverFade(scope) {
  (scope || document).querySelectorAll(
    '.bookflix-card-cover img, .bf-ss-book img, #detailcover, .book .cover img'
  ).forEach(fadeImg);
}
function fadeImg(img) {
  if (img.dataset.bfFade || (img.complete && img.naturalWidth)) return;
  img.dataset.bfFade = '1';
  img.classList.add('bf-fade');
  function done() { img.classList.add('bf-faded'); }
  img.addEventListener('load', done, { once: true });
  img.addEventListener('error', done, { once: true });
}

/* ── Page transitions ─────────────────────────────────────────
   netflix.css opts into cross-document View Transitions (Safari 18.2+,
   Chrome 126+). Here: the cover you tap gets the shared name the book
   page's cover also has, so it "flies" from the grid into the detail
   page. Browsers without support just navigate normally. ── */
function initViewTransitions() {
  document.addEventListener('click', function (e) {
    var card = e.target.closest && e.target.closest('a.bookflix-card, a.bf-ss-book');
    if (!card || card.getAttribute('data-toggle') === 'modal') return;
    if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    document.querySelectorAll('[data-bf-vt]').forEach(function (el) {
      el.style.viewTransitionName = ''; el.removeAttribute('data-bf-vt');
    });
    var img = card.querySelector('img');
    if (img) { img.style.viewTransitionName = 'bf-cover'; img.setAttribute('data-bf-vt', '1'); }
  }, true);
  // Coming back (bfcache) must not keep the name on the old card.
  window.addEventListener('pageshow', function () {
    document.querySelectorAll('[data-bf-vt]').forEach(function (el) {
      el.style.viewTransitionName = ''; el.removeAttribute('data-bf-vt');
    });
  });
}

/* ── Instant search sheet ─────────────────────────────────────
   Typing in the top search box shows results live (books with covers,
   matching authors and series) from /library/search, accent-insensitive.
   Enter still submits the classic /search page. The "Buscar" tab on
   mobile opens the sheet in place instead of loading an empty page.
   Recent searches are remembered per browser. ── */
function initInstantSearch() {
  var input = document.getElementById('query');
  if (!input || !window.fetch) return;
  var form = input.form;
  input.setAttribute('autocomplete', 'off');
  input.setAttribute('enterkeyhint', 'search');

  var sheet = document.createElement('div');
  sheet.className = 'bf-search-sheet';
  sheet.id = 'bf-search-sheet';
  sheet.hidden = true;
  sheet.setAttribute('role', 'listbox');
  document.body.appendChild(sheet);

  var timer = null, seq = 0, active = -1, lastQ = null;
  var RECENT_KEY = 'bf-recent-searches';

  function recent() {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]'); } catch (e) { return []; }
  }
  function remember(q) {
    q = (q || '').trim();
    if (q.length < 2) return;
    var list = recent().filter(function (x) { return x.toLowerCase() !== q.toLowerCase(); });
    list.unshift(q);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 8))); } catch (e) {}
  }

  function open() {
    if (!sheet.hidden) return;
    sheet.hidden = false;
    document.body.classList.add('bf-search-open');
    requestAnimationFrame(function () { sheet.classList.add('bf-open'); });
  }
  function close() {
    sheet.classList.remove('bf-open');
    document.body.classList.remove('bf-search-open');
    sheet.hidden = true;
    active = -1;
  }

  function showRecent() {
    var list = recent();
    if (!list.length) { close(); return; }
    sheet.innerHTML = '<div class="bf-ss-section">Búsquedas recientes</div><div class="bf-ss-chips">' +
      list.map(function (q) {
        return '<button type="button" class="bf-ss-chip bf-ss-recent">' + escHtml(q) + '</button>';
      }).join('') + '</div>';
    sheet.querySelectorAll('.bf-ss-recent').forEach(function (b) {
      b.addEventListener('click', function () { input.value = b.textContent; run(); input.focus(); });
    });
    open();
  }

  function run() {
    var q = input.value.trim();
    if (!q) { lastQ = null; showRecent(); return; }
    if (q === lastQ) { open(); return; }
    lastQ = q;
    var mine = ++seq;
    sheet.classList.add('bf-loading');
    open();
    fetch('/library/search?limit=24&q=' + encodeURIComponent(q), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : { books: [] }; })
      .then(function (d) { if (mine === seq) render(q, d); })
      .catch(function () { if (mine === seq) sheet.classList.remove('bf-loading'); });
  }

  function render(q, d) {
    sheet.classList.remove('bf-loading');
    active = -1;
    var html = '';
    var chips = (d.authors || []).map(function (a) {
      return '<a class="bf-ss-chip" href="/author/stored/' + a.id + '"><span class="glyphicon glyphicon-user"></span> ' +
        escHtml(a.name) + ' <small>' + a.count + '</small></a>';
    }).concat((d.series || []).map(function (s) {
      return '<a class="bf-ss-chip" href="/series/stored/' + s.id + '"><span class="glyphicon glyphicon-list"></span> ' +
        escHtml(s.name) + ' <small>' + s.count + '</small></a>';
    }));
    if (chips.length) html += '<div class="bf-ss-chips">' + chips.join('') + '</div>';
    if (d.books && d.books.length) {
      html += '<div class="bf-ss-section">' + d.total + (d.total === 1 ? ' libro' : ' libros') + '</div>' +
        '<div class="bf-ss-grid">' + d.books.map(function (b, i) {
          var authors = (b.authors || []).map(function (a) { return a.name.replace(/\|/g, ','); }).join(' & ');
          var series = b.series ? '<span class="bf-ss-series">' + escHtml(b.series) +
            (b.series_index ? ' #' + (+b.series_index).toString().replace(/\.0+$/, '') : '') + '</span>' : '';
          return '<a class="bf-ss-book' + (b.read_status ? ' is-read' : '') + '" href="/book/' + b.id + '" style="--i:' + i + '">' +
            '<span class="bf-ss-cover"><img src="/cover/' + b.id + '/sm' + (b.v ? '?c=' + b.v : '') + '" alt="" decoding="async">' +
            (b.read_status ? '<span class="bookflix-badge-read">✓</span>' : '') + audioBadge(b.audio) + '</span>' +
            '<span class="bf-ss-meta"><span class="bf-ss-title">' + highlight(b.title, q) + '</span>' +
            '<span class="bf-ss-author">' + highlight(authors, q) + '</span>' + series + '</span></a>';
        }).join('') + '</div>';
      if (d.total > d.books.length) {
        html += '<button type="button" class="bf-ss-all">Ver los ' + d.total + ' resultados ›</button>';
      }
    } else {
      html += '<div class="bf-ss-empty">Nada en tu biblioteca para “' + escHtml(q) + '”.' +
        '<br><small>Probá con el autor, la saga o una palabra del título.</small></div>';
    }
    sheet.innerHTML = html;
    initCoverFade(sheet);
    var all = sheet.querySelector('.bf-ss-all');
    if (all) all.addEventListener('click', function () { remember(q); form.submit(); });
    sheet.querySelectorAll('a').forEach(function (a) {
      a.addEventListener('click', function () { remember(q); });
    });
  }

  function highlight(text, q) {
    var safe = escHtml(text || '');
    q.split(/\s+/).filter(function (w) { return w.length > 1; }).forEach(function (w) {
      var re = new RegExp('(' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'ig');
      safe = safe.replace(re, '<mark>$1</mark>');
    });
    return safe;
  }

  function move(delta) {
    var items = sheet.querySelectorAll('.bf-ss-book');
    if (!items.length) return;
    active = (active + delta + items.length) % items.length;
    items.forEach(function (el, i) { el.classList.toggle('bf-ss-active', i === active); });
    items[active].scrollIntoView({ block: 'nearest' });
  }

  input.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(run, 110);
  });
  // Open on a deliberate tap/click, not on focus: the classic search page
  // focuses the box on load, which popped the sheet over its results.
  input.addEventListener('click', run);
  input.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
    else if (e.key === 'Escape') { close(); input.blur(); }
    else if (e.key === 'Enter') {
      var items = sheet.querySelectorAll('.bf-ss-book');
      remember(input.value);
      if (active >= 0 && items[active]) { e.preventDefault(); items[active].click(); }
    }
  });
  document.addEventListener('pointerdown', function (e) {
    if (sheet.hidden) return;
    if (sheet.contains(e.target) || (form && form.contains(e.target))) return;
    if (e.target.closest && e.target.closest('.bookflix-tabbar')) return;
    close();
  });

  // Mobile "Buscar" tab → focus the box right here (must stay synchronous
  // inside the tap so iOS opens the keyboard).
  var tab = document.querySelector('.bookflix-tab[href*="/search"]');
  if (tab) {
    tab.addEventListener('click', function (e) {
      e.preventDefault();
      if (!sheet.hidden && document.activeElement === input) { close(); input.blur(); return; }
      input.focus();
      run();
    });
  }
}

/* ── Book page: ambient cover backdrop + related rows ─────────
   The cover is reused, blurred, as a soft colour wash behind the page
   (Apple Books / Netflix style), and the page gets "Más de la saga" and
   "Más de <autor>" rows from /library/related so the next book in a
   series is one tap away. ── */
function initDetailExtras() {
  var wrap = document.querySelector('.bf-detail-wrap');
  var cover = document.getElementById('detailcover');
  if (!wrap || !cover || wrap.dataset.bfExtras) return;
  wrap.dataset.bfExtras = '1';
  var m = (location.pathname.match(/\/book\/(\d+)/) || cover.src.match(/\/cover\/(\d+)/) || [])[1];
  if (!m) return;

  // Ambient backdrop only on the full page, not inside the home modal.
  if (!wrap.closest('.modal')) {
    var amb = document.createElement('div');
    amb.className = 'bf-detail-ambient';
    // Same ?c=<last_modified> version as the page's own cover → cacheable.
    amb.style.setProperty('--bf-amb', 'url("' + cover.src.replace(/\/cover\/(\d+)\/og/, '/cover/$1/sm') + '")');
    wrap.parentNode.insertBefore(amb, wrap);
    document.body.classList.add('bf-has-ambient');
  }

  fetch('/library/related?book_id=' + m, { credentials: 'same-origin' })
    .then(function (r) { return r.ok ? r.json() : {}; })
    .then(function (d) {
      var host = document.createElement('div');
      host.className = 'bf-related';
      if (d.series && d.series.books && d.series.books.length > 1) {
        var idx = 0;
        d.series.books.forEach(function (b, i) { if (b.id === d.series.current) idx = i; });
        var next = d.series.books[idx + 1];
        var label = next ? 'SIGUE EN LA SAGA' : 'LA SAGA COMPLETA';
        host.appendChild(relatedRow(label + ' · ' + d.series.name, '/series/stored/' + d.series.id,
          d.series.books, d.series.current));
      }
      (d.authors || []).forEach(function (a) {
        host.appendChild(relatedRow('MÁS DE ' + a.name.toUpperCase(), '/author/stored/' + a.id, a.books));
      });
      if (!host.children.length) return;
      wrap.parentNode.insertBefore(host, wrap.nextSibling);
      initRowArrows();
      initCoverFade(host);
      // Center the current book of the series in its row.
      var cur = host.querySelector('.bf-current');
      if (cur) cur.parentNode.scrollLeft = cur.offsetLeft - (cur.parentNode.clientWidth - cur.offsetWidth) / 2;
    })
    .catch(function () {});
}

function relatedRow(title, href, books, currentId) {
  var section = document.createElement('section');
  section.className = 'bookflix-row bf-related-row';
  section.innerHTML =
    '<header class="bookflix-row-head"><h2>' + escHtml(title) + '</h2>' +
    '<a class="bookflix-row-more" href="' + href + '">Ver todo ›</a></header>' +
    '<div class="bookflix-row-track-wrap">' +
      '<button class="bookflix-row-arrow bookflix-row-arrow-left" aria-label="anterior">‹</button>' +
      '<div class="bookflix-row-track" data-row-track></div>' +
      '<button class="bookflix-row-arrow bookflix-row-arrow-right" aria-label="siguiente">›</button>' +
    '</div>';
  var track = section.querySelector('[data-row-track]');
  books.forEach(function (b) {
    var card = makeBookCard(b, { modal: false });
    if (b.series_index && currentId !== undefined) {
      var n = document.createElement('span');
      n.className = 'bf-series-num';
      n.textContent = '#' + (+b.series_index).toString().replace(/\.0+$/, '');
      card.querySelector('.bookflix-card-cover').appendChild(n);
    }
    if (b.id === currentId) card.classList.add('bf-current');
    track.appendChild(card);
  });
  return section;
}

/* ── Cmd/Ctrl+K → focus search ───────────────────────────── */
function initSearchKbd() {
  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault();
      var q = document.getElementById('query');
      if (q) { q.focus(); q.select(); }
    }
  });
}

/* ── Scroll arrows for every carousel row ────────────────── */
function initRowArrows() {
  document.querySelectorAll('.bookflix-row-track-wrap').forEach(function (wrap) {
    var track = wrap.querySelector('[data-row-track], .bookflix-row-track');
    if (!track) return;
    // WebKit doesn't reliably start loading="lazy" images that sit inside a
    // horizontal overflow scroller, which left whole carousels coverless.
    // Thumbnails are ~50 KB now, so the first screenful loads eagerly.
    track.querySelectorAll('.bookflix-card-cover img').forEach(function (img, i) {
      if (i < 8 && img.loading === 'lazy') img.loading = 'eager';
    });
    var prev = wrap.querySelector('.bookflix-row-arrow-left');
    var next = wrap.querySelector('.bookflix-row-arrow-right');
    // Show arrows only when there is overflow
    function updateArrows() {
      var atStart = track.scrollLeft <= 4;
      var atEnd   = track.scrollLeft + track.clientWidth >= track.scrollWidth - 4;
      if (prev) prev.style.display = atStart  ? 'none' : '';
      if (next) next.style.display = atEnd    ? 'none' : '';
    }
    // Called again every time an ajax row fills in: only refresh the arrow
    // state then, or every row would stack one more click/scroll listener
    // per call and a single arrow click would jump several pages.
    if (wrap.dataset.arrowsBound) { setTimeout(updateArrows, 600); return; }
    wrap.dataset.arrowsBound = '1';
    if (prev) prev.addEventListener('click', function () {
      track.scrollBy({ left: -(track.clientWidth * 0.8), behavior: 'smooth' });
    });
    if (next) next.addEventListener('click', function () {
      track.scrollBy({ left: track.clientWidth * 0.8, behavior: 'smooth' });
    });
    track.addEventListener('scroll', updateArrows, { passive: true });
    // Initial state after content loads
    setTimeout(updateArrows, 600);
  });
}

/* ── Mobile: off-canvas sidebar drawer (hamburger + backdrop) ── */
function initMobileSidebar() {
  var toggle   = document.getElementById('bf-sidebar-toggle');
  var backdrop = document.getElementById('bf-sidebar-backdrop');
  if (!toggle) return;

  function closeSidebar() { document.body.classList.remove('bf-sidebar-open'); }
  function toggleSidebar(e) {
    e.preventDefault();
    document.body.classList.toggle('bf-sidebar-open');
  }

  toggle.addEventListener('click', toggleSidebar);
  if (backdrop) backdrop.addEventListener('click', closeSidebar);

  // Tapping a sidebar link (nav item or playlist) closes the drawer so it
  // doesn't stay open over the page it just navigated to.
  document.querySelectorAll('.bookflix-sidebar a').forEach(function (a) {
    a.addEventListener('click', closeSidebar);
  });

  // Rotating the phone or switching to a wide viewport shouldn't leave the
  // drawer stuck open underneath the now-static desktop sidebar.
  window.addEventListener('resize', function () {
    if (window.innerWidth > 768) closeSidebar();
  });
}

/* ── Fade/slide rows and hero into view as the user scrolls ─────
   Only ever hides content it can guarantee it will reveal: elements
   start fully visible, JS opts them into the animation, so a JS
   error or missing IntersectionObserver never leaves content stuck
   invisible. Skipped entirely under prefers-reduced-motion. ── */
function initRevealAnimations() {
  if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  if (!('IntersectionObserver' in window)) return;
  var targets = document.querySelectorAll('.bookflix-row, .bookflix-hero, .bookflix-library');
  if (!targets.length) return;
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) {
        entry.target.classList.add('bf-in');
        io.unobserve(entry.target);
      }
    });
  }, { threshold: 0.08, rootMargin: '0px 0px -40px 0px' });
  targets.forEach(function (el) {
    el.classList.add('bf-reveal');
    io.observe(el);
  });
}

/* ── Mi biblioteca: infinite scroll over the server pagination ──
   Progressive enhancement: the numbered pagination stays in the HTML
   and is only hidden once JS takes over, and comes back if a page
   fetch fails. Each next page is fetched as HTML and its grid cards
   are appended, so every list view (author, series, search, shelf…)
   works without a dedicated API. ── */
function initLibraryInfiniteScroll() {
  var grid     = document.querySelector('.bookflix-library-grid');
  var sentinel = document.getElementById('bookflix-library-sentinel');
  var nextLink = document.querySelector('.pagination .page-next a');
  if (!grid || !sentinel || !nextLink || !('IntersectionObserver' in window)) return;

  var pager   = document.querySelector('.bookflix-main > .pagination');
  var nextUrl = nextLink.href;
  var loading = false;
  // netflix.css forces .pagination{display:flex !important}; only an inline
  // !important beats it.
  if (pager) pager.style.setProperty('display', 'none', 'important');
  sentinel.hidden = false;

  // Under CaliBlur the main column, not the window, is what scrolls; using
  // it as the root lets rootMargin start loading before the user hits bottom.
  var io = new IntersectionObserver(onIntersect, {
    root: scrollParent(grid),
    rootMargin: '0px 0px 900px 0px'
  });
  io.observe(sentinel);

  function onIntersect(entries) {
    if (!entries[entries.length - 1].isIntersecting || loading || !nextUrl) return;
    loading = true;
    fetch(nextUrl, { credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('page ' + r.status);
        return r.text();
      })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, 'text/html');
        doc.querySelectorAll('.bookflix-library-grid > .bookflix-card').forEach(function (card) {
          grid.appendChild(document.importNode(card, true));
        });
        var next = doc.querySelector('.pagination .page-next a');
        nextUrl = next ? new URL(next.getAttribute('href'), nextUrl).href : null;
        loading = false;
        io.unobserve(sentinel);
        if (!nextUrl) { sentinel.hidden = true; return; }
        // Re-observing fires a fresh callback, so a sentinel that is still
        // in view after the append (tall screens) keeps loading pages.
        io.observe(sentinel);
      })
      .catch(function () {
        io.disconnect();
        sentinel.hidden = true;
        if (pager) pager.style.removeProperty('display');
      });
  }
}

function scrollParent(el) {
  for (var p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    var oy = getComputedStyle(p).overflowY;
    if (oy === 'auto' || oy === 'scroll') return p;
  }
  return null;
}

/* ── Mi biblioteca: copy every title in the library ──────────
   Titles are prefetched on page load so the click handler can copy
   synchronously: iOS Safari only allows clipboard writes inside the
   user gesture itself, not after an async fetch resolves. ── */
function initCopyTitles() {
  var btn = document.getElementById('bookflix-copy-titles');
  if (!btn) return;
  var label  = btn.innerHTML;
  var titles = null;
  var load   = fetchAllTitles().then(function (t) { titles = t; return t; });

  btn.addEventListener('click', function () {
    if (titles) { finish(copyText(titles.join('\n')), titles.length); return; }
    btn.disabled = true;
    btn.textContent = 'Cargando títulos…';
    load.then(function (t) { finish(copyText(t.join('\n')), t.length); });
  });

  function finish(copied, n) {
    copied
      .then(function () { flash('✓ ' + n + ' títulos copiados', 'is-done'); })
      .catch(function () { flash('No se pudo copiar', 'is-error'); });
  }

  function flash(text, cls) {
    btn.disabled = false;
    btn.textContent = text;
    btn.classList.add(cls);
    setTimeout(function () {
      btn.innerHTML = label;
      btn.classList.remove(cls);
    }, 2500);
  }
}

function fetchAllTitles() {
  // /library/titles (calibre-web-hardcover-ratings.py) is a single-column
  // query; /ajax/listbooks would block the whole server for ~a minute.
  return fetch('/library/titles', { credentials: 'same-origin' })
    .then(function (r) { return r.ok ? r.json() : {}; })
    .then(function (d) {
      return (d.titles || [])
        .map(function (t) { return (t || '').trim(); })
        .filter(Boolean)
        .sort(function (a, b) { return a.localeCompare(b, 'es', { sensitivity: 'base' }); });
    })
    .catch(function () { return []; });
}

// navigator.clipboard only exists in secure contexts (https/localhost);
// Bookflix is mostly opened over plain http on the LAN, so fall back to
// a hidden textarea + execCommand('copy').
function copyText(text) {
  if (!text) return Promise.reject(new Error('empty'));
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  return new Promise(function (resolve, reject) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.top = '0';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, text.length); // iOS ignores select() alone
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    if (ok) resolve(); else reject(new Error('copy'));
  });
}

/* ── Sidebar: storage/book count indicator ───────────────── */
/* Read share of the library (was "N de 500 libros" against a made-up
   500-book target, which measured nothing). */
function initSidebarStorage() {
  var txt  = document.getElementById('bookflix-storage-text');
  var fill = document.getElementById('bookflix-storage-fill');
  fetch('/library/read-progress', { credentials: 'same-origin' })
    .then(function (r) {
      if (!r.ok) throw new Error('read-progress ' + r.status);
      return r.json();
    })
    .then(function (d) {
      if (fill) fill.style.width = Math.min(100, d.percent || 0) + '%';
      if (txt)  txt.textContent  = (d.total || 0) + ' libros · ' + (d.read || 0) + ' leídos';
    })
    .catch(function () {
      if (txt) txt.textContent = '— libros';
    });
}

/* ── Home page: mark books read from Hardcover / a Goodreads CSV ──
   Server side is patches/calibre-web-read-sync.py. It only ever marks
   books read, so a sync is safe to run any number of times. On success
   the page reloads so every card picks up its new is-read state. ── */
function initReadSync() {
  var box    = document.getElementById('bookflix-read-sync');
  var status = document.getElementById('bookflix-read-sync-status');
  if (!box || !status) return;
  var csrf = box.querySelector('input[name="csrf_token"]');
  var busy = false;

  function run(source, body) {
    if (busy) return;
    busy = true;
    box.classList.add('is-busy');
    status.textContent = source === 'hardcover' ? 'Sincronizando con Hardcover…' : 'Importando CSV de Goodreads…';
    fetch('/library/read-sync/' + source, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrf ? csrf.value : '' },
      body: body
    })
      .then(function (r) {
        return r.json().catch(function () { return { error: 'HTTP ' + r.status }; });
      })
      .then(function (d) {
        if (d.error) throw new Error(d.error);
        status.textContent = '✓ ' + d.matched + ' de ' + d.read_in_source + ' leídos están en tu biblioteca · ' +
          d.newly_marked + ' nuevos';
        if (d.newly_marked > 0) setTimeout(function () { window.location.reload(); }, 1500);
      })
      .catch(function (err) {
        status.textContent = 'No se pudo sincronizar: ' + err.message;
      })
      .then(function () {
        busy = false;
        box.classList.remove('is-busy');
      });
  }

  box.querySelectorAll('[data-read-sync]').forEach(function (el) {
    if (el.type === 'file') {
      el.addEventListener('change', function () {
        if (!el.files.length) return;
        var form = new FormData();
        form.append('file', el.files[0]);
        run('goodreads', form);
        el.value = ''; // allow re-importing the same file
      });
    } else {
      el.addEventListener('click', function () { run(el.dataset.readSync, null); });
    }
  });
}

function csrfToken() {
  var el = document.querySelector('input[name="csrf_token"]');
  return el ? el.value : '';
}

/* ── Hero: "Ya lo leí" toggle (Calibre-Web's own /ajax/toggleread) ── */
function initHeroRead() {
  var btn = document.getElementById('bookflix-hero-read');
  if (!btn) return;
  btn.addEventListener('click', function () {
    if (btn.disabled) return;
    btn.disabled = true;
    fetch('/ajax/toggleread/' + btn.dataset.bookId, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrfToken() }
    })
      .then(function (r) {
        if (!r.ok) throw new Error('toggleread ' + r.status);
        var read = btn.dataset.read !== 'true';
        btn.dataset.read = read ? 'true' : 'false';
        btn.textContent = read ? '✓ Leído' : '✓ Ya lo leí';
        btn.classList.toggle('is-done', read);
        initReadProgress();
        initSidebarStorage();
      })
      .catch(function () {
        btn.textContent = 'No se pudo marcar';
      })
      .then(function () { btn.disabled = false; });
  });
}

/* ── Mi biblioteca: "Ocultar leídos" toggle ─────────────────
   Pure CSS class on <body>, so cards appended later by the infinite
   scroll are hidden too. Remembered per browser. ── */
function initHideRead() {
  var btn = document.getElementById('bookflix-hide-read');
  if (!btn) return;
  var on = false;
  try { on = localStorage.getItem('bf-hide-read') === '1'; } catch (e) { /* storage blocked */ }
  apply();
  btn.addEventListener('click', function () {
    on = !on;
    try { localStorage.setItem('bf-hide-read', on ? '1' : '0'); } catch (e) { /* storage blocked */ }
    apply();
  });
  function apply() {
    document.body.classList.toggle('bf-hide-read', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.classList.toggle('bf-chip-on', on);
  }
}

/* ── Home: "Porque leíste …" rows ───────────────────────────
   /library/because-you-read (patches/calibre-web-read-sync.py) picks
   books you rated highly on Hardcover and finds unread library books
   that share their author / genres / moods. One row per seed book;
   nothing is rendered when there's no good match. ── */
function loadBecauseRows() {
  var slot = document.getElementById('bookflix-because-rows');
  if (!slot) return;
  var url = '/library/because-you-read?rows=' + (slot.dataset.rows || 2) +
            '&limit=' + (slot.dataset.limit || 14);
  fetch(url, { credentials: 'same-origin' })
    .then(function (r) { return r.ok ? r.json() : {}; })
    .then(function (d) {
      (d.rows || []).forEach(function (row) {
        if (!row.books || !row.books.length) return;
        var section = document.createElement('section');
        section.className = 'bookflix-row bookflix-row-because';
        var stars = row.seed.rating ? ' <span class="bookflix-because-stars">· le diste ★ ' +
          (+row.seed.rating).toFixed(1).replace('.0', '') + '</span>' : '';
        section.innerHTML =
          '<header class="bookflix-row-head">' +
            '<h2>PORQUE LEÍSTE <em>' + escHtml(truncate(row.seed.title, 48)) + '</em>' + stars + '</h2>' +
          '</header>' +
          '<div class="bookflix-row-track-wrap">' +
            '<button class="bookflix-row-arrow bookflix-row-arrow-left" aria-label="anterior">‹</button>' +
            '<div class="bookflix-row-track" data-row-track></div>' +
            '<button class="bookflix-row-arrow bookflix-row-arrow-right" aria-label="siguiente">›</button>' +
          '</div>';
        var track = section.querySelector('[data-row-track]');
        row.books.forEach(function (b) {
          var card = makeBookCard(b);
          if (b.why) card.title = b.why;
          track.appendChild(card);
        });
        slot.appendChild(section);
      });
      initRowArrows();
    })
    .catch(function () { /* recommendations are optional */ });
}

/* ── Home page: % of the library marked as read ──────────── */
function initReadProgress() {
  var fill = document.getElementById('bookflix-read-progress-fill');
  var text = document.getElementById('bookflix-read-progress-text');
  if (!fill || !text) return; // not on the home page
  cachedJson('/library/read-progress', function (d) {
    if (d.total == null) { // request failed and nothing cached
      var section = document.getElementById('bookflix-read-progress');
      if (section) section.hidden = true;
      return;
    }
    var percent = d.percent || 0;
    fill.style.width = Math.min(100, percent) + '%';
    text.textContent = percent + '% leído · ' + (d.read || 0) + ' de ' + (d.total || 0) + ' libros';
  });
}

/* ── Load ajax rows ──────────────────────────────────────── */
function loadAjaxRows() {
  document.querySelectorAll('[data-row-source]').forEach(function (section) {
    var source  = section.dataset.rowSource;
    var limit   = parseInt(section.dataset.limit, 10) || 20;
    var track   = section.querySelector('[data-row-track]');
    if (!track) return;
    var shuffle = section.dataset.shuffle === 'true';
    var unread  = section.dataset.unread === 'true';
    var url, toRows, isSeries = false;

    if (source === 'ajax') {
      // /library/rows (calibre-web-hardcover-ratings.py), not /ajax/listbooks:
      // listbooks costs ~0.17 s/book and blocks the whole server meanwhile.
      url = '/library/rows?limit=' + limit + '&sort=' + (shuffle ? 'random' : 'timestamp') + (unread ? '&unread=1' : '');
      toRows = function (d) { return d.rows || []; };
    } else if (source === 'hardcover-top') {
      url = '/hardcover/top?limit=' + limit;
      toRows = function (d) { return d.rows || []; };
    } else if (source === 'series') {
      url = '/library/series?limit=' + limit;
      isSeries = true;
      toRows = function (d) {
        return (d.rows || []).map(function (s) {
          return { id: s.book_id, title: s.title, count: s.count,
                   href: '/series/stored/' + s.id, fromBook: true };
        });
      };
    } else {
      return;
    }

    var fill = function (d) {
      var rows = toRows(d);
      track.innerHTML = '';
      if (!rows.length && source === 'hardcover-top') { section.hidden = true; return; }
      section.hidden = false;
      rows.forEach(function (b) { track.appendChild(isSeries ? makeSeriesCard(b) : makeBookCard(b)); });
      initRowArrows();
    };
    // Random rows keep showing the saved pick and only refresh it for the
    // next visit, so a row never reshuffles while you're looking at it.
    cachedJson(url, fill, { swapLive: !shuffle, skeleton: function () {
      for (var s = 0; s < 6; s++) track.appendChild(makeSkeletonCard());
    } });
  });
}

/* ── Device-side cache for small JSON endpoints ──────────────
   Over plain-HTTP LAN there is no service worker, so the home rows used to
   start as skeletons and pop in after their requests. Paint from the copy
   saved on this device first, then revalidate: re-render only when the
   response text changed (and opts.swapLive), otherwise just save it. */
function cachedJson(url, onData, opts) {
  opts = opts || {};
  var key = 'bf-json:' + url, cached = null;
  try { cached = localStorage.getItem(key); } catch (e) { /* storage blocked */ }
  var painted = false;
  if (cached) {
    try { onData(JSON.parse(cached)); painted = true; } catch (e) { cached = null; }
  }
  if (!painted && opts.skeleton) opts.skeleton();
  return fetch(url, { credentials: 'same-origin' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
    .then(function (text) {
      if (text === cached) return;
      try { localStorage.setItem(key, text); } catch (e) { /* quota */ }
      if (!painted || opts.swapLive !== false) onData(JSON.parse(text));
    })
    .catch(function () { if (!painted) onData({}); });
}

function makeBookCard(b, opts) {
  opts = opts || {};
  // AlchemyEncoder serialises authors as a pre-joined string, not an array
  var authors = typeof b.authors === 'string'
    ? b.authors.replace(/\|/g, ',')
    : (b.authors || []).map(function (a) { return a.name.replace(/\|/g, ','); }).join(' & ');
  var title   = b.title || '—';
  var id      = b.id;

  var a = document.createElement('a');
  // read_status comes from /library/rows, /hardcover/top and /library/because-you-read
  a.className   = 'bookflix-card' + (b.read_status === true ? ' is-read' : '');
  a.href        = '/book/' + id;
  if (opts.modal !== false) {
    a.setAttribute('data-toggle', 'modal');
    a.setAttribute('data-target', '#bookDetailsModal');
    a.setAttribute('data-remote', 'false');
  }

  var ratingChip = (typeof b.rating === 'number')
    ? '<span class="bookflix-card-rating">★ ' + b.rating.toFixed(2) + '</span>'
    : '';

  a.innerHTML =
    '<div class="bookflix-card-cover">' +
      '<img src="/cover/' + id + '/md' + (b.v ? '?c=' + b.v : '') + '" alt="' + escHtml(title) + '" loading="lazy" decoding="async" onload="this.classList.add(\'bf-faded\')" onerror="this.classList.add(\'bf-faded\')" class="bf-fade">' +
      ratingChip +
      (b.read_status === true ? '<span class="bookflix-badge-read">✓</span>' : '') +
      audioBadge(b.audio) +
    '</div>' +
    '<div class="bookflix-card-info">' +
      '<div class="bookflix-card-title">' + escHtml(truncate(title, 40)) + '</div>' +
      '<div class="bookflix-card-author">' + escHtml(truncate(authors, 30)) + '</div>' +
    '</div>';
  return a;
}

function makeSkeletonCard() {
  var d = document.createElement('div');
  d.className = 'bookflix-card bf-skeleton-card';
  d.innerHTML =
    '<div class="bookflix-card-cover bf-skeleton-shimmer"></div>' +
    '<div class="bookflix-card-info">' +
      '<div class="bf-skeleton-line bf-skeleton-line-title"></div>' +
      '<div class="bf-skeleton-line bf-skeleton-line-author"></div>' +
    '</div>';
  return d;
}

function makeSeriesCard(s) {
  var a = document.createElement('a');
  a.className = 'bookflix-card bookflix-card-series';
  a.href      = s.href || '/series';

  // Use book cover (always available) when coming from the fallback API
  var imgSrc = s.fromBook
    ? '/cover/' + s.id + '/md'
    : '/series_cover/' + s.id + '/og';

  a.innerHTML =
    '<div class="bookflix-card-cover bookflix-card-cover-series">' +
      '<img src="' + imgSrc + '" alt="' + escHtml(s.title) + '" loading="lazy">' +
      '<div class="bookflix-series-overlay">' +
        '<div class="bookflix-series-name">' + escHtml(s.title) + '</div>' +
        (s.count ? '<div class="bookflix-series-count">' + s.count + ' libros</div>' : '') +
      '</div>' +
    '</div>';
  return a;
}

/* ── Download links: hand off to the iOS/Android share sheet instead of
   a plain navigation. Standalone home-screen web apps on iOS are flaky
   about triggering the browser's download UI (nothing visibly happens,
   or it silently opens a blank tab); routing the same file through
   navigator.share() opens the real system share sheet — "Save to Files",
   "Copy to Books", Kindle's share extension, etc. — every time. Falls
   straight back to the original link when the API isn't there. ── */
function initShareDownload() {
  if (!navigator.canShare) return; // no file sharing support — let links download normally
  var busy = false;

  document.querySelectorAll('.bf-dl-link').forEach(function (link) {
    link.addEventListener('click', function (e) {
      if (busy) { e.preventDefault(); return; }
      e.preventDefault();
      busy = true;
      shareDownload(link.href, link.dataset.shareTitle || document.title)
        .catch(function () { window.location.href = link.href; })
        .then(function () { busy = false; });
    });
  });
}

function shareDownload(href, title) {
  return fetch(href, { credentials: 'same-origin' })
    .then(function (r) {
      if (!r.ok) throw new Error('download ' + r.status);
      var cd = r.headers.get('Content-Disposition') || '';
      var match = cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
      var filename = match ? decodeURIComponent(match[1]) : href.split('/').pop().split('?')[0];
      return r.blob().then(function (blob) { return { blob: blob, filename: filename }; });
    })
    .then(function (res) {
      var file = new File([res.blob], res.filename, { type: res.blob.type || guessBookMime(res.filename) });
      if (!navigator.canShare({ files: [file] })) throw new Error('share-unsupported');
      return navigator.share({ files: [file], title: title });
    })
    .catch(function (err) {
      if (err && err.name === 'AbortError') return; // user dismissed the share sheet on purpose
      throw err;
    });
}

function guessBookMime(filename) {
  var ext = (filename.split('.').pop() || '').toLowerCase();
  var map = {
    epub: 'application/epub+zip', kepub: 'application/epub+zip',
    pdf:  'application/pdf',
    mobi: 'application/x-mobipocket-ebook', azw: 'application/x-mobipocket-ebook',
    azw3: 'application/vnd.amazon.ebook',
    cbz:  'application/vnd.comicbook+zip', cbr: 'application/x-cbr',
    fb2:  'application/fb2+zip', txt: 'text/plain'
  };
  return map[ext] || 'application/octet-stream';
}

/* ── Detail page: undo CaliBlur's fixed btn-toolbar ─────────── */
function fixDetailToolbar() {
  document.querySelectorAll('.book-meta > div.btn-toolbar').forEach(function (el) {
    el.style.setProperty('position', 'relative', 'important');
    el.style.setProperty('top',      'auto',     'important');
    el.style.setProperty('right',    'auto',     'important');
    el.style.setProperty('width',    'auto',     'important');
    el.style.setProperty('height',   'auto',     'important');
    // Hide the h2 title that CaliBlur clones into the toolbar
    var cloned = el.querySelector('h2');
    if (cloned) cloned.style.setProperty('display', 'none', 'important');
  });
}

/* ── Helpers ─────────────────────────────────────────────── */

function escHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function truncate(s, n) {
  return s && s.length > n ? s.slice(0, n) + '…' : s;
}

// "Tenemos el audiolibro": `audio` / `au` come from calibre-web-hardcover-ratings.py
// (audiobook folder matched by author surname + title).
function audioBadge(on) {
  return on ? '<span class="bookflix-badge-audio" title="Audiolibro disponible" aria-label="Audiolibro disponible">' +
    '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path fill="currentColor" d="M12 3a9 9 0 0 0-9 9v6a3 3 0 0 0 3 3h1a1 1 0 0 0 1-1v-6a1 1 0 0 0-1-1H5v-1a7 7 0 0 1 14 0v1h-2a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h1a3 3 0 0 0 3-3v-6a9 9 0 0 0-9-9z"/></svg>' +
    '</span>' : '';
}

/* ── Library explorer ("Mi biblioteca") ─────────────────────
   Replaces the paged server grid with an instant, client-side explorer over
   /library/catalog (every book + facets in one ~60 KB JSON). Filters:
   status, first-in-series, genre, mood, length, language, rating; sorts by
   recency/title/author/rating/popularity/length/year. State lives in the URL
   hash (#estado=leido&g=romance…) so the Leídos tab, back/forward and
   reloads all land on the same view. Falls back to the server grid if the
   catalog can't be fetched. ── */
var BF_GENRES = {
  romance: 'Romance', thriller: 'Thriller', misterio: 'Misterio', literaria: 'Literaria',
  juvenil: 'Juvenil', terror: 'Terror', lgbtq: 'LGBTQ+', fantasia: 'Fantasía',
  scifi: 'Ciencia ficción', historica: 'Histórica', noficcion: 'No ficción', manualidades: 'Manualidades'
};
var BF_MOODS = {
  emotivo: ['😢', 'Emotivo'], tenso: ['😬', 'Tenso'], oscuro: ['🌑', 'Oscuro'],
  divertido: ['😂', 'Divertido'], esperanzador: ['🌤️', 'Esperanzador'], reflexivo: ['💭', 'Reflexivo'],
  intrigante: ['🔍', 'Intrigante'], relajante: ['🛋️', 'Relajante']
};
var BF_SORTS = [
  ['new', 'Agregados recientemente'], ['top', 'Mejor valorados'], ['pop', 'Más populares'],
  ['abc', 'Título A–Z'], ['aut', 'Autor A–Z'], ['short', 'Más cortos primero'], ['year', 'Publicación más reciente']
];
var BF_LEN = { corto: ['Cortos', 'menos de 250 pág.'], medio: ['Medianos', '250–450 pág.'], largo: ['Largos', 'más de 450 pág.'] };
var BF_LANG = { eng: 'Inglés', spa: 'Español', otro: 'Otros' };

function initExplorer() {
  var root = document.getElementById('bf-explorer');
  if (!root) return false;
  var main = document.querySelector('.bookflix-main') || document.scrollingElement;
  var books = [];
  var st = parseState();
  var shown = 0, list = [], io = null;
  var PAGE = 48;

  // Stale-while-revalidate by hand (no service worker over plain-HTTP LAN):
  // paint at once from the catalog cached on this device, then fetch the
  // fresh one and re-render only if its text actually changed.
  var CKEY = 'bfx-catalog-v1', cachedText = null, built = false;
  try { cachedText = localStorage.getItem(CKEY); } catch (e) { /* storage blocked */ }
  if (cachedText) {
    try { show(JSON.parse(cachedText)); } catch (e) { cachedText = null; }
  }
  fetch('/library/catalog', { credentials: 'same-origin' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
    .then(function (text) {
      if (text === cachedText) return;
      try { localStorage.setItem(CKEY, text); } catch (e) { /* quota/private mode */ }
      var y = main.scrollTop, n = shown;
      show(JSON.parse(text));
      if (n > shown) appendCards(n);
      if (y) main.scrollTop = y;
    })
    .catch(function () {
      if (built) return; // keep the cached view
      root.remove();
      initLibraryInfiniteScroll();
    });

  function show(d) {
    books = d.books || [];
    books.forEach(function (b) {
      b._t = foldTxt(b.t); b._a = foldTxt((b.a || []).join(' '));
      b._ln = b.l === 'eng' || b.l === 'spa' ? b.l : 'otro';
      b._len = !b.p ? null : b.p < 250 ? 'corto' : b.p <= 450 ? 'medio' : 'largo';
    });
    if (!built) {
      built = true;
      document.body.classList.add('bf-explorer-on');
      build();
      render(false);
      restoreScroll();
    } else {
      paint(true); // background refresh: no entrance animation
    }
  }

  window.addEventListener('hashchange', function () { st = parseState(); render(true); });

  function foldTxt(s) { return String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }

  function parseState() {
    var q = new URLSearchParams(location.hash.replace(/^#/, ''));
    var arr = function (k) { return (q.get(k) || '').split(',').filter(Boolean); };
    return {
      estado: q.get('estado') || '', saga: q.get('saga') || '', len: q.get('len') || '',
      lang: q.get('lang') || '', min: q.get('min') || '', sort: q.get('sort') || 'new',
      g: arr('g'), m: arr('m')
    };
  }
  function stateHash(s) {
    var q = new URLSearchParams();
    ['estado', 'saga', 'len', 'lang', 'min'].forEach(function (k) { if (s[k]) q.set(k, s[k]); });
    if (s.sort && s.sort !== 'new') q.set('sort', s.sort);
    if (s.g.length) q.set('g', s.g.join(','));
    if (s.m.length) q.set('m', s.m.join(','));
    var h = q.toString();
    return h ? '#' + h : '';
  }
  function setState(patch) {
    for (var k in patch) st[k] = patch[k];
    var h = stateHash(st);
    history.replaceState(null, '', location.pathname + location.search + h);
    render(true);
  }
  function activeCount(s) {
    return (s.estado ? 1 : 0) + (s.saga ? 1 : 0) + (s.len ? 1 : 0) + (s.lang ? 1 : 0) +
      (s.min ? 1 : 0) + s.g.length + s.m.length;
  }

  /* skip: name of a facet to ignore, for "how many if I tap this" counts */
  function match(b, s, skip) {
    if (skip !== 'estado' && s.estado === 'sinleer' && b.rd) return false;
    if (skip !== 'estado' && s.estado === 'leido' && !b.rd) return false;
    if (skip !== 'saga' && s.saga === 'primeros' && !b.f) return false;
    if (skip !== 'saga' && s.saga === 'sueltos' && b.s) return false;
    if (skip !== 'len' && s.len && b._len !== s.len) return false;
    if (skip !== 'lang' && s.lang && b._ln !== s.lang) return false;
    if (skip !== 'min' && s.min && !(b.r >= parseFloat(s.min))) return false;
    if (skip !== 'g' && s.g.length && !s.g.some(function (g) { return b.g.indexOf(g) >= 0; })) return false;
    if (skip !== 'm' && s.m.length && !s.m.some(function (m) { return b.m.indexOf(m) >= 0; })) return false;
    return true;
  }
  function score(b) { // Bayesian-ish: 4.6 from 3 votes shouldn't beat 4.3 from 3000
    var c = b.rc || 0, r = b.r || 0;
    return (r * c + 3.8 * 25) / (c + 25);
  }
  function sorted(arr) {
    var cmpStr = function (a, b) { return a < b ? -1 : a > b ? 1 : 0; };
    var by = {
      'new': function (a, b) { return b.ts - a.ts; },
      top: function (a, b) { return score(b) - score(a); },
      pop: function (a, b) { return (b.rc || 0) - (a.rc || 0); },
      abc: function (a, b) { return cmpStr(a._t, b._t); },
      aut: function (a, b) { return cmpStr(a._a, b._a) || (a.s === b.s ? (a.i || 0) - (b.i || 0) : cmpStr(a._t, b._t)); },
      'short': function (a, b) { return (a.p || 1e9) - (b.p || 1e9); },
      year: function (a, b) { return (b.y || 0) - (a.y || 0); }
    }[st.sort] || function (a, b) { return b.ts - a.ts; };
    return arr.slice().sort(by);
  }
  function countFor(facet, patch) {
    var s = {}; for (var k in st) s[k] = st[k];
    for (var p in patch) s[p] = patch[p];
    var n = 0;
    for (var i = 0; i < books.length; i++) if (match(books[i], s)) n++;
    return n;
  }

  /* ── static scaffolding ── */
  function build() {
    root.hidden = false;
    root.innerHTML =
      '<div class="bfx-bar">' +
        '<button type="button" class="bf-chip bfx-filters-btn" data-open="filters"><span class="bfx-ico">☰</span> Filtros<span class="bfx-badge" hidden></span></button>' +
        '<button type="button" class="bf-chip bfx-sort-btn" data-open="sort"><span class="bfx-sort-label"></span> ▾</button>' +
        '<span class="bfx-sep"></span>' +
        '<button type="button" class="bf-chip" data-quick="estado:sinleer">Sin leer</button>' +
        '<button type="button" class="bf-chip" data-quick="saga:primeros">1º de saga</button>' +
        '<button type="button" class="bf-chip" data-quick="len:corto">Cortos</button>' +
        '<span class="bfx-genres"></span>' +
      '</div>' +
      '<div class="bfx-moods"><span class="bfx-moods-label">¿Qué tenés ganas de sentir?</span><div class="bfx-moods-track"></div></div>' +
      '<div class="bfx-summary"><span class="bfx-count"><b>0</b> libros</span><span class="bfx-active"></span>' +
        '<button type="button" class="bfx-clear" hidden>Limpiar</button></div>' +
      '<div class="bookflix-library-grid bfx-grid" aria-live="polite"></div>' +
      '<div class="bfx-empty" hidden><div class="bfx-empty-ico">📚</div><p>Ningún libro cumple todos estos filtros.</p>' +
        '<button type="button" class="bookflix-btn bookflix-btn-primary bfx-clear2">Quitar filtros</button></div>' +
      '<div class="bfx-more" aria-hidden="true"></div>';

    root.addEventListener('click', onClick);
    var surprise = document.getElementById('bf-surprise');
    if (surprise) surprise.addEventListener('click', function () { spotlight(); });
    var more = root.querySelector('.bfx-more');
    if ('IntersectionObserver' in window) {
      io = new IntersectionObserver(function (ents) {
        if (ents[0].isIntersecting && shown < list.length) appendCards(shown + PAGE);
      }, { root: main === document.scrollingElement ? null : main, rootMargin: '900px 0px' });
      io.observe(more);
    }
    main.addEventListener('scroll', function () {
      try { sessionStorage.setItem('bfx-scroll', JSON.stringify({ h: location.hash, y: main.scrollTop, n: shown })); } catch (e) { /* noop */ }
    }, { passive: true });
  }

  function onClick(e) {
    var t = e.target.closest('button');
    if (!t || !root.contains(t)) return;
    if (t.dataset.open === 'filters') return openSheet('filters');
    if (t.dataset.open === 'sort') return openSheet('sort');
    if (t.dataset.quick) {
      var kv = t.dataset.quick.split(':'), p = {};
      p[kv[0]] = st[kv[0]] === kv[1] ? '' : kv[1];
      return setState(p);
    }
    if (t.dataset.g) return setState({ g: toggle(st.g, t.dataset.g) });
    if (t.dataset.m) return setState({ m: toggle(st.m, t.dataset.m) });
    if (t.dataset.drop) {
      var d = t.dataset.drop.split(':'), q = {};
      q[d[0]] = (d[0] === 'g' || d[0] === 'm') ? st[d[0]].filter(function (x) { return x !== d[1]; }) : '';
      return setState(q);
    }
    if (t.classList.contains('bfx-clear') || t.classList.contains('bfx-clear2')) return clearAll();
  }
  function toggle(arr, v) {
    return arr.indexOf(v) >= 0 ? arr.filter(function (x) { return x !== v; }) : arr.concat([v]);
  }
  function clearAll() {
    setState({ estado: '', saga: '', len: '', lang: '', min: '', g: [], m: [] });
  }

  /* ── render ── */
  function render(animate) {
    var go = function () { paint(); };
    var vt = animate && document.startViewTransition &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (vt) {
      nameVisible();
      document.startViewTransition(function () { go(); nameVisible(); });
    } else {
      go();
    }
  }
  /* Give the on-screen cards a view-transition-name keyed by book, so
     cards that survive a filter glide to their new slot and the rest fade. */
  function nameVisible() {
    var grid = root.querySelector('.bfx-grid'); if (!grid) return;
    var h = window.innerHeight, n = 0;
    grid.querySelectorAll('.bookflix-card').forEach(function (c) {
      c.style.viewTransitionName = '';
      if (n >= 30) return;
      var r = c.getBoundingClientRect();
      if (r.bottom > -50 && r.top < h + 50) { c.style.viewTransitionName = 'bfx-' + c.dataset.id; n++; }
    });
  }

  function paint(silent) {
    list = sorted(books.filter(function (b) { return match(b, st); }));
    var grid = root.querySelector('.bfx-grid');
    grid.innerHTML = '';
    shown = 0;
    appendCards(PAGE, !silent);

    var nActive = activeCount(st);
    var badge = root.querySelector('.bfx-badge');
    badge.hidden = !nActive; badge.textContent = nActive;
    root.querySelector('.bfx-filters-btn').classList.toggle('bf-chip-on', !!nActive);
    var sortName = BF_SORTS.filter(function (s) { return s[0] === st.sort; })[0] || BF_SORTS[0];
    root.querySelector('.bfx-sort-label').textContent = st.sort === 'new' ? 'Recientes' : sortName[1].replace(' primero', '');

    root.querySelectorAll('[data-quick]').forEach(function (b) {
      var kv = b.dataset.quick.split(':');
      b.classList.toggle('bf-chip-on', st[kv[0]] === kv[1]);
    });

    // Genre chips, most common first; dimmed when tapping would show nothing.
    var gWrap = root.querySelector('.bfx-genres');
    var gc = {};
    books.forEach(function (b) { if (match(b, st, 'g')) b.g.forEach(function (g) { gc[g] = (gc[g] || 0) + 1; }); });
    var gKeys = Object.keys(BF_GENRES).filter(function (g) { return gc[g] || st.g.indexOf(g) >= 0; })
      .sort(function (a, b) { return (st.g.indexOf(b) >= 0) - (st.g.indexOf(a) >= 0) || (gc[b] || 0) - (gc[a] || 0); });
    gWrap.innerHTML = gKeys.map(function (g) {
      return '<button type="button" class="bf-chip' + (st.g.indexOf(g) >= 0 ? ' bf-chip-on' : '') + '" data-g="' + g + '">' +
        BF_GENRES[g] + '<span class="bfx-n">' + (gc[g] || 0) + '</span></button>';
    }).join('');

    var mc = {};
    books.forEach(function (b) { if (match(b, st, 'm')) b.m.forEach(function (m) { mc[m] = (mc[m] || 0) + 1; }); });
    var mWrap = root.querySelector('.bfx-moods');
    var mKeys = Object.keys(BF_MOODS).filter(function (m) { return mc[m] || st.m.indexOf(m) >= 0; });
    mWrap.hidden = !mKeys.length;
    mWrap.querySelector('.bfx-moods-track').innerHTML = mKeys.map(function (m) {
      return '<button type="button" class="bfx-mood' + (st.m.indexOf(m) >= 0 ? ' on' : '') + '" data-m="' + m + '">' +
        '<span class="bfx-mood-emo">' + BF_MOODS[m][0] + '</span>' + BF_MOODS[m][1] + '</button>';
    }).join('');

    // Active filters that live only in the sheet get removable pills.
    var pills = [];
    if (st.estado === 'leido') pills.push(['estado', '', 'Leídos']);
    if (st.saga === 'sueltos') pills.push(['saga', '', 'Sin saga']);
    if (st.len && st.len !== 'corto') pills.push(['len', '', BF_LEN[st.len][0]]);
    if (st.lang) pills.push(['lang', '', BF_LANG[st.lang]]);
    if (st.min) pills.push(['min', '', '★ ' + st.min + '+']);
    root.querySelector('.bfx-active').innerHTML = pills.map(function (p) {
      return '<button type="button" class="bfx-pill" data-drop="' + p[0] + ':' + p[1] + '">' + escHtml(p[2]) + ' <span>×</span></button>';
    }).join('');
    root.querySelector('.bfx-clear').hidden = !nActive;
    root.querySelector('.bfx-empty').hidden = list.length > 0;
    tweenCount(root.querySelector('.bfx-count b'), list.length);

    var head = document.querySelector('.bookflix-library-head h2');
    if (head) head.textContent = st.estado === 'leido' ? 'Leídos' : 'Mi biblioteca';
    // The Leídos tab points here (#estado=leido): reflect it in the tab bar.
    var tabs = document.querySelectorAll('.bookflix-tab');
    tabs.forEach(function (t) {
      var href = t.getAttribute('href') || '';
      if (href.indexOf('estado=leido') >= 0) t.classList.toggle('bf-tab-active', st.estado === 'leido');
      else if (href.indexOf('/newest/') >= 0) t.classList.toggle('bf-tab-active', st.estado !== 'leido');
    });
  }

  function appendCards(upto, first) {
    var grid = root.querySelector('.bfx-grid');
    var html = '';
    var end = Math.min(upto, list.length);
    for (var i = shown; i < end; i++) html += card(list[i], i, first);
    grid.insertAdjacentHTML('beforeend', html);
    grid.querySelectorAll('img.bf-fade:not([data-w])').forEach(function (img) { img.dataset.w = 1; fadeImg(img); });
    shown = end;
  }

  function card(b, i, first) {
    var meta = '';
    if (st.sort === 'top' || st.sort === 'pop') meta = b.r ? '★ ' + b.r.toFixed(1) + (st.sort === 'pop' ? ' · ' + fmtK(b.rc) : '') : '';
    else if (st.sort === 'short') meta = b.p ? b.p + ' pág.' : '';
    else if (st.sort === 'year') meta = b.y || '';
    var badge = b.rd ? '<span class="bookflix-badge-read">✓</span>' : '';
    var series = b.s && b.i ? '<span class="bfx-sbadge">#' + (+b.i % 1 ? b.i : +b.i) + '</span>' : '';
    return '<a class="bookflix-card bookflix-card-lg' + (b.rd ? ' is-read' : '') + (first && i < 18 ? ' bfx-in' : '') +
      '" style="--d:' + (first && i < 18 ? i * 22 : 0) + 'ms" data-id="' + b.id + '" href="/book/' + b.id + '">' +
      '<div class="bookflix-card-cover"><img class="bf-fade" src="/cover/' + b.id + '/md?c=' + b.v + '" alt="" ' +
        (i < 12 ? '' : 'loading="lazy" ') + 'decoding="async">' + badge + series + audioBadge(b.au) + '</div>' +
      '<div class="bookflix-card-info"><div class="bookflix-card-title">' + escHtml(b.t) + '</div>' +
      '<div class="bookflix-card-author">' + escHtml((b.a || []).join(' & ')) + '</div>' +
      (meta ? '<div class="bfx-meta">' + meta + '</div>' : '') + '</div></a>';
  }
  function fmtK(n) { return n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'k' : String(n || 0); }

  function tweenCount(el, to) {
    // Each call owns a token: a stalled rAF (view transition, background tab)
    // that resumes late can never overwrite a newer or final value.
    var tok = el._bfTok = {};
    el.parentNode.lastChild.textContent = to === 1 ? ' libro' : ' libros';
    var from = parseInt(el.textContent, 10) || 0;
    clearTimeout(el._bfT);
    if (from === to) { el.textContent = to; return; }
    var t0 = performance.now(), dur = 380;
    (function step(now) {
      if (el._bfTok !== tok) return;
      var k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = Math.round(from + (to - from) * e);
      if (k < 1) requestAnimationFrame(step);
    })(t0);
    el._bfT = setTimeout(function () {
      if (el._bfTok === tok) { el._bfTok = null; el.textContent = to; }
    }, dur + 60);
  }

  function restoreScroll() {
    try {
      var s = JSON.parse(sessionStorage.getItem('bfx-scroll') || 'null');
      if (s && s.h === location.hash && s.y > 0) {
        if (s.n > shown) appendCards(s.n);
        main.scrollTop = s.y;
      }
    } catch (e) { /* noop */ }
  }

  /* ── bottom sheets ── */
  function openSheet(kind) {
    closeSheet();
    var draft = JSON.parse(JSON.stringify(st));
    var wrap = document.createElement('div');
    wrap.className = 'bfx-sheet-wrap';
    wrap.innerHTML = '<div class="bfx-backdrop"></div><div class="bfx-sheet" role="dialog" aria-modal="true">' +
      '<div class="bfx-grab"></div><div class="bfx-sheet-body"></div></div>';
    document.body.appendChild(wrap);
    var body = wrap.querySelector('.bfx-sheet-body');

    if (kind === 'sort') {
      body.innerHTML = '<h3>Ordenar por</h3>' + BF_SORTS.map(function (s) {
        return '<button type="button" class="bfx-opt' + (st.sort === s[0] ? ' on' : '') + '" data-sort="' + s[0] + '">' +
          s[1] + '<span class="bfx-check">✓</span></button>';
      }).join('');
      body.addEventListener('click', function (e) {
        var b = e.target.closest('[data-sort]'); if (!b) return;
        closeSheet(); setState({ sort: b.dataset.sort });
      });
    } else {
      drawFilters();
      body.addEventListener('click', function (e) {
        var b = e.target.closest('button'); if (!b) return;
        if (b.dataset.k) {
          var k = b.dataset.k, v = b.dataset.v;
          if (k === 'g' || k === 'm') draft[k] = toggle(draft[k], v);
          else draft[k] = draft[k] === v ? '' : v;
          drawFilters();
        } else if (b.classList.contains('bfx-reset')) {
          draft = JSON.parse(JSON.stringify(st));
          ['estado', 'saga', 'len', 'lang', 'min'].forEach(function (k) { draft[k] = ''; });
          draft.g = []; draft.m = [];
          drawFilters();
        } else if (b.classList.contains('bfx-apply')) {
          closeSheet();
          setState(draft);
        }
      });
    }
    wrap.querySelector('.bfx-backdrop').addEventListener('click', closeSheet);
    dragToClose(wrap.querySelector('.bfx-sheet'));
    requestAnimationFrame(function () { requestAnimationFrame(function () { wrap.classList.add('open'); }); });
    document.addEventListener('keydown', escClose);

    function drawFilters() {
      var n = 0; books.forEach(function (b) { if (match(b, draft)) n++; });
      var cnt = function (patch) {
        var s = JSON.parse(JSON.stringify(draft)); for (var p in patch) s[p] = patch[p];
        var c = 0; books.forEach(function (b) { if (match(b, s)) c++; }); return c;
      };
      var seg = function (k, opts) {
        return '<div class="bfx-seg">' + opts.map(function (o) {
          var on = draft[k] === o[0];
          var c = on ? n : cnt((function () { var p = {}; p[k] = o[0]; return p; })());
          return '<button type="button" class="bfx-o' + (on ? ' on' : '') + (c || on ? '' : ' zero') + '" data-k="' + k + '" data-v="' + o[0] + '">' +
            o[1] + (o[2] ? '<small>' + o[2] + '</small>' : '') + '</button>';
        }).join('') + '</div>';
      };
      var multi = function (k, dict, emoji) {
        return '<div class="bfx-wrapchips">' + Object.keys(dict).map(function (v) {
          var on = draft[k].indexOf(v) >= 0;
          var c = cnt((function () { var p = {}; p[k] = [v]; return p; })()); // this option alone, other facets applied
          var label = emoji ? dict[v][0] + ' ' + dict[v][1] : dict[v];
          return '<button type="button" class="bf-chip' + (on ? ' bf-chip-on' : '') + (c ? '' : ' zero') + '" data-k="' + k + '" data-v="' + v + '">' +
            label + '<span class="bfx-n">' + c + '</span></button>';
        }).join('') + '</div>';
      };
      body.innerHTML =
        '<div class="bfx-sheet-head"><h3>Filtros</h3><button type="button" class="bfx-reset">Limpiar todo</button></div>' +
        '<section><h4>Estado</h4>' + seg('estado', [['sinleer', 'Sin leer'], ['leido', 'Leídos']]) + '</section>' +
        '<section><h4>Sagas</h4>' + seg('saga', [['primeros', 'Solo 1º tomo', 'y libros sueltos'], ['sueltos', 'Sin saga']]) + '</section>' +
        '<section><h4>Género</h4>' + multi('g', BF_GENRES) + '</section>' +
        '<section><h4>Mood</h4>' + multi('m', BF_MOODS, true) + '</section>' +
        '<section><h4>Extensión</h4>' + seg('len', [['corto', BF_LEN.corto[0], BF_LEN.corto[1]], ['medio', BF_LEN.medio[0], BF_LEN.medio[1]], ['largo', BF_LEN.largo[0], BF_LEN.largo[1]]]) + '</section>' +
        '<section><h4>Valoración en Hardcover</h4>' + seg('min', [['3.5', '★ 3.5+'], ['4', '★ 4+'], ['4.3', '★ 4.3+']]) + '</section>' +
        '<section><h4>Idioma</h4>' + seg('lang', [['eng', 'Inglés'], ['spa', 'Español'], ['otro', 'Otros']]) + '</section>' +
        '<div class="bfx-sheet-foot"><button type="button" class="bookflix-btn bookflix-btn-primary bfx-apply"' + (n ? '' : ' disabled') + '>' +
          (n ? 'Ver ' + n + (n === 1 ? ' libro' : ' libros') : 'Sin resultados') + '</button></div>';
    }
  }
  function escClose(e) { if (e.key === 'Escape') closeSheet(); }
  function closeSheet() {
    document.removeEventListener('keydown', escClose);
    document.querySelectorAll('.bfx-sheet-wrap, .bfx-spot').forEach(function (w) {
      w.classList.remove('open');
      setTimeout(function () { w.remove(); }, 320);
    });
  }
  function dragToClose(sheet) {
    var y0 = null, dy = 0;
    sheet.addEventListener('touchstart', function (e) {
      if (sheet.querySelector('.bfx-sheet-body').scrollTop > 0 && !e.target.closest('.bfx-grab')) return;
      y0 = e.touches[0].clientY; dy = 0; sheet.style.transition = 'none';
    }, { passive: true });
    sheet.addEventListener('touchmove', function (e) {
      if (y0 === null) return;
      dy = Math.max(0, e.touches[0].clientY - y0);
      sheet.style.transform = 'translateY(' + dy + 'px)';
    }, { passive: true });
    sheet.addEventListener('touchend', function () {
      if (y0 === null) return;
      sheet.style.transition = ''; sheet.style.transform = '';
      if (dy > 110) closeSheet();
      y0 = null;
    });
  }

  /* ── 🎲 Sorpréndeme: random pick from the current view (unread first) ── */
  function spotlight() {
    var pool = list.filter(function (b) { return !b.rd; });
    if (!pool.length) pool = list;
    if (!pool.length) return;
    var b = pool[Math.floor(Math.random() * pool.length)];
    closeSheet();
    var w = document.createElement('div');
    w.className = 'bfx-spot';
    var why = [];
    if (b.r) why.push('★ ' + b.r.toFixed(1) + (b.rc ? ' · ' + fmtK(b.rc) + ' votos' : ''));
    if (b.p) why.push(b.p + ' páginas');
    if (b.s) why.push(escHtml(b.s) + (b.i ? ' #' + (+b.i % 1 ? b.i : +b.i) : ''));
    var tags = b.m.map(function (m) { return BF_MOODS[m] ? BF_MOODS[m][0] + ' ' + BF_MOODS[m][1] : ''; })
      .concat(b.g.map(function (g) { return BF_GENRES[g] || ''; })).filter(Boolean).slice(0, 4);
    w.innerHTML = '<div class="bfx-spot-bg" style="--bf-amb:url(&quot;/cover/' + b.id + '/sm?c=' + b.v + '&quot;)"></div>' +
      '<div class="bfx-spot-card">' +
        '<div class="bfx-spot-kicker">🎲 Tu próxima lectura podría ser…</div>' +
        '<img class="bfx-spot-cover" src="/cover/' + b.id + '/md?c=' + b.v + '" alt="">' +
        '<h3>' + escHtml(b.t) + '</h3><div class="bfx-spot-author">' + escHtml((b.a || []).join(' & ')) + '</div>' +
        (why.length ? '<div class="bfx-spot-why">' + why.join(' · ') + '</div>' : '') +
        (tags.length ? '<div class="bfx-spot-tags">' + tags.map(function (t) { return '<span>' + t + '</span>'; }).join('') + '</div>' : '') +
        '<div class="bfx-spot-actions"><a class="bookflix-btn bookflix-btn-primary" href="/book/' + b.id + '">Ver libro</a>' +
        '<button type="button" class="bookflix-btn bookflix-btn-secondary bfx-again">🎲 Otro</button></div>' +
        '<button type="button" class="bfx-spot-x" aria-label="Cerrar">×</button>' +
      '</div>';
    document.body.appendChild(w);
    w.addEventListener('click', function (e) {
      if (e.target.closest('.bfx-again')) { spotlight(); return; }
      if (e.target === w || e.target.closest('.bfx-spot-x') || e.target.classList.contains('bfx-spot-bg')) closeSheet();
    });
    document.addEventListener('keydown', escClose);
    requestAnimationFrame(function () { requestAnimationFrame(function () { w.classList.add('open'); }); });
  }
  return true;
}
