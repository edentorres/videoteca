/* Bookflix ABS theme injector — loaded via <script> in index.html.
   Mirrors patches/calibre-web-netflix.css's palette/tokens so the
   ebook and audiobook fronts read as one product. */
(function () {
  var CSS = `
/* ── Bookflix ABS theme — same palette as Calibre-Web's Bookflix ── */
:root {
  --bf-bg:           #111111;
  --bf-surface:      #181818;
  --bf-surface-2:    #1c1c1c;
  --bf-surface-3:    #222222;
  --bf-line:         rgba(255,255,255,0.08);
  --bf-line-soft:    rgba(255,255,255,0.14);
  --bf-accent:       #e50914;
  --bf-accent-hover: #f40612;
  --bf-text:         #ffffff;
  --bf-muted:        rgba(255,255,255,0.60);
  --bf-faint:        rgba(255,255,255,0.36);
  --bf-warn:         #ffd060;
  --bf-error:        #ff8080;
  --bf-radius:       6px;
}

/* ABS's own Tailwind v4 tokens — most components read color from
   these, so overriding them cascades through the sidebar, buttons,
   and active states without chasing ABS's own class names (verified
   live against ghcr.io/advplyr/audiobookshelf:latest; re-check the
   DOM after an ABS upgrade if colors regress). */
:root {
  --color-bg: var(--bf-bg) !important;
  --color-primary: var(--bf-surface) !important;
  --color-accent: var(--bf-accent) !important;
  --bookshelf-divider-bg: var(--bf-surface) !important;
  --bookshelf-texture-img: none !important;
  --radius-sm: .375rem !important;
  --font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif !important;
}

/* ABS hardcodes its "selected/active" accent as literal Tailwind
   yellow-400 in several components instead of --color-accent. */
.bg-yellow-400     { background-color: var(--bf-accent) !important; }
.text-yellow-400   { color: var(--bf-accent) !important; }
.border-yellow-400 { border-color: var(--bf-accent) !important; }

html, body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif !important;
  -webkit-font-smoothing: antialiased !important;
  background: var(--bf-bg) !important;
  color: var(--bf-text) !important;
}

h1, h2, h3, h4, h5, h6 { font-family: inherit !important; font-weight: 700 !important; }

#app, #__nuxt, #app > div { background: var(--bf-bg) !important; }

/* Sidebar */
#side-nav, .side-nav, nav#side-nav {
  background: #0d0d0d !important;
  border-right: 1px solid var(--bf-line) !important;
}
#side-nav a, .side-nav a {
  color: var(--bf-muted) !important;
  border-radius: var(--bf-radius) !important;
}
#side-nav a:hover, .side-nav a:hover {
  background: rgba(255,255,255,0.05) !important;
  color: var(--bf-text) !important;
}
#side-nav a.router-link-active, .side-nav a.router-link-active,
#side-nav a.nuxt-link-active, .side-nav a.nuxt-link-active {
  background: rgba(229,9,20,0.10) !important;
  color: var(--bf-text) !important;
  border-left: 3px solid var(--bf-accent) !important;
}

/* App bar / topbar */
.app-bar, [class*="app-bar"] {
  background: rgba(17,17,17,0.94) !important;
  border-bottom: 1px solid var(--bf-line) !important;
  backdrop-filter: blur(12px) !important;
  -webkit-backdrop-filter: blur(12px) !important;
}

/* Main content backgrounds */
.bg-bg, [class*="bg-bg"], main, .main, #content, #main-content {
  background: var(--bf-bg) !important;
}
.bg-primary, .bg-primary-dark { background: var(--bf-surface) !important; }

/* ── Library cards / books ── */
.library-item, [class*="library-item"] {
  border-radius: var(--bf-radius) !important;
  overflow: hidden !important;
  transition: transform .2s cubic-bezier(.34,1.2,.64,1), box-shadow .2s !important;
}
.library-item:hover, [class*="library-item"]:hover {
  transform: translateY(-5px) scale(1.03) !important;
  box-shadow: 0 14px 36px rgba(0,0,0,.8), 0 0 0 2px rgba(229,9,20,.55) !important;
}

/* Cover images */
.covers-book-cover img, [class*="covers"] img, [class*="cover"] img {
  border-radius: 4px !important;
}

/* ── Player bar ── */
.audio-player, #audio-player {
  background: rgba(17,17,17,0.97) !important;
  border-top: 1px solid var(--bf-line) !important;
  backdrop-filter: blur(20px) !important;
}
.player-track-bar, [class*="track-bar"] {
  background: var(--bf-line) !important;
}
.player-track-bar > *, [class*="track-bar"] > * {
  background: var(--bf-accent) !important;
}

/* ── Buttons ── */
.ui-btn, [class*="ui-btn"] { border-radius: var(--bf-radius) !important; font-weight: 600 !important; }
.ui-btn.bg-success, button.bg-success, [class*="btn-success"] {
  background: var(--bf-accent) !important;
  border: none !important;
  color: #fff !important;
}
.ui-btn.bg-success:hover, [class*="btn-success"]:hover { background: var(--bf-accent-hover) !important; }

/* ── Inputs ── */
input:not([type=range]):not([type=checkbox]):not([type=radio]),
select, textarea {
  background: rgba(255,255,255,0.07) !important;
  border: 1px solid var(--bf-line) !important;
  color: var(--bf-text) !important;
  border-radius: var(--bf-radius) !important;
}
input:not([type=range]):not([type=checkbox]):not([type=radio]):focus,
select:focus, textarea:focus {
  border-color: rgba(255,255,255,0.28) !important;
  outline: none !important;
  box-shadow: none !important;
  background: rgba(255,255,255,0.10) !important;
}

/* ── Modals ── */
.modal-bg, [class*="modal-bg"] {
  background: rgba(0,0,0,0.78) !important;
  backdrop-filter: blur(8px) !important;
}
[class*="modal"] .bg-bg, [class*="modal"] > div {
  background: #1a1a1a !important;
  border: 1px solid var(--bf-line) !important;
  border-radius: 8px !important;
}

/* ── Progress bars ── */
[class*="progress-bar"]:not([class*="track"]):not([class*="bg-"]) {
  background: var(--bf-accent) !important;
  border-radius: 999px !important;
}

/* ── Scrollbars ── */
::-webkit-scrollbar          { width: 6px; height: 6px; }
::-webkit-scrollbar-track    { background: transparent; }
::-webkit-scrollbar-thumb    { background: rgba(255,255,255,0.14); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: rgba(255,255,255,0.24); }
* { scrollbar-width: thin; scrollbar-color: rgba(255,255,255,0.14) transparent; }

/* ── Tables ── */
th {
  background: rgba(255,255,255,0.04) !important;
  color: var(--bf-muted) !important;
  font-size: 11px !important;
  text-transform: uppercase !important;
  letter-spacing: 0.07em !important;
  font-weight: 700 !important;
  border-bottom: 1px solid var(--bf-line) !important;
}
td { border-bottom: 1px solid var(--bf-line) !important; }
tr:hover td { background: rgba(255,255,255,0.04) !important; }

/* ── Bookshelf toolbar ── */
.bookshelf-toolbar, [class*="bookshelf-toolbar"], [class*="shelf-toolbar"] {
  background: rgba(17,17,17,0.85) !important;
  border-bottom: 1px solid var(--bf-line) !important;
  backdrop-filter: blur(10px) !important;
}

/* ── Badges / chips ── */
[class*="badge"], [class*="count-badge"] {
  background: var(--bf-accent) !important;
  color: #fff !important;
  border-radius: 999px !important;
}

/* ── Series / sequence labels ── */
.series-sequence-label, [class*="sequence-label"],
[class*="series-label"], [class*="type-label"] {
  background: rgba(229,9,20,0.12) !important;
  border: 1px solid rgba(229,9,20,0.3) !important;
  color: #ff6a6f !important;
  border-radius: var(--bf-radius) !important;
  font-size: 10px !important;
  letter-spacing: 0.04em !important;
}

/* ── Loading indicator ── */
#nuxt-loading > div {
  border-color: var(--bf-line) !important;
  border-left-color: var(--bf-accent) !important;
}
`;

  function inject() {
    // Remove previous injection if re-running
    var old = document.getElementById('jb-custom-css');
    if (old) old.remove();
    // Create and append style
    var s = document.createElement('style');
    s.id = 'jb-custom-css';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  // Inject immediately (for any static content)
  inject();
  // Re-inject after DOMContentLoaded and load (beat Vue hydration)
  document.addEventListener('DOMContentLoaded', inject);
  window.addEventListener('load', inject);
  // One more pass 1.2s after load to beat any late-firing Vue style injections
  window.addEventListener('load', function () { setTimeout(inject, 1200); });
})();
