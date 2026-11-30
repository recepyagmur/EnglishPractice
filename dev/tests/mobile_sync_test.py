"""The phone app's sync with the computers (mobile/drive.js, mobile/py/ep_mobile.py, backend/sync.py), offline:
the phone in headless Edge (Chrome DevTools Protocol) talks to a fake Google Drive on this computer, whose files sit
in a temporary folder standing for "Google Drive on the computer". The computers (MASAUSTU, LAPTOP) run the real
sync.py on that folder in their own data folders. Like Google's drive.file permission, the fake Drive shows the
phone only the files the phone created: if a computer ever made a new file instead of rewriting one in place, the
phone would not see it (checked). Never touches the real data.

    runtime\\python\\python.exe dev\\tools\\build_mobile.py
    runtime\\python\\python.exe dev\\tests\\mobile_sync_test.py
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "build" / "mobile"
APP = str(ROOT / "app")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
TMP = Path(tempfile.mkdtemp())
DRIVE = TMP / "My Drive"
DRIVE.mkdir()
PCS = {"MASAUSTU": TMP / "desk", "LAPTOP": TMP / "lap"}
PRE = (f"import sys, json; sys.path.insert(0, {APP!r}); sys.stdout.reconfigure(encoding='utf-8')\n"
       "from backend import db, sync, vocab\nfrom backend.db import get_conn\ndb.init_db()\n"
       "def words():\n    with get_conn() as c: return sorted(r[0] for r in c.execute('SELECT word FROM vocab'))\n")
problems = []


def check(ok, what):
    print(("✓ " if ok else "✗ ") + what)
    if not ok:
        problems.append(what)


def run(pc: str, code: str) -> str:
    env = {**os.environ, "EP_DATA_DIR": str(PCS[pc]), "COMPUTERNAME": pc}
    out = subprocess.run([sys.executable, "-c", PRE + code], env=env, capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise RuntimeError(f"{pc}: {out.stderr[-1500:]}")
    return out.stdout.strip()


def pc_words(pc: str) -> list:
    return json.loads(run(pc, "print(json.dumps(words()))"))


sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_drive import TOKEN, free_port, start  # noqa: E402

server, SITE_PORT, DRIVE_API = start(SITE, DRIVE)
URL = f"http://127.0.0.1:{SITE_PORT}/index.html"

CDP_PORT = free_port()
edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={CDP_PORT}",
                         f"--user-data-dir={TMP / 'edge'}", "--no-first-run", "--window-size=412,900", "about:blank"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def targets():
    for _ in range(100):
        try:
            return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json", timeout=2).read())
        except OSError:
            time.sleep(0.2)
    raise SystemExit("Edge açılmadı")


SYNC_DIR = DRIVE / "EnglishPractice-Sync"


def cloud_meta() -> dict:
    return json.loads((SYNC_DIR / "sync.json").read_text(encoding="utf-8"))


async def main():
    page = next(t for t in targets() if t["type"] == "page")
    async with websockets.connect(page["webSocketDebuggerUrl"], max_size=50_000_000) as ws:
        n = 0

        async def cmd(method, **params):
            nonlocal n
            n += 1
            my = n
            await ws.send(json.dumps({"id": my, "method": method, "params": params}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == my:
                    if "error" in msg:
                        raise RuntimeError(f"{method}: {msg['error']}")
                    return msg.get("result", {})

        async def js(expr, timeout=120):
            r = await cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True,
                          timeout=timeout * 1000)
            if "exceptionDetails" in r:
                raise RuntimeError(json.dumps(r["exceptionDetails"])[:600])
            return r["result"].get("value")

        async def ready():
            await asyncio.sleep(0.5)
            for _ in range(300):
                try:
                    if await js("typeof Phone !== 'undefined' && Phone.ready === true && !document.getElementById('phone-loading')"):
                        return
                except RuntimeError:
                    pass  # the page is (re)loading
                await asyncio.sleep(0.3)
            raise RuntimeError("telefon uygulaması açılmadı")

        async def phone_words():
            return sorted(await js("fetch('/api/vocab').then(r => r.json()).then(d => d.map(w => w.word))"))

        async def phone_add(word):
            await js(f"fetch('/api/vocab', {{method: 'POST', body: JSON.stringify({{word: {json.dumps(word)}}})}}).then(r => r.status)")

        async def phone_round(how="round"):
            r = await js(f"PhoneSync.{how}().then(r => JSON.stringify(r))")
            r = json.loads(r)
            if r.get("replaced"):
                await asyncio.sleep(2.5)  # the page reloads with the other device's data
                await ready()
            return r

        await cmd("Page.enable")
        await cmd("Page.addScriptToEvaluateOnNewDocument", source=(
            f"window.EP_DRIVE_TEST = {{api: location.origin + '/fake-drive', token: {TOKEN!r}}};"))

        # 1. Two computers in sync through the old folder (EnglishPractice); the desktop has worked more.
        old = DRIVE / "EnglishPractice"
        run("MASAUSTU", "vocab.add('desk1'); vocab.add('desk2')")
        run("MASAUSTU", f"print(sync.setup({str(old)!r}))")
        run("LAPTOP", f"r = sync.setup({str(old)!r}); sync.choose('pull')")
        check(pc_words("LAPTOP") == ["desk1", "desk2"], "laptop eski klasörden masaüstünün verisini aldı")

        # 2. The phone: some work before connecting (newer than the desktop's), then "Google Drive'a bağlan".
        await cmd("Page.navigate", url=URL)
        await ready()
        await phone_add("phone0")
        r = await phone_round("connect")
        check(not r.get("error"), f"telefon bağlandı ({r.get('error')})")
        check(sorted(p.name for p in SYNC_DIR.iterdir()) == ["app.db", "lock.json", "sync.json"],
              "telefon Drive'da kendi klasörünü ve üç dosyayı açtı")
        meta = cloud_meta()
        check(meta["machine"].startswith("TELEFON-") and meta.get("phone_only"), "buluttaki veri telefonun (phone_only)")

        # 3. The desktop sees the phone's folder: moves into it and keeps its own (more) work.
        out = run("MASAUSTU", "print(sync.sync_on_open())")
        check("telefon bağlandı" in out, f"masaüstü telefonun klasörüne geçti: {out[:160]}")
        check(run("MASAUSTU", "print(sync.folder().name)") == "EnglishPractice-Sync", "masaüstünün klasörü artık telefonunki")
        check(pc_words("MASAUSTU") == ["desk1", "desk2"], "masaüstü kendi verisini korudu (ilk buluşma)")
        check(any(p.name.startswith("cakisma-TELEFON") for p in (PCS["MASAUSTU"] / "backups").iterdir()),
              "telefonun bağlanmadan önceki verisi masaüstünde yedekte")
        meta = cloud_meta()
        check(meta["machine"] == "MASAUSTU" and not meta.get("phone_only"), "buluttaki veri artık masaüstünün")

        # 4. The phone takes the desktop's data (first meeting with a computer), the page reloads.
        r = await phone_round()
        check(r.get("replaced") and any("ilerlemen alındı" in m for m in r["messages"]),
              f"telefon masaüstünün verisini aldı: {r.get('messages')}")
        check(await phone_words() == ["desk1", "desk2"], "telefonda masaüstünün kelimeleri")

        # 5. The laptop (still on the old folder) opens: moves too, nothing lost.
        out = run("LAPTOP", "print(sync.sync_on_open())")
        check(run("LAPTOP", "print(sync.folder().name)") == "EnglishPractice-Sync", f"laptop da geçti: {out[:120]}")
        check(pc_words("LAPTOP") == ["desk1", "desk2"], "laptopta aynı veri")

        # 6. Work on the phone goes up by itself shortly after (no button).
        await phone_add("phone1")
        for _ in range(40):
            await asyncio.sleep(0.5)
            if cloud_meta()["machine"].startswith("TELEFON-"):
                break
        check(cloud_meta()["machine"].startswith("TELEFON-"), "telefondaki değişiklik kendiliğinden Drive'a gitti")
        await asyncio.sleep(1)
        run("MASAUSTU", "print(sync.sync_now())")
        check(pc_words("MASAUSTU") == ["desk1", "desk2", "phone1"], "masaüstü telefondaki çalışmayı aldı")

        # 7. Work on the desktop reaches the phone.
        run("MASAUSTU", "vocab.add('desk3'); sync.push()")
        r = await phone_round()
        check(r.get("replaced") and await phone_words() == ["desk1", "desk2", "desk3", "phone1"],
              "telefon masaüstündeki yeni çalışmayı aldı")

        # 8. Both changed (no sync in between): the newer work wins everywhere, the other is kept as a backup.
        run("MASAUSTU", "vocab.add('desk4'); sync.push()")
        await asyncio.sleep(1.1)
        await phone_add("phone2")
        r = await phone_round()
        final = await phone_words()
        check("phone2" in final and "desk4" not in final, "çakışmada telefondaki daha yeni çalışma kaldı")
        check(bool(await js("Phone.FS.readdir('/data/backups').some(n => n.startsWith('cakisma-MASAUSTU'))")),
              "masaüstündeki öbür hali telefonda yedekte")
        run("MASAUSTU", "print(sync.sync_now())")
        check(pc_words("MASAUSTU") == final, "masaüstü de aynı veriye geldi")

        # 9. Restart of the phone app: connected, opens with the latest data.
        run("MASAUSTU", "vocab.add('desk5'); sync.push()")
        await cmd("Page.reload")
        await ready()
        await asyncio.sleep(3)  # the round on opening may reload the page once more
        await ready()
        check("desk5" in await phone_words(), "telefon açılırken bilgisayardaki son çalışmayı aldı")

        # 10. Only the phone's own three files, never created twice.
        names = sorted(p.name for p in SYNC_DIR.iterdir())
        created = DRIVE_API.created_files()
        check(names == created == ["app.db", "lock.json", "sync.json"], f"Drive klasöründe yalnız telefonun dosyaları ({names})")
        check(not DRIVE_API.duplicates, f"hiçbir dosya iki kez oluşturulmadı ({DRIVE_API.duplicates})")
        errors = await js("JSON.stringify(PhoneSync.state().error ?? null)")
        check(errors == "null", f"telefonda eşitleme hatası yok ({errors})")


try:
    asyncio.run(main())
finally:
    edge.terminate()
    server.shutdown()

print("\n" + ("HEPSİ GEÇTİ ✓" if not problems else f"{len(problems)} SORUN: {problems}"))
sys.exit(1 if problems else 0)
