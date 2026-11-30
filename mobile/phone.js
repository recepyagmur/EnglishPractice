"use strict";

/* Loaded after the app's scripts (before the page starts): the parts of the computer's page that need the AI
   models or the server's voices are left out or replaced on the phone (mobile/README.md). */

// The pages the phone has (no AI needed); the menu shows only these.
const PHONE_PAGES = ["lessons", "words", "patterns", "vocab", "selftest", "settings"];
const PHONE_LABELS = { words: "Kelimeler", vocab: "Defter", selftest: "Testler" };  // short: a tab bar
for (let i = NAV.length - 1; i >= 0; i--) {
  if (!PHONE_PAGES.includes(NAV[i].page)) NAV.splice(i, 1);
  else NAV[i].label = PHONE_LABELS[NAV[i].page] || NAV[i].label;
}
if (!PHONE_PAGES.includes((location.hash.split("/")[1] || "").trim())) location.replace("#/lessons");
document.documentElement.classList.add("phone");

// Settings: only the level. The other fields are the computer's (AI models, its voices): hidden AND disabled,
// so saving on the phone never sends them (an empty voice would overwrite the computer's choice after a sync).
for (const name of ["correction_mode", "explanation_language", "whisper_model", "tts_accent", "tts_voice",
  "tts_speed", "reply_length", "talk_button_mode", "interests"]) {
  const field = settingsForm.elements[name];
  if (field) {
    field.disabled = true;
    field.closest("label")?.classList.add("phone-hide");
  }
}
// Reset: on the computer (it pauses the AI's correction worker, and the sync would send the emptied data on).
for (const selector of [".models-section", "#update-section", ".sync-section", ".reset-section"]) {
  document.querySelector(selector)?.classList.add("phone-hide");
}
window.loadModelsSection = async () => {};
window.loadUpdateSection = async () => {};
window.loadResetSection = async () => {};

// No conversation socket, chat history, AI models or server voices on the phone.
socket.connect = () => {};
window.refreshModels = async () => {};
window.restoreChat = async () => {};
window.updateCorrectionsNote = () => {};

/** Read English aloud with the phone's own English voice (Android: Google's speech; works offline once the
 *  English voice data is on the phone). */
window.speakText = (text) => {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const say = new SpeechSynthesisUtterance(text);
  say.lang = "en-US";
  const voice = speechSynthesis.getVoices().find((v) => v.lang?.startsWith("en-US"))
    || speechSynthesis.getVoices().find((v) => v.lang?.startsWith("en"));
  if (voice) say.voice = voice;
  say.rate = Number(store.get("phoneSpeechRate")) || 0.95;
  speechSynthesis.speak(say);
};
window.stopSpeaking = () => {
  if ("speechSynthesis" in window) speechSynthesis.cancel();
};

/* ------------------------------------------- sync with the computers through Google Drive (drive.js) */

const syncWhen = (iso) => (iso ? new Date(iso).toLocaleString("tr-TR", { dateStyle: "medium", timeStyle: "short" }) : "—");

// Settings: the phone's own sync section (the computer's, with its folder path, is hidden above).
const phoneSyncSection = lnode("section", "sync-section phone-sync-section",
  Text.create("h3", "☁️ Bilgisayarla eşitleme (Google Drive)"),
  Text.create("p", "Dersler, kelimeler, kalıplar ve testlerdeki ilerlemen telefonda ve bilgisayarda aynı olur. Telefon, "
    + "Google Drive'ında «EnglishPractice-Sync» klasörünü açar ve yalnız bu klasördeki kendi dosyalarına erişir (Drive'ındaki "
    + "başka hiçbir şeyi göremez). Bilgisayardaki uygulama bu klasörü görünce kendiliğinden ona geçer: bilgisayarda Google Drive "
    + "açık olmalı ve uygulamada eşitleme açık olmalı. İlk bağlantıda bilgisayardaki ilerlemen esas alınır; telefonda daha önce "
    + "yaptıkların yedekte kalır.", "muted small"));
