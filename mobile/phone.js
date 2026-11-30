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
for (const selector of [".models-section", "#update-section", ".sync-section"]) {
  document.querySelector(selector)?.classList.add("phone-hide");
}
window.loadModelsSection = async () => {};
window.loadUpdateSection = async () => {};
window.loadSyncSection = async () => {};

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
