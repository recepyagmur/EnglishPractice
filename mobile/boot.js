"use strict";

/* English Practice on a phone (mobile/README.md). Loaded before the app's scripts: the page is the computer's,
   and its /api/ requests are answered in the browser by the same Python routes (Pyodide, mobile/py/ep_mobile.py)
   on a database kept in this browser (IndexedDB). Nothing goes to a server. */

window.EP_MOBILE = true;

const Phone = (() => {
  const base = new URL(".", document.currentScript.src).href.replace(/mobile\/$/, "");
  const status = (text) => {
    const el = document.getElementById("phone-loading-text");
    if (el) el.textContent = text;
  };

  // "Hazırlanıyor" cover until Python is ready (the first time it also downloads the app, ~30 MB).
  document.addEventListener("DOMContentLoaded", () => {
    if (document.getElementById("phone-loading") || Phone.ready) return;
    const cover = document.createElement("div");
    cover.id = "phone-loading";
    cover.innerHTML = '<img src="logo.svg" alt=""><p id="phone-loading-text">Hazırlanıyor…</p>'
      + (window.EPAndroid ? "" : '<p class="muted small">İlk açılışta uygulama telefona iner (~30 MB, bir kez); sonra internetsiz çalışır.</p>');
    document.body.append(cover);
  });

  let pyodide = null;
  let saveTimer = null;

  /** The learner's data (/data) to IndexedDB: shortly after a change, and at once when the app is left. */
  const save = (now = false) => new Promise((resolve) => {
    clearTimeout(saveTimer);
    const run = () => pyodide.FS.syncfs(false, (err) => {
      if (err) console.warn("kaydedilemedi", err);
      resolve();
    });
    if (now) run();
    else saveTimer = setTimeout(run, 400);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden" && pyodide) save(true);
  });

  const started = (async () => {
    status("Python yükleniyor…");
    const { loadPyodide } = await import(`${base}pyodide/pyodide.mjs`);
    pyodide = await loadPyodide({ indexURL: `${base}pyodide/` });
    status("Bileşenler yükleniyor…");
    await pyodide.loadPackage(["fastapi", "pydantic"]);
    status("Dersler ve içerik yükleniyor…");
    const bundle = await (await fetch(`${base}app-bundle.zip`)).arrayBuffer();
    pyodide.unpackArchive(bundle, "zip", { extractDir: "/app" });
    status("Sözlük yükleniyor…");
    const dict = new Uint8Array(await (await fetch(`${base}data/dictionary.db`)).arrayBuffer());
    pyodide.FS.mkdirTree("/dict");
    pyodide.FS.writeFile("/dict/dictionary.db", dict);
    status("Verilerin açılıyor…");
    pyodide.FS.mkdirTree("/data");
    pyodide.FS.mount(pyodide.FS.filesystems.IDBFS, {}, "/data");
    await new Promise((resolve, reject) => pyodide.FS.syncfs(true, (err) => (err ? reject(err) : resolve())));
    let name = localStorage.getItem("ep.phoneName");
    if (!name) {
      name = `TELEFON-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;
      localStorage.setItem("ep.phoneName", name);
    }
    pyodide.runPython("import sys\nif '/app' not in sys.path: sys.path.insert(0, '/app')");
    const ep = pyodide.pyimport("ep_mobile");
    const info = ep.setup("/data", "/dict/dictionary.db", name).toJs({ dict_converter: Object.fromEntries });
    await save(true);
    console.info("English Practice (telefon) hazır", info);
    return ep;
  })();
  started.then(async () => {
    // Connected to Google Drive: the other device's latest work first (mobile/drive.js), at most ~20 s.
    if (typeof PhoneSync !== "undefined" && PhoneSync.connected()) {  // a top-level const: not on window
      status("Drive ile eşitleniyor…");
      await Promise.race([PhoneSync.onOpen().catch(() => {}), new Promise((r) => setTimeout(r, 20000))]);
    }
    Phone.ready = true;
    document.getElementById("phone-loading")?.remove();
  }, (err) => {
    console.error(err);
    status(`⚠️ Açılamadı: ${err.message || err}. ${window.EPAndroid ? "Uygulamayı kapatıp yeniden aç." : "İnternete bağlıyken sayfayı yenile."}`);
  });

  // The page's /api/ requests → Python. They wait until Python is ready.
  const networkFetch = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    const api = url.origin === location.origin && url.pathname.includes("/api/");
    if (!api) return networkFetch(input, init);
    const ep = await started;
    const path = url.pathname.slice(url.pathname.indexOf("/api/"));
    const method = (init.method || "GET").toUpperCase();
    const body = typeof init.body === "string" ? init.body : null;
    const [statusCode, text, type] = (await ep.handle(method, path + url.search, body)).toJs();
    if (method !== "GET" || /^\/api\/(lessons|reviews)/.test(path)) save();  // opening a lesson writes too
    if (method !== "GET" && statusCode < 400) window.dispatchEvent(new Event("ep-data-changed"));  // → drive.js
    return new Response(text, { status: statusCode, headers: { "Content-Type": type } });
  };

  // The site keeps itself on the phone with a service worker; the Android app has its files inside the APK.
  if ("serviceWorker" in navigator && !window.EPAndroid) {
    window.addEventListener("load", () => navigator.serviceWorker.register(`${base}sw.js`).catch(() => {}));
  }

  return { ready: false, started, save, base, get FS() { return pyodide.FS; }, get name() { return localStorage.getItem("ep.phoneName"); } };
})();
