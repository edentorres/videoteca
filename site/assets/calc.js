/*
  videoteca: Rent vs Own calculator (pure math, no DOM).
  Spec: media-stack docs/business/MENSAJE_PRODUCTO.md, section 4.

  EDIT HERE: every default price lives in PRICES. Update "checked" when you re-check them.
  Sources: Variety/Deloitte (average household $69, 4 services), MacRumors/Yahoo Finance
  (Netflix), Stream-Wiser (Disney+, Hulu, HBO Max), iDrop News (Spotify), SubBuddy (Audible,
  Kindle Unlimited, Libro.fm), EIA table 5.6.A (electricity). Movie, ebook, album and new-PC
  amortization are our estimates.
*/
(function (root) {
  'use strict';

  var PRICES = {
    checked: 'November 2026',
    averageHousehold: 69,          // Deloitte Digital Media Trends 2026, via Variety
    averageHouseholdServices: 4,
    services: [
      { id: 'netflix', name: 'Netflix Standard', price: 19.99 },
      { id: 'disney', name: 'Disney+ (no ads)', price: 21.49 },
      { id: 'hulu', name: 'Hulu (no ads)', price: 21.49 },
      { id: 'hbo', name: 'HBO Max Standard', price: 18.49 }
    ],
    music: 12.99,                  // Spotify Premium
    audible: 14.95,                // Audible Premium Plus
    kindleUnlimited: 11.99,
    audiobook: 14.99,              // Libro.fm membership, one DRM-free audiobook
    movie: 15,                     // estimate
    ebook: 11.99,                  // estimate
    album: 9,                      // one Bandcamp album, approx.
    serverHavePc: 1.60,            // 12 W x 24 h x 365 = ~105 kWh/yr at EIA 18.27 c/kWh
    serverNewPc: 6.60              // + ~$5/mo amortizing a ~$240 mini PC over 4 years (estimate)
  };

  var SAME_PRICE_BAND = 3;         // |books delta| under $3/mo => "Same price, but yours"

  function num(v, fallback) {
    var n = typeof v === 'number' ? v : parseFloat(v);
    return isFinite(n) && n >= 0 ? n : (fallback || 0);
  }

  function defaults() {
    return {
      videoMode: 'average',        // 'average' (one toggle, $69) or 'pick'
      services: PRICES.services.map(function (s) { return { id: s.id, on: true, price: s.price }; }),
      music: { on: true, price: PRICES.music },
      audible: { on: true, price: PRICES.audible },
      kindleUnlimited: { on: true, price: PRICES.kindleUnlimited },
      movies: 2, moviePrice: PRICES.movie,
      audiobooks: 1, audiobookPrice: PRICES.audiobook,
      ebooks: 1, ebookPrice: PRICES.ebook,
      keptServices: 0,
      years: 40,
      havePc: true
    };
  }

  function compute(i) {
    var videoRent, videoCount;
    if (i.videoMode === 'pick') {
      var on = (i.services || []).filter(function (s) { return s.on; });
      videoCount = on.length;
      videoRent = on.reduce(function (t, s) { return t + num(s.price); }, 0);
    } else {
      videoCount = PRICES.averageHouseholdServices;
      videoRent = PRICES.averageHousehold;
    }
    // A service you keep is priced at the average of the services you pay for now.
    var perService = videoCount ? videoRent / videoCount : 0;
    var kept = Math.min(Math.floor(num(i.keptServices)), videoCount);
    var ownVideo = num(i.movies) * num(i.moviePrice) + kept * perService;
    var videoSaving = videoRent - ownVideo;

    var audible = i.audible && i.audible.on ? num(i.audible.price) : 0;
    var ku = i.kindleUnlimited && i.kindleUnlimited.on ? num(i.kindleUnlimited.price) : 0;
    var booksRent = audible + ku;
    var booksOwn = num(i.audiobooks) * num(i.audiobookPrice) + num(i.ebooks) * num(i.ebookPrice);
    var booksDelta = booksRent - booksOwn;

    var musicRent = i.music && i.music.on ? num(i.music.price) : 0;  // never in the net

    var server = i.havePc ? PRICES.serverHavePc : PRICES.serverNewPc;
    var rent = videoRent + musicRent + booksRent;
    var net = videoSaving + booksDelta - server;
    var years = Math.min(Math.max(Math.round(num(i.years, 40)), 1), 50);
    var months = 12 * years;

    var videoLabel = (videoRent === 0 && ownVideo === 0) ? 'none'
      : videoSaving >= 1 ? 'saving' : videoSaving <= -1 ? 'more' : 'same';
    var booksLabel = (booksRent === 0 && booksOwn === 0) ? 'none'
      : Math.abs(booksDelta) < SAME_PRICE_BAND ? 'same' : booksDelta < 0 ? 'more' : 'less';

    return {
      years: years,
      months: months,
      rent: rent,
      lifetimeRent: rent * months,
      audibleKept: audible > 0,
      videoRent: videoRent,
      videoCount: videoCount,
      keptServices: kept,
      ownVideo: ownVideo,
      videoSaving: videoSaving,
      videoLabel: videoLabel,
      booksRent: booksRent,
      booksOwn: booksOwn,
      booksDelta: booksDelta,
      booksLabel: booksLabel,
      musicRent: musicRent,
      album: PRICES.album,
      server: server,
      net: net,
      netLifetime: net * months,
      library: {
        movies: num(i.movies) * months,
        audiobooks: num(i.audiobooks) * months,
        ebooks: num(i.ebooks) * months
      }
    };
  }

  var api = { PRICES: PRICES, defaults: defaults, compute: compute, SAME_PRICE_BAND: SAME_PRICE_BAND };
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; }
  else { root.VideotecaCalc = api; }
})(this);
