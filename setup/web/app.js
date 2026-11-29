// videoteca setup + home page. No build step, no libraries.
(function () {
  "use strict";

  var T = {
    en: {
      otherLang: "Español", loading: "Loading…",
      welcomeTitle: "Let's set up your videoteca",
      welcomeLead: "Choose a name and a password. You'll use them to sign in to your movies, your books and your audiobooks, on this computer, your TV and your phone.",
      nameLabel: "Your name", nameHint: "Letters, numbers and spaces. For example: Mom.",
      passLabel: "Password", passHint: "At least 6 characters. Write it down somewhere safe.",
      show: "Show", hide: "Hide", start: "Set it up",
      errName: "Type a name: letters, numbers and spaces, up to 40.",
      errPass: "The password needs at least 6 characters.",
      errAlready: "videoteca is already set up. Reloading…",
      errNetwork: "videoteca isn't answering. Is Docker Desktop open?",
      progressTitle: "Setting things up…",
      progressLead: "This takes a few minutes the first time. You can leave this page open and do something else.",
      step_wait: "Starting the apps", step_jellyfin: "Movies & shows", step_books: "Books (Bookflix)",
      step_audiobooks: "Audiobooks", step_finish: "Finishing",
      st_running: "working…", st_done: "done", st_failed: "didn't work", st_pending: "",
      note_theme: "done (without the videoteca look; your library works fine)",
      failedTitle: "Something didn't work.", retry: "Try again",
      hi: "Hi", homeLead: "Your library is ready. Sign in to each app with the name and password you chose.",
      movies: "Movies & shows", books: "Books", audiobooks: "Audiobooks",
      addTitle: "Adding your things",
      addMovies: "Copy each movie into this folder, in its own folder named like \"The General (1926)\":",
      addShows: "Shows go here, one folder per show:",
      addAudio: "One folder per book, with its MP3 or M4B files inside:",
      addBooks: "Open Bookflix and use the Upload button (EPUB works best).",
      rescan: "I added files, check now", rescanning: "Checking…",
      rescanDone: "Done. New things show up in a minute or two.", rescanFail: "Couldn't check right now. Try again in a minute.",
      rescanHint: "videoteca also checks by itself every hour.",
      tvTitle: "On your TV and phone",
      tvText: "On your TV, install the Jellyfin app (Samsung, LG, Android TV, Fire TV, Apple TV) and, when it asks for a server, type:",
      phoneText: "On your phone, open these in the browser (same Wi-Fi as this computer):",
      lanHint: "This computer has to be on and awake for them to work.",
      bookmark: "Tip: bookmark this page. It's always at {url} on this computer."
    },
    es: {
      otherLang: "English", loading: "Cargando…",
      welcomeTitle: "Configuremos tu videoteca",
      welcomeLead: "Elegí un nombre y una contraseña. Los vas a usar para entrar a tus películas, tus libros y tus audiolibros, en esta computadora, en la tele y en el celular.",
      nameLabel: "Tu nombre", nameHint: "Letras, números y espacios. Por ejemplo: Mamá.",
      passLabel: "Contraseña", passHint: "Al menos 6 caracteres. Anotala en un lugar seguro.",
      show: "Mostrar", hide: "Ocultar", start: "Configurar",
      errName: "Escribí un nombre: letras, números y espacios, hasta 40.",
      errPass: "La contraseña necesita al menos 6 caracteres.",
      errAlready: "videoteca ya está configurada. Recargando…",
      errNetwork: "videoteca no responde. ¿Está abierto Docker Desktop?",
      progressTitle: "Configurando todo…",
      progressLead: "La primera vez tarda unos minutos. Podés dejar esta página abierta y hacer otra cosa.",
      step_wait: "Arrancando las apps", step_jellyfin: "Películas y series", step_books: "Libros (Bookflix)",
      step_audiobooks: "Audiolibros", step_finish: "Terminando",
      st_running: "trabajando…", st_done: "listo", st_failed: "no funcionó", st_pending: "",
      note_theme: "listo (sin el diseño de videoteca; tu biblioteca funciona igual)",
      failedTitle: "Algo no funcionó.", retry: "Probar de nuevo",
      hi: "Hola", homeLead: "Tu biblioteca está lista. Entrá a cada app con el nombre y la contraseña que elegiste.",
      movies: "Películas y series", books: "Libros", audiobooks: "Audiolibros",
      addTitle: "Cómo agregar tus cosas",
      addMovies: "Copiá cada película en esta carpeta, dentro de su propia carpeta con un nombre como \"The General (1926)\":",
      addShows: "Las series van acá, una carpeta por serie:",
      addAudio: "Una carpeta por libro, con sus archivos MP3 o M4B adentro:",
      addBooks: "Abrí Bookflix y usá el botón Upload (subir). Los EPUB funcionan mejor.",
      rescan: "Agregué archivos, revisar ahora", rescanning: "Revisando…",
      rescanDone: "Listo. Lo nuevo aparece en uno o dos minutos.", rescanFail: "No se pudo revisar ahora. Probá de nuevo en un minuto.",
      rescanHint: "videoteca también revisa sola cada una hora.",
      tvTitle: "En la tele y el celular",
      tvText: "En la tele, instalá la app Jellyfin (Samsung, LG, Android TV, Fire TV, Apple TV) y, cuando te pida un servidor, escribí:",
      phoneText: "En el celular, abrí estas direcciones en el navegador (con el mismo Wi-Fi que esta computadora):",
      lanHint: "Esta computadora tiene que estar prendida y despierta para que funcionen.",
      bookmark: "Consejo: guardá esta página en favoritos. Siempre está en {url} en esta computadora."
    }
  };

  var LANG_KEY = "videoteca-lang";
  var lang = "en";
  try { lang = localStorage.getItem(LANG_KEY) || ""; } catch (e) { lang = ""; }
  if (!T[lang]) lang = /^es\b/i.test(navigator.language || "") ? "es" : "en";

  var $ = function (id) { return document.getElementById(id); };
  var state = null, poll = null;

  function t(key) {
    if (T[lang] && Object.prototype.hasOwnProperty.call(T[lang], key)) return T[lang][key];
    return Object.prototype.hasOwnProperty.call(T.en, key) ? T.en[key] : key;
  }

  function applyLang() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-t]").forEach(function (el) { el.textContent = t(el.getAttribute("data-t")); });
    $("show").textContent = $("password").type === "password" ? t("show") : t("hide");
    var bm = document.querySelector('[data-t="bookmark"]');
    bm.textContent = t("bookmark").replace("{url}", location.origin);
    if (state) render(state);
  }

  function show(view) {
    ["loading", "v-welcome", "v-progress", "v-home"].forEach(function (id) { $(id).hidden = id !== view; });
  }

  function api(method, path, body) {
    var opts = { method: method, headers: {} };
    if (body) {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-Videoteca"] = "1";
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { j._status = r.status; return j; });
    });
  }

  // Windows paths show with backslashes, the way Explorer shows them.
  function folder(sub) {
    var root = (state && state.data_root) || "";
    if (/^[A-Za-z]:[\\/]/.test(root)) return root.replace(/\//g, "\\").replace(/\\$/, "") + "\\" + sub.replace(/\//g, "\\");
    return root.replace(/\/$/, "") + "/" + sub;
  }

  function render(st) {
    state = st;
    if (st.configured) {
      stopPoll();
      show("v-home");
      $("user").textContent = st.user || "";
      var host = location.hostname === "127.0.0.1" ? "127.0.0.1" : "localhost";
      $("a-jellyfin").href = "http://" + host + ":" + st.ports.jellyfin + "/";
      $("a-books").href = "http://" + host + ":" + st.ports.books + "/";
      $("a-audiobooks").href = "http://" + host + ":" + st.ports.audiobooks + "/audiobookshelf/";
      $("f-movies").textContent = folder("media/movies");
      $("f-shows").textContent = folder("media/series");
      $("f-audio").textContent = folder("media/books/audiobooks");
      if (st.lan_ip) {
        $("lan").hidden = false;
        $("u-tv").textContent = "http://" + st.lan_ip + ":" + st.ports.jellyfin;
        $("u-movies").textContent = "http://" + st.lan_ip + ":" + st.ports.jellyfin;
        $("u-books").textContent = "http://" + st.lan_ip + ":" + st.ports.books;
        $("u-audio").textContent = "http://" + st.lan_ip + ":" + st.ports.audiobooks + "/audiobookshelf/";
      }
      return;
    }
    if (st.running || (st.error && Object.keys(st.steps || {}).length)) {
      show("v-progress");
      var ol = $("steps");
      ol.textContent = "";
      (st.order || []).forEach(function (key) {
        var s = (st.steps || {})[key] || { status: "pending" };
        var li = document.createElement("li");
        li.className = "step " + s.status;
        var name = document.createElement("span");
        name.textContent = t("step_" + key);
        var status = document.createElement("span");
        status.className = "status";
        status.textContent = s.note ? t("note_" + s.note) : t("st_" + s.status);
        li.appendChild(name);
        li.appendChild(status);
        ol.appendChild(li);
      });
      $("run-error").hidden = !st.error || st.running;
      $("run-error-text").textContent = st.error || "";
      if (st.running) startPoll(); else stopPoll();
      return;
    }
    show("v-welcome");
    if (st.error) { $("form-error").textContent = st.error; $("form-error").hidden = false; }
  }

  function refresh() {
    return api("GET", "/api/state").then(render).catch(function () {
      show("v-welcome");
      $("form-error").textContent = t("errNetwork");
      $("form-error").hidden = false;
    });
  }
  function startPoll() { if (!poll) poll = setInterval(refresh, 2500); }
  function stopPoll() { if (poll) { clearInterval(poll); poll = null; } }

  $("lang").addEventListener("click", function () {
    lang = lang === "es" ? "en" : "es";
    try { localStorage.setItem(LANG_KEY, lang); } catch (e) { /* private mode */ }
    applyLang();
  });

  $("show").addEventListener("click", function () {
    var p = $("password");
    p.type = p.type === "password" ? "text" : "password";
    $("show").textContent = p.type === "password" ? t("show") : t("hide");
  });

  $("account").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var name = $("name").value.trim(), pass = $("password").value, err = $("form-error");
    err.hidden = true;
    if (!/^[\p{L}\p{N} .'_-]{1,40}$/u.test(name)) { err.textContent = t("errName"); err.hidden = false; $("name").focus(); return; }
    if (pass.length < 6) { err.textContent = t("errPass"); err.hidden = false; $("password").focus(); return; }
    var locale = lang === "es" && !/^es\b/i.test(navigator.language || "") ? "es" : (navigator.language || lang);
    if (lang === "en" && /^es\b/i.test(locale)) locale = "en-US";
    api("POST", "/api/setup", { name: name, password: pass, locale: locale }).then(function (r) {
      if (r._status === 202) { $("password").value = ""; refresh(); startPoll(); return; }
      if (r._status === 409) { err.textContent = t("errAlready"); err.hidden = false; setTimeout(refresh, 1500); return; }
      err.textContent = r.error === "password" ? t("errPass") : t("errName");
      err.hidden = false;
    }).catch(function () { err.textContent = t("errNetwork"); err.hidden = false; });
  });

  $("retry").addEventListener("click", function () { state.steps = {}; state.error = ""; show("v-welcome"); });

  $("rescan").addEventListener("click", function () {
    var b = $("rescan"), msg = $("rescan-msg");
    b.disabled = true; msg.textContent = t("rescanning");
    api("POST", "/api/rescan", {}).then(function (r) {
      msg.textContent = r.done && r.done.length ? t("rescanDone") : t("rescanFail");
    }).catch(function () { msg.textContent = t("rescanFail"); }).then(function () { b.disabled = false; });
  });

  applyLang();
  refresh();
})();
