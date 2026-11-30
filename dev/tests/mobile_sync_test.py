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
import functools
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import websockets

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "build" / "mobile"
APP = str(ROOT / "app")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
TOKEN = "test-token"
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


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------------- fake Google Drive

class FakeDrive:
    """Files by id → their path under DRIVE. Only what was created through the API is listed (drive.file)."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}  # id → {"path", "folder", "parent"}
        self.log: list[str] = []
        self.duplicates: list[str] = []
        self.lock = threading.Lock()

    def visible(self, item_id: str) -> dict | None:
        item = self.items.get(item_id)
        return item if item and item["path"].exists() else None


DRIVE_API = FakeDrive()


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".js": "text/javascript", ".wasm": "application/wasm",
                      ".webmanifest": "application/manifest+json"}

    def log_message(self, *args) -> None:
        pass

    def _json(self, data, status=200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _drive(self, method: str) -> bool:
        url = urllib.parse.urlsplit(self.path)
        if not url.path.startswith("/fake-drive/"):
            return False
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self._json({"error": "unauthorized"}, 401)
            return True
        path = url.path[len("/fake-drive"):]
        qs = dict(urllib.parse.parse_qsl(url.query))
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if method in ("POST", "PATCH") else b""
        d = DRIVE_API
        with d.lock:
            d.log.append(f"{method} {path}")
            if method == "GET" and path == "/drive/v3/files":
                q = qs.get("q", "")
                if "in parents" in q:
                    parent = q.split("'")[1]
                    files = [{"id": i, "name": it["path"].name} for i, it in d.items.items()
                             if it["parent"] == parent and d.visible(i)]
                else:
                    name = q.split("'")[1]
                    files = [{"id": i, "name": name} for i, it in d.items.items()
                             if it["folder"] and it["path"].name == name and d.visible(i)]
                return self._json({"files": files}) or True
            if method == "GET" and path.startswith("/drive/v3/files/"):
                item_id = path.rsplit("/", 1)[1]
                item = d.visible(item_id)
                if not item:
                    return self._json({"error": "not found"}, 404) or True
                if qs.get("alt") == "media":
                    data = item["path"].read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return True
                return self._json({"id": item_id, "trashed": False}) or True
            if method == "POST" and path == "/drive/v3/files":  # a folder
                meta = json.loads(body)
                p = DRIVE / meta["name"]
                if p.exists():
                    d.duplicates.append(meta["name"])
                p.mkdir(exist_ok=True)
                item_id = uuid.uuid4().hex
                d.items[item_id] = {"path": p, "folder": True, "parent": None}
                return self._json({"id": item_id}) or True
            if method == "POST" and path == "/upload/drive/v3/files":  # multipart: metadata + content
                boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
                parts = [p for p in body.split(b"--" + boundary) if p.strip() not in (b"", b"--")]
                meta = json.loads(parts[0].split(b"\r\n\r\n", 1)[1])
                content = parts[1].split(b"\r\n\r\n", 1)[1][:-2]  # minus the \r\n before the next boundary
                folder = d.items[meta["parents"][0]]["path"]
                p = folder / meta["name"]
                if p.exists():  # Google would make a second file of that name; the phone would see only its own
                    d.duplicates.append(meta["name"])
                p.write_bytes(content)
                item_id = uuid.uuid4().hex
                d.items[item_id] = {"path": p, "folder": False, "parent": meta["parents"][0]}
                return self._json({"id": item_id}) or True
            if method == "PATCH" and path.startswith("/upload/drive/v3/files/"):
                item = d.visible(path.rsplit("/", 1)[1])
                if not item:
                    return self._json({"error": "not found"}, 404) or True
                with open(item["path"], "wb") as f:  # in place, as Google Drive brings a new version down
                    f.write(body)
                return self._json({"id": path.rsplit("/", 1)[1]}) or True
        self._json({"error": f"not faked: {method} {path}"}, 400)
        return True

    def do_GET(self):
        if not self._drive("GET"):
            super().do_GET()

    def do_POST(self):
        self._drive("POST")

    def do_PATCH(self):
        self._drive("PATCH")


SITE_PORT = free_port()
server = http.server.ThreadingHTTPServer(("127.0.0.1", SITE_PORT), functools.partial(Handler, directory=str(SITE)))
threading.Thread(target=server.serve_forever, daemon=True).start()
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
        created = sorted(it["path"].name for it in DRIVE_API.items.values() if not it["folder"])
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
