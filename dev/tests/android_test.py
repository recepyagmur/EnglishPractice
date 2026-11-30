"""The Android app (android/, dev/tools/build_android.py) on an emulator or a phone with USB debugging, through the
WebView's DevTools (adb; the debug APK allows it): it opens from the APK's own files in airplane mode, keeps the
learner's data after being closed, Android's voice and the Google permission bridge answer, and it syncs with a
computer against the fake Drive (dev/tests/fake_drive.py; the debug APK's test hook). Never touches the real data.

    runtime\\python\\python.exe dev\\tools\\build_android.py
    (start an emulator, e.g. emulator -avd EP_Test -no-window)
    runtime\\python\\python.exe dev\\tests\\android_test.py
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_drive import free_port, start  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SDK = Path(os.environ.get("ANDROID_SDK_ROOT") or Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk")
ADB = str(SDK / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb"))
PKG = "io.github.recepyagmur.englishpractice"
APK = ROOT / "build" / "EnglishPractice-debug.apk"
APP = str(ROOT / "app")
TMP = Path(tempfile.mkdtemp())
DRIVE = TMP / "My Drive"
DRIVE.mkdir()
SYNC_DIR = DRIVE / "EnglishPractice-Sync"
PC = TMP / "desk"
PRE = (f"import sys, json; sys.path.insert(0, {APP!r}); sys.stdout.reconfigure(encoding='utf-8')\n"
       "from backend import db, sync, vocab\nfrom backend.db import get_conn\ndb.init_db()\n"
       "def words():\n    with get_conn() as c: return sorted(r[0] for r in c.execute('SELECT word FROM vocab'))\n")
problems = []


def check(ok, what):
    print(("✓ " if ok else "✗ ") + what, flush=True)
    if not ok:
        problems.append(what)


def adb(*args: str, check_ok: bool = True) -> str:
    out = subprocess.run([ADB, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check_ok and out.returncode:
        raise RuntimeError(f"adb {' '.join(args)}: {out.stderr or out.stdout}")
    return out.stdout.strip()


def desktop(code: str) -> str:
    env = {**os.environ, "EP_DATA_DIR": str(PC), "COMPUTERNAME": "MASAUSTU"}
    out = subprocess.run([sys.executable, "-c", PRE + code], env=env, capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise RuntimeError(out.stderr[-1500:])
    return out.stdout.strip()


def launch(drive_test: str | None = None) -> None:
    adb("shell", "am", "force-stop", PKG)
    extra = ["--es", "driveTest", drive_test] if drive_test else []
    adb("shell", "am", "start", "-W", "-n", f"{PKG}/.MainActivity", *extra)


def devtools_ws() -> str:
    """The app's WebView DevTools, forwarded to this computer: its page's websocket address."""
    for _ in range(120):
        pid = adb("shell", "pidof", PKG, check_ok=False)
        sockets = adb("shell", "cat", "/proc/net/unix", check_ok=False)
        name = f"webview_devtools_remote_{pid}" if pid else None
        if name and f"@{name}" in sockets:
            port = free_port()
            adb("forward", f"tcp:{port}", f"localabstract:{name}")
            for _ in range(60):
                try:
                    pages = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3).read())
                    page = next((p for p in pages if p.get("type") == "page"), None)
                    if page:
                        return page["webSocketDebuggerUrl"]
                except OSError:
                    pass
                time.sleep(0.5)
        time.sleep(0.5)
    raise RuntimeError("uygulamanın WebView'ine bağlanılamadı")


class Page:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def cmd(self, method, **params):
        self.n += 1
        my = self.n
        await self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == my:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr, timeout=120):
        r = await self.cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True,
                           timeout=timeout * 1000)
        if "exceptionDetails" in r:
            raise RuntimeError(json.dumps(r["exceptionDetails"])[:600])
        return r["result"].get("value")

    async def ready(self, limit=240):
        """The app is open (Python ready, the loading cover gone)."""
        end = time.monotonic() + limit
        await asyncio.sleep(0.5)
        while time.monotonic() < end:
            try:
                if await self.js("typeof Phone !== 'undefined' && Phone.ready === true && !document.getElementById('phone-loading')"):
                    return
                text = await self.js("document.getElementById('phone-loading-text')?.textContent || ''")
                if "Açılamadı" in (text or ""):
                    raise RuntimeError(text)
            except RuntimeError as e:
                if "Açılamadı" in str(e):
                    raise
            await asyncio.sleep(1)
        raise RuntimeError("uygulama açılmadı")

    async def words(self):
        return sorted(await self.js("fetch('/api/vocab').then(r => r.json()).then(d => d.map(w => w.word))"))

    async def add(self, word):
        await self.js(f"fetch('/api/vocab', {{method: 'POST', body: JSON.stringify({{word: {json.dumps(word)}}})}}).then(r => r.status)")
        await asyncio.sleep(1)  # the save to IndexedDB (boot.js, 0.4 s)


async def opened(drive_test=None) -> Page:
    launch(drive_test)
    ws = await websockets.connect(devtools_ws(), max_size=50_000_000)
    page = Page(ws)
    await page.ready()
    return page


async def main():
    print("cihaz:", adb("shell", "getprop", "ro.product.model"), "· Android", adb("shell", "getprop", "ro.build.version.release"))
    adb("install", "-r", str(APK))
    adb("shell", "pm", "clear", PKG)

    # 1. Airplane mode: the app opens from the APK alone.
    adb("shell", "cmd", "connectivity", "airplane-mode", "enable")
    try:
        t = time.monotonic()
        page = await opened()
        check(True, f"uçak modunda açıldı ({time.monotonic() - t:.0f} sn)")
        info = json.loads(await page.js("""(async () => JSON.stringify({
            cards: document.querySelectorAll('.lesson-card').length,
            version: EPAndroid.version(),
            top: (await (await fetch('/api/words/level/TOP3000')).json()).words.length,
            dict: (await (await fetch('/api/dictionary/lookup?word=apples')).json()).lemma,
            sw: navigator.serviceWorker ? (await navigator.serviceWorker.getRegistrations()).length : 0}))()"""))
        check(info["cards"] > 0, f"dersler görünüyor ({info['cards']} kart)")
        check(info["top"] == 3000 and info["dict"] == "apple", f"Python, kelime listesi ve sözlük çalışıyor ({info})")
        check(info["sw"] == 0, "servis çalışanı yok (dosyalar APK'da)")
        await page.add("offline1")
    finally:
        adb("shell", "cmd", "connectivity", "airplane-mode", "disable")
    await page.ws.close()

    # 2. Closed and opened again: the data is still there.
    page = await opened()
    check(await page.words() == ["offline1"], "kapatıp açınca veri duruyor")
    # The new-version bar at opening (the debug APK is 1.0.0; GitHub has newer releases). Needs the internet.
    bar = await page.js("""(async () => { for (let i = 0; i < 40; i++) {
        const b = document.querySelector('.phone-sync-bar');
        if (b && !b.hidden && /Yeni sürüm/.test(b.textContent)) return b.textContent;
        await new Promise(r => setTimeout(r, 500)); } return null; })()""", timeout=40)
    check(bool(bar), f"açılışta yeni sürüm çubuğu çıkıyor ({bar})")

    # 2b. Scrolling with a finger: every tab and a lesson fit the screen (nothing spills above it) and a swipe moves
    #     a long page down. (The page once grew to its full length above the screen and could not scroll.)
    await page.js("document.querySelector('.level-overlay')?.remove(); true")
    measure = """JSON.stringify((() => { const p = document.querySelector('.page.active'), m = document.querySelector('.main');
        return {top: Math.round(m.getBoundingClientRect().top), h: p.clientHeight, sh: p.scrollHeight,
                st: Math.round(p.scrollTop), vh: innerHeight}; })())"""
    w, h = (int(x) for x in re.findall(r"\d+", adb("shell", "wm", "size"))[-2:])
    for route in ("#/lessons", "#/words", "#/patterns", "#/vocab", "#/selftest", "#/settings", "lesson"):
        if route == "lesson":
            await page.js("location.hash = '#/lessons'; true")
            await asyncio.sleep(1.5)
            await page.js("document.querySelector('.lesson-card')?.click(); true")
        else:
            await page.js(f"location.hash = '{route}'; true")
        await asyncio.sleep(2)
        await page.js("document.querySelector('.page.active').scrollTop = 0; true")
        before = json.loads(await page.js(measure))
        adb("shell", "input", "swipe", str(w // 2), str(h * 7 // 10), str(w // 2), str(h * 3 // 10), "400")
        await asyncio.sleep(1.5)
        after = json.loads(await page.js(measure))
        fits = before["top"] >= 0 and before["h"] <= before["vh"]
        long = before["sh"] > before["h"] + 40
        check(fits and (after["st"] > 0 if long else True),
              f"kaydırma {route}: ekrana sığıyor, {'parmakla aşağı kayıyor' if long else 'kısa sayfa'} ({before} → {after['st']})")

    # 3. Android's voice and the Google permission bridge answer.
    spoke = await page.js("EPAndroid.speak('Hello, this is a test.', 1.0)")
    check(spoke is True, "Android'in İngilizce sesi okuyor")
    reply = await page.js("""new Promise((resolve) => {
        const old = window.EPAndroidReply;
        window.EPAndroidReply = (id, r) => { window.EPAndroidReply = old; resolve(JSON.stringify(r)); };
        EPAndroid.requestDriveToken('t1', false);
        setTimeout(() => resolve('cevap yok'), 30000);
    })""", timeout=40)
    check(reply != "cevap yok", f"Google izin köprüsü cevap veriyor (hesapsız öykünücüde: {reply})")
    await page.ws.close()

    # 4. Sync with a computer through the fake Drive (the computer on this machine is 10.0.2.2 for the emulator).
    server, port, drive = start(ROOT / "build" / "mobile", DRIVE)
    try:
        desktop("vocab.add('desk1'); vocab.add('desk2')")
        desktop(f"print(sync.setup({str(DRIVE / 'EnglishPractice')!r}))")
        adb("shell", "pm", "clear", PKG)
        page = await opened(f"http://10.0.2.2:{port}/fake-drive")
        await page.add("phone0")
        r = json.loads(await page.js("PhoneSync.connect().then(r => JSON.stringify(r))"))
        check(not r.get("error") and sorted(p.name for p in SYNC_DIR.iterdir()) == ["app.db", "lock.json", "sync.json"],
              f"uygulama Drive'da kendi klasörünü ve dosyalarını açtı ({r.get('error')})")
        out = desktop("print(sync.sync_on_open())")
        check("telefon bağlandı" in out and desktop("print(words())") == "['desk1', 'desk2']",
              "bilgisayar telefonun klasörüne geçti, kendi verisini korudu")
        r = json.loads(await page.js("PhoneSync.round().then(r => JSON.stringify(r))"))
        if r.get("replaced"):
            await asyncio.sleep(3)
            await page.ready()
        check(await page.words() == ["desk1", "desk2"], "uygulama bilgisayardaki ilerlemeyi aldı")
        await page.add("phone1")
        for _ in range(40):
            await asyncio.sleep(0.5)
            if json.loads((SYNC_DIR / "sync.json").read_text(encoding="utf-8"))["machine"].startswith("TELEFON-"):
                break
        await asyncio.sleep(1)
        desktop("print(sync.sync_now())")
        check(desktop("print(words())") == "['desk1', 'desk2', 'phone1']", "uygulamadaki çalışma kendiliğinden bilgisayara gitti")
        check(drive.created_files() == ["app.db", "lock.json", "sync.json"] and not drive.duplicates,
              "Drive'da yalnız uygulamanın üç dosyası")
        await page.ws.close()
    finally:
        server.shutdown()
        adb("shell", "pm", "clear", PKG)


if __name__ == "__main__":
    asyncio.run(main())
    print("\n" + ("HEPSİ GEÇTİ ✓" if not problems else f"{len(problems)} SORUN: {problems}"))
    sys.exit(1 if problems else 0)
