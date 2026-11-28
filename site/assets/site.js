/* videoteca site: reveal-on-scroll, counting numbers, site-data (links + videos),
   the "bill" and "cancel" visuals, and the Rent vs Own calculator UI.
   Everything here is progressive enhancement: the HTML already shows final values. */
(function () {
  'use strict';
  var doc = document;
  window.__videoteca = true; // tells the <head> fallback that enhancement is running
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var hasIO = 'IntersectionObserver' in window;

  function $(s, r) { return (r || doc).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || doc).querySelectorAll(s)); }
  function onView(el, fn, threshold) {
    if (!hasIO) { fn(); return; }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { io.disconnect(); fn(); } });
    }, { threshold: threshold || 0.25 });
    io.observe(el);
  }

  /* ---------- number formatting + count-up ---------- */
  function money(v, dec) {
    var neg = v < 0; v = Math.abs(v);
    var s = v.toLocaleString('en-US', { minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0 });
    return (neg ? '-$' : '$') + s;
  }
  function kmoney(v) { // about-style rounding for lifetime nets
    var a = Math.abs(v);
    if (a >= 1000) return '$' + (a / 1000).toFixed(1) + 'k';
    return '$' + Math.round(a).toLocaleString('en-US');
  }
  function int(v) { return Math.round(v).toLocaleString('en-US'); }
  var FORMATS = {
    money0: function (v) { return money(v, 0); },
    money2: function (v) { return money(v, 2); },
    abs0: function (v) { return '$' + Math.round(Math.abs(v)).toLocaleString('en-US'); },
    k: kmoney,
    int: int
  };
  function countTo(el, to, fmt, from) {
    var f = FORMATS[fmt] || FORMATS.int;
    var start = typeof from === 'number' ? from : (typeof el._v === 'number' ? el._v : 0);
    el._v = to;
    if (reduced || start === to) { el.textContent = f(to); return; }
    var t0 = null, dur = 700;
    if (el._raf) cancelAnimationFrame(el._raf);
    function step(t) {
      if (t0 === null) t0 = t;
      var p = Math.min((t - t0) / dur, 1);
      var e = 1 - Math.pow(1 - p, 3);
      el.textContent = f(start + (to - start) * e);
      if (p < 1) el._raf = requestAnimationFrame(step);
    }
    el._raf = requestAnimationFrame(step);
  }

  /* ---------- reveal ---------- */
  var reveals = $$('.reveal');
  if (reduced || !hasIO) { reveals.forEach(function (el) { el.classList.add('in'); }); }
  else {
    var rio = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); rio.unobserve(e.target); } });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    reveals.forEach(function (el) { rio.observe(el); });
  }

  /* ---------- static counters: <span data-count="39355" data-fmt="money0"> ---------- */
  $$('[data-count]').forEach(function (el) {
    var to = parseFloat(el.getAttribute('data-count'));
    el._v = to;
    if (reduced) return;
    onView(el, function () { countTo(el, to, el.getAttribute('data-fmt'), 0); }, 0.6);
  });

  /* ---------- site-data: links + videos ---------- */
  var dataEl = $('#site-data');
  if (dataEl) {
    var data = {};
    try { data = JSON.parse(dataEl.textContent); } catch (e) { data = {}; }
    var links = data.links || {};
    $$('[data-link]').forEach(function (a) {
      var url = links[a.getAttribute('data-link')];
      if (url) { a.href = url; a.rel = 'noopener'; a.hidden = false; }
      else { a.hidden = true; }
    });
    var grid = $('#video-grid');
    if (grid && data.videos) {
      grid.replaceChildren();
      data.videos.forEach(function (v) {
        var el = doc.createElement('article');
        el.className = 'video reveal in';
        var thumb = doc.createElement(v.youtube ? 'button' : 'div');
        thumb.className = 'thumb' + (v.youtube ? '' : ' soon');
        var n = doc.createElement('span'); n.className = 'epnum'; n.setAttribute('aria-hidden', 'true');
        n.textContent = String(v.n).padStart(2, '0');
        if (v.youtube) {
          thumb.type = 'button';
          thumb.setAttribute('aria-label', 'Play: ' + v.title);
          var img = doc.createElement('img');
          img.loading = 'lazy'; img.alt = '';
          img.src = 'https://i.ytimg.com/vi/' + encodeURIComponent(v.youtube) + '/hqdefault.jpg';
          var play = doc.createElement('span'); play.className = 'play';
          thumb.append(img, play);
          // privacy: nothing loads from YouTube until the visitor clicks
          thumb.addEventListener('click', function () {
            var f = doc.createElement('iframe');
            f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(v.youtube) + '?autoplay=1&rel=0';
            f.allow = 'autoplay; encrypted-media; picture-in-picture'; f.allowFullscreen = true;
            f.title = v.title;
            thumb.replaceChildren(f);
          }, { once: true });
        } else {
          var b = doc.createElement('span'); b.className = 'badge'; b.textContent = 'Coming soon';
          thumb.append(n, b);
        }
        var meta = doc.createElement('div'); meta.className = 'meta';
        var ep = doc.createElement('div'); ep.className = 'ep'; ep.textContent = 'Episode ' + v.n;
        var h = doc.createElement('h3'); h.textContent = v.title;
        var p = doc.createElement('p'); p.textContent = v.blurb;
        meta.append(ep, h, p);
        el.append(thumb, meta);
        grid.append(el);
      });
    }
    var note = $('#shorts-note');
    if (note && data.shorts) {
      var live = data.shorts.filter(function (s) { return s.youtube; });
      if (live.length) {
        note.textContent = 'Quick tips as Shorts: ';
        live.forEach(function (s, i) {
          var a = doc.createElement('a');
          a.href = 'https://www.youtube.com/shorts/' + encodeURIComponent(s.youtube);
          a.textContent = s.title; a.rel = 'noopener';
          if (i) note.append(' · ');
          note.append(a);
        });
      }
    }
  }

  /* ---------- the bill: chips stack in, years fill up, total counts ---------- */
  var bill = $('.bill-anim');
  if (bill && !reduced) {
    var chips = $$('.chip', bill), years = $$('.years i', bill);
    var yearTotal = $('[data-bill-total]', bill), yearCap = $('[data-bill-years]', bill);
    var perYear = parseFloat(bill.getAttribute('data-per-year'));
    years.forEach(function (y) { y.classList.remove('on'); });
    if (yearTotal) yearTotal.textContent = '$0';
    onView(bill, function () {
      bill.classList.add('play');
      chips.forEach(function (c, i) { c.style.transitionDelay = (i * 0.12) + 's'; });
      var i = 0;
      setTimeout(function tick() {
        if (i >= years.length) return;
        years[i].classList.add('on'); i++;
        if (yearTotal) yearTotal.textContent = money(Math.round(perYear * i), 0);
        if (yearCap) yearCap.textContent = i + (i === 1 ? ' year' : ' years');
        setTimeout(tick, 45);
      }, chips.length * 120 + 300);
    }, 0.35);
  } else if (bill) { bill.classList.add('play'); }

  /* ---------- cancel demo ---------- */
  var demo = $('.cancel-demo');
  if (demo) {
    var rented = $('.rented', demo), btn = $('[data-cancel]', demo);
    function setDark(on) {
      rented.classList.toggle('dark', on);
      btn.textContent = on ? 'Undo: subscribe again' : 'Cancel the subscriptions';
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    setDark(false);
    btn.addEventListener('click', function () { setDark(!rented.classList.contains('dark')); });
    if (reduced) setDark(true);
    else onView(demo, function () { setTimeout(function () { setDark(true); }, 1200); }, 0.5);
  }

  /* ---------- calculator ---------- */
  var form = $('#calc-form');
  if (form && window.VideotecaCalc) {
    var C = window.VideotecaCalc, P = C.PRICES;
    var f = function (n) { return form.elements[n]; };
    var checked = $('[data-prices-checked]'); if (checked) checked.textContent = P.checked;

    // fill defaults from the PRICES object (the HTML repeats them for no-JS readers)
    function fillPrices() {
      P.services.forEach(function (s) { if (f('svc-' + s.id + '-price')) f('svc-' + s.id + '-price').value = s.price.toFixed(2); });
      f('music-price').value = P.music.toFixed(2);
      f('audible-price').value = P.audible.toFixed(2);
      f('ku-price').value = P.kindleUnlimited.toFixed(2);
      f('movie-price').value = P.movie.toFixed(2);
      f('audiobook-price').value = P.audiobook.toFixed(2);
      f('ebook-price').value = P.ebook.toFixed(2);
    }
    fillPrices();

    function read() {
      return {
        videoMode: f('video-mode').value,
        services: P.services.map(function (s) {
          return { id: s.id, on: f('svc-' + s.id).checked, price: f('svc-' + s.id + '-price').value };
        }),
        music: { on: f('music').checked, price: f('music-price').value },
        audible: { on: f('audible').checked, price: f('audible-price').value },
        kindleUnlimited: { on: f('ku').checked, price: f('ku-price').value },
        movies: f('movies').value, moviePrice: f('movie-price').value,
        audiobooks: f('audiobooks').value, audiobookPrice: f('audiobook-price').value,
        ebooks: f('ebooks').value, ebookPrice: f('ebook-price').value,
        keptServices: f('kept').value,
        years: f('years').value,
        havePc: f('have-pc').value === 'yes'
      };
    }

    var out = {};
    $$('[data-out]').forEach(function (el) { out[el.getAttribute('data-out')] = el; });
    function setNum(key, v, fmt) { if (out[key]) countTo(out[key], v, fmt); }
    function setText(key, t) { if (out[key]) out[key].textContent = t; }
    function setTag(key, cls, t) { var el = out[key]; if (!el) return; el.className = 'tag ' + cls; el.textContent = t; }
    function per(v) { return '$' + Math.round(Math.abs(v)).toLocaleString('en-US') + '/mo'; }
    var liveTimer;

    function render(first) {
      var input = read();
      var svcList = $('#svc-list');
      var pick = input.videoMode === 'pick';
      svcList.hidden = !pick;
      $$('input', svcList).forEach(function (i) { i.disabled = !pick; });
      $$('.svc-price').forEach(function (i, k) { i.disabled = !pick || !input.services[k].on; });
      f('music-price').disabled = !input.music.on;
      f('audible-price').disabled = !input.audible.on;
      f('ku-price').disabled = !input.kindleUnlimited.on;

      var r = C.compute(input);
      f('kept').max = r.videoCount;
      setText('years', r.years + (r.years === 1 ? ' year' : ' years'));
      $$('[data-out-years]').forEach(function (el) { el.textContent = r.years + (r.years === 1 ? ' year' : ' years'); });

      // 1. lifetime rent
      setNum('lifetimeRent', r.lifetimeRent, 'money0');
      setText('kept', r.audibleKept
        ? 'Kept at the end: only the audiobooks you got from Audible, and they play only in Audible’s apps and approved devices. Everything else: nothing.'
        : 'Kept at the end: nothing.');

      // 2. library
      setNum('libMovies', r.library.movies, 'int');
      setNum('libAudiobooks', r.library.audiobooks, 'int');
      setNum('libEbooks', r.library.ebooks, 'int');

      // 3. rows
      if (r.videoLabel === 'saving') { setTag('videoTag', 'ok', 'Real saving: ~' + per(r.videoSaving)); }
      else if (r.videoLabel === 'more') { setTag('videoTag', 'bad', 'Costs more: ~' + per(r.videoSaving)); }
      else if (r.videoLabel === 'same') { setTag('videoTag', 'warn', 'About the same'); }
      else { setTag('videoTag', 'info', 'Not included'); }
      setText('videoMath', r.videoLabel === 'none' ? 'No video services or movie purchases selected.'
        : 'You pay ' + money(r.videoRent, 2) + '/mo now. Owning: ' + money(r.ownVideo, 2) + '/mo'
          + (r.keptServices ? ' (movies + ' + r.keptServices + ' service' + (r.keptServices > 1 ? 's' : '') + ' you keep)' : ' in movies') + '.');

      if (r.booksLabel === 'same') { setTag('booksTag', 'warn', 'Same price, but yours'); }
      else if (r.booksLabel === 'more') { setTag('booksTag', 'bad', 'Costs ~' + per(r.booksDelta) + ' more, but yours'); }
      else if (r.booksLabel === 'less') { setTag('booksTag', 'warn', '~' + per(r.booksDelta) + ' less, because you’d buy less'); }
      else { setTag('booksTag', 'info', 'Not included'); }
      setText('booksMath', r.booksLabel === 'none' ? 'No book subscriptions or purchases selected.'
        : 'Subscriptions: ' + money(r.booksRent, 2) + '/mo. Buying: ' + money(r.booksOwn, 2) + '/mo, and the files are yours.');

      if (r.musicRent > 0) {
        setTag('musicTag', 'info', 'Cheaper, but not the same thing');
        setText('musicMath', '1 album/month ≈ $' + r.album + ' vs ' + money(r.musicRent, 2) + '/mo: cheaper, not equivalent. One album isn’t a whole catalog, so music is never counted in the net.');
      } else {
        setTag('musicTag', 'info', 'Not included');
        setText('musicMath', 'Music is never counted in the net either way.');
      }

      // 4. net
      setText('netLabel', r.net >= 0 ? 'Honest net: you’d spend about' : 'Honest net: owning would cost about');
      setNum('netMonthly', r.net, 'abs0');
      setText('netWord', r.net >= 0 ? 'less a month' : 'more a month');
      setNum('netLifetime', r.netLifetime, 'k');
      setText('netDir', r.net >= 0 ? 'less' : 'more');
      setText('netMath', 'Video ' + money(r.videoSaving, 2) + ' + books ' + money(r.booksDelta, 2)
        + ' − server ' + money(r.server, 2) + ' = ' + money(r.net, 2) + '/mo, × 12 × ' + r.years + '. Music not counted.');

      if (!first) {
        clearTimeout(liveTimer);
        liveTimer = setTimeout(function () {
          setText('live', 'Lifetime rent ' + money(r.lifetimeRent, 0) + '. Net: about ' + per(r.net)
            + (r.net >= 0 ? ' less' : ' more') + ', about ' + kmoney(r.netLifetime) + ' over ' + r.years + ' years.');
        }, 800);
      }
    }
    form.addEventListener('input', function () { render(false); });
    form.addEventListener('change', function () { render(false); });
    form.addEventListener('submit', function (e) { e.preventDefault(); });
    var reset = $('[data-calc-reset]');
    if (reset) reset.addEventListener('click', function () { setTimeout(function () { fillPrices(); render(false); }, 0); });

    // seed the output elements so the first render counts up when the panel scrolls into view
    var results = $('.results');
    Object.keys(out).forEach(function (k) { if (typeof out[k]._v !== 'number') out[k]._v = 0; });
    if (reduced) render(true);
    else onView(results, function () { render(true); }, 0.3);
    // form state (hidden service list etc.) must be right even before the panel is seen
    $('#svc-list').hidden = f('video-mode').value !== 'pick';
  }
  // ---- Tabs (install: one per OS, picks yours; tour: one per app). Without JS every
  // panel shows. Arrow keys / Home / End move between tabs.
  function initTabs(root, firstId) {
    var tabs = $$("[role=tab]", root);
    if (!tabs.length) return;
    var select = function (tab, focus) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute("aria-selected", on ? "true" : "false");
        t.tabIndex = on ? 0 : -1;
        doc.getElementById(t.getAttribute("aria-controls")).hidden = !on;
      });
      if (focus) tab.focus();
    };
    root.classList.add("js-tabs");
    $("[role=tablist]", root).hidden = false;
    select(doc.getElementById(firstId) || tabs[0]);
    tabs.forEach(function (t, i) {
      t.addEventListener("click", function () { select(t); });
      t.addEventListener("keydown", function (e) {
        var j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
        if (j === null) return;
        e.preventDefault();
        select(tabs[(j + tabs.length) % tabs.length], true);
      });
    });
  }
  var osRoot = $("[data-os-tabs]");
  if (osRoot) {
    var ua = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent || "";
    initTabs(osRoot, /mac/i.test(ua) ? "tab-mac" : (/linux|x11/i.test(ua) && !/android/i.test(navigator.userAgent) ? "tab-linux" : "tab-win"));
  }
  $$("[data-tabs]").forEach(function (root) { initTabs(root); });
})();
