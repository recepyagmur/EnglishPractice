"use strict";

/* The phone's data ↔ the computers', through the learner's Google Drive (mobile/README.md "Eşitleme").

   The phone has no Drive folder on its disk, and its Google permission (drive.file) covers only the files it
   created itself. So it makes its own folder (EnglishPractice-Sync) with the three sync files of the computers
   (app.db, sync.json, lock.json); a computer that sees that folder next to its own moves into it and only ever
   rewrites those files in place (backend/sync.py). Each round: download sync.json (and app.db when it holds a
   version the phone has not seen), run the computers' sync (mobile/py/ep_mobile.py sync_round) on that copy,
   upload what it changed. The page reloads when the data here was replaced. */

const PhoneSync = (() => {
  const FOLDER = "EnglishPractice-Sync";
  const FOLDER_TYPE = "application/vnd.google-apps.folder";
  const TYPES = { "app.db": "application/octet-stream", "sync.json": "application/json", "lock.json": "application/json" };
  const PUSH_DELAY = 8000;   // after a change: send it this soon (more changes within it go together)
  const CHECK_EVERY = 60000; // while the app is on screen: look for the computer's newer work
  // dev/tests/mobile_sync_test.py: a fake Drive on this computer instead of Google's.
  const test = window.EP_DRIVE_TEST || null;
  const API = test ? test.api : "https://www.googleapis.com";

  const keep = {
    get(key) {
      try { return JSON.parse(localStorage.getItem(`ep.drive.${key}`)); } catch { return null; }
    },
    set(key, value) {
      try { localStorage.setItem(`ep.drive.${key}`, JSON.stringify(value)); } catch { /* private mode */ }
    },
    del(key) {
      try { localStorage.removeItem(`ep.drive.${key}`); } catch { /* private mode */ }
    },
  };

  class NeedsSignIn extends Error {}

  const token = () => {
    const t = keep.get("token");
    return t && t.exp > Date.now() + 60000 ? t.value : null;
  };

  /* ------------------------------------------- the Android app: the phone's Google account (no browser) */

  const android = test ? null : window.EPAndroid || null;  // android/.../MainActivity.java
  let needsConsent = false;  // the Android app asked silently and Google wants the learner's OK first
  const replies = {};
  window.EPAndroidReply = (id, r) => {
    replies[id]?.(r);
    delete replies[id];
  };

  /** A token from the phone's Google account. Silent once the learner allowed the app (no tap needed when the
   *  app opens); `interactive`: Google's own consent screen when needed. Google does not say when it expires:
   *  taken as 50 minutes, and asked again silently when Drive refuses it. */
  function androidToken(interactive) {
    return new Promise((resolve, reject) => {
      const id = Math.random().toString(36).slice(2);
      replies[id] = (r) => {
        if (r.token) {
          needsConsent = false;
          keep.set("token", { value: r.token, exp: Date.now() + 50 * 60e3 });
          resolve(r.token);
        } else if (r.error === "needs_consent") {
          needsConsent = true;
          reject(new NeedsSignIn("Google izni gerekli: «Şimdi eşitle»ye dokun."));
        } else {
          reject(new Error(r.error === "cancelled" ? "Google izni verilmedi." : `Google: ${r.error}`));
        }
      };
      android.requestDriveToken(id, interactive);
    });
  }

  /** A valid token before a round: kept, or from the phone's Google account (silently, or with Google's consent
   *  screen after a tap: `interactive`). Tests: the fake Drive's token. */
  function ensureToken(interactive) {
    if (token()) return Promise.resolve();
    if (test) {
      keep.set("token", { value: test.token, exp: Date.now() + 3600e3 });
      return Promise.resolve();
    }
    if (android) return androidToken(interactive);
    return Promise.reject(new Error("Drive eşitlemesi yalnız Android uygulamasında."));
  }
  /** Can a round run without the learner (kept token, or the Android app can ask silently)? */
  const canSync = () => Boolean(token()) || (Boolean(android) && !needsConsent);

  /* ------------------------------------------------------------------------------ Drive's API */

  async function call(path, { method = "GET", body, headers = {}, raw = false } = {}, retried = false) {
    const t = token();
    if (!t) throw new NeedsSignIn("Google oturumu gerekli.");
    const r = await fetch(API + path, { method, body, headers: { Authorization: `Bearer ${t}`, ...headers } });
    if (r.status === 401) {
      keep.del("token");
      if (android && !retried) {  // expired: the phone's account gives a new one silently
        await androidToken(false);
        return call(path, { method, body, headers, raw }, true);
      }
      throw new NeedsSignIn("Google oturumunun süresi doldu.");
    }
    if (!r.ok) throw new Error(`Drive ${r.status}: ${(await r.text()).slice(0, 200)}`);
    return raw ? r : r.json();
  }
  const query = (q) => encodeURIComponent(q);

  /** This app's folder in the learner's Drive (found, or made the first time). */
  async function folderId() {
    const known = keep.get("folder");
    if (known) {
      try {
        const f = await call(`/drive/v3/files/${known}?fields=id,trashed`);
        if (!f.trashed) return known;
      } catch (e) {
        if (e instanceof NeedsSignIn) throw e;  // otherwise: gone, look for it by name
      }
    }
    const found = await call(`/drive/v3/files?spaces=drive&orderBy=createdTime&fields=files(id)&q=${query(
      `name = '${FOLDER}' and mimeType = '${FOLDER_TYPE}' and trashed = false`)}`);
    const id = found.files[0]?.id || (await call("/drive/v3/files?fields=id", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: FOLDER, mimeType: FOLDER_TYPE }),
    })).id;
    keep.set("folder", id);
    return id;
  }

  /** The sync files in the folder → their ids (the oldest of a name, should one ever be there twice). */
  async function listFiles(folder) {
    const r = await call(`/drive/v3/files?spaces=drive&orderBy=createdTime&pageSize=100&fields=files(id,name)&q=${
      query(`'${folder}' in parents and trashed = false`)}`);
    const out = {};
    for (const f of r.files) if (TYPES[f.name] && !out[f.name]) out[f.name] = f.id;
    return out;
  }

  const download = async (id) => new Uint8Array(await (await call(`/drive/v3/files/${id}?alt=media`, { raw: true })).arrayBuffer());

  /** A new version of a file (same file: the computers and Drive keep seeing it as this app's). */
  const update = (id, name, bytes) => call(`/upload/drive/v3/files/${id}?uploadType=media&fields=id`,
    { method: "PATCH", headers: { "Content-Type": TYPES[name] }, body: bytes });

  async function create(folder, name, bytes) {
    const b = `ep-${Math.random().toString(36).slice(2)}`;
    const body = new Blob([
      `--${b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n${JSON.stringify({ name, parents: [folder] })}`,
      `\r\n--${b}\r\nContent-Type: ${TYPES[name]}\r\n\r\n`, bytes, `\r\n--${b}--`]);
    return (await call("/upload/drive/v3/files?uploadType=multipart&fields=id",
      { method: "POST", headers: { "Content-Type": `multipart/related; boundary=${b}` }, body })).id;
  }

  /* ---------------------------------------------------------------------------- one round */

  const listeners = new Set();
  let running = null;
  let lastError = null;
  let pushTimer = null;

  const connected = () => Boolean(keep.get("connected"));
  const state = () => ({
    connected: connected(), signedIn: canSync(), running: Boolean(running), error: lastError,
    dirty: Boolean(keep.get("dirty")), last: keep.get("last"), phone: Phone.name,
  });
  const emit = () => listeners.forEach((f) => { try { f(state()); } catch (e) { console.error(e); } });

  function round() {
    if (running) return running;
    running = (async () => {
      await ensureToken(false);
      const ep = await Phone.started;
      const FS = Phone.FS;
      const folder = await folderId();
      const files = await listFiles(folder);
      ep.sync_begin();
      for (const name of ["sync.json", "lock.json"]) {
        if (files[name]) FS.writeFile(`/cloud/${name}`, await download(files[name]));
      }
      if (files["app.db"] && ep.sync_needs_db()) FS.writeFile("/cloud/app.db", await download(files["app.db"]));
      const r = ep.sync_round().toJs({ dict_converter: Object.fromEntries });
      for (const name of r.upload) {  // app.db before sync.json: sync.json says which app.db is complete
        const bytes = FS.readFile(`/cloud/${name}`);
        if (files[name]) await update(files[name], name, bytes);
        else files[name] = await create(folder, name, bytes);
      }
      if (!files["lock.json"]) {  // made by the phone, so that the computers' writes to it stay visible here
        await create(folder, "lock.json", new TextEncoder().encode(JSON.stringify(
          { machine: Phone.name, at: new Date().toISOString(), closed: true })));
      }
      await Phone.save(true);
      keep.set("connected", true);
      if (!r.error) keep.del("dirty");
      keep.set("last", { at: new Date().toISOString(), cloud: r.cloud, notice: r.notice, messages: r.messages });
      lastError = r.error;
      if (r.messages.length) window.dispatchEvent(new CustomEvent("ep-sync-message", { detail: r.messages.join(" · ") }));
      if (r.replaced) setTimeout(() => location.reload(), 1500);  // the other device's work: show it
      return r;
    })();
    running.then(() => {}, (e) => { lastError = e.message || String(e); }).finally(() => {
      running = null;
      emit();
    });
    emit();
    return running;
  }

  /** From a tap: sign in when needed (a popup), then a round. */
  function connect() {
    return ensureToken(true).then(round, (e) => {
      lastError = e.message;
      emit();
      throw e;
    });
  }

  /** When the app opens: the latest from the computer, when the Google session is still valid. */
  const onOpen = () => (connected() && canSync() ? round() : Promise.resolve(emit()));

  async function disconnect() {
    for (const key of ["token", "connected", "folder", "last", "dirty"]) keep.del(key);
    lastError = null;
    (await Phone.started).sync_forget();
    await Phone.save(true);
    emit();
  }

  async function dismiss() {
    (await Phone.started).sync_dismiss();
    const last = keep.get("last");
    if (last) keep.set("last", { ...last, notice: null });
    emit();
  }

  // A change here: send it shortly (needs a valid Google session; otherwise the banner asks for a tap).
  window.addEventListener("ep-data-changed", () => {
    if (!connected()) return;
    keep.set("dirty", true);
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => (canSync() ? round().catch(() => {}) : emit()), PUSH_DELAY);
    emit();
  });
  // Back on screen: the computer may have new work. Leaving with unsent changes: send them now.
  document.addEventListener("visibilitychange", () => {
    if (!connected() || !canSync() || !Phone.ready) return;
    if (document.visibilityState === "visible" || keep.get("dirty")) round().catch(() => {});
  });
  setInterval(() => {
    if (connected() && canSync() && Phone.ready && document.visibilityState === "visible") round().catch(() => {});
  }, CHECK_EVERY);

  return {
    connected, state, connect, round, onOpen, disconnect, dismiss,
    subscribe(f) { listeners.add(f); f(state()); },
  };
})();