const privacyLink = Text.create("a", "Gizlilik: neye erişilir, neye erişilmez", "small");
privacyLink.href = "privacy.html";
const phoneSyncBody = document.createElement("div");
phoneSyncBody.id = "phone-sync-body";
phoneSyncSection.append(lnode("p", "", privacyLink), phoneSyncBody);
document.querySelector(".sync-section")?.after(phoneSyncSection);
// Opening Settings: Google's sign-in script is loaded then (not on every start), ready for the tap.
window.loadSyncSection = async () => {
  PhoneSync.prepare().catch(() => {});
  renderSync(PhoneSync.state());
};

// A bar under the top of the page: "tap to sync" when the Google session ran out, and sync messages.
const syncBar = Text.create("button", "", "phone-sync-bar");
syncBar.type = "button";
syncBar.hidden = true;
document.querySelector(".topbar")?.after(syncBar);
let syncBarMessage = null;
let syncBarTimer = null;
syncBar.addEventListener("click", () => {
  if (syncBarMessage) {
    syncBarMessage = null;
    renderSync(PhoneSync.state());
    return;
  }
  PhoneSync.connect().catch(() => {});
});
window.addEventListener("ep-sync-message", (e) => {
  syncBarMessage = e.detail;
  clearTimeout(syncBarTimer);
  syncBarTimer = setTimeout(() => {
    syncBarMessage = null;
    renderSync(PhoneSync.state());
  }, 8000);
  renderSync(PhoneSync.state());
});

function renderSync(s) {
  // The bar.
  let bar = syncBarMessage;
  if (!bar && s.connected && s.running) bar = "☁️ Eşitleniyor…";
  else if (!bar && s.connected && !s.signedIn) bar = s.dirty ? "☁️ Yaptıkların bilgisayara gönderilmedi — eşitlemek için dokun"
    : "☁️ Drive ile eşitlemek için dokun";
  else if (!bar && s.connected && s.error) bar = `⚠️ Eşitlenemedi: ${s.error} — yeniden denemek için dokun`;
  Text.render(syncBar, bar || "");
  syncBar.hidden = !bar;

  // The settings section.
  const box = document.getElementById("phone-sync-body");
  if (!box) return;
  const msg = Text.create("span", s.error ? `⚠️ ${s.error}` : "", "muted small");
  const act = (label, cls, run) => {
    const b = Text.create("button", label, cls);
    b.type = "button";
    b.disabled = s.running;
    b.addEventListener("click", () => {
      b.disabled = true;
      Promise.resolve().then(run).catch((err) => Text.render(msg, `⚠️ ${err.message}`)).finally(() => { b.disabled = false; });
    });
    return b;
  };
  if (!s.connected) {
    box.replaceChildren(lnode("div", "sync-row",
      act(s.running ? "Bağlanıyor…" : "☁️ Google Drive'a bağlan", "primary small", () => PhoneSync.connect())), msg);
    return;
  }
  const last = s.last || {};
  box.replaceChildren(
    lnode("div", "sync-status",
      Text.create("span", `Bu telefon: ${s.phone} · son eşitleme: ${syncWhen(last.at)}`, "muted small"),
      last.cloud?.machine && Text.create("span", `Drive'daki son kayıt: ${last.cloud.machine} · ${syncWhen(last.cloud.saved_at)}`
        + (last.cloud.activity ? ` · son çalışma: ${syncWhen(last.cloud.activity)}` : ""), "muted small"),
      !s.signedIn && Text.create("span", "Google oturumu bir saatte biter; eşitlemek için «Şimdi eşitle»ye dokun.", "muted small")),
    last.notice && lnode("div", "sync-notice", Text.create("span", last.notice),
      act("Tamam", "ghost small", () => PhoneSync.dismiss())),
    lnode("div", "sync-row",
      act(s.running ? "Eşitleniyor…" : "🔄 Şimdi eşitle", "primary small", () => PhoneSync.connect()),
      act("Bağlantıyı kes", "ghost small", () => {
        if (confirm("Bu telefonun Drive bağlantısı kesilsin mi? Telefondaki ve Drive'daki veriler silinmez.")) return PhoneSync.disconnect();
      })),
    msg);
}
PhoneSync.subscribe(renderSync);
