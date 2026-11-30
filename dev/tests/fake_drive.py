"""A fake Google Drive (the part of its API mobile/drive.js uses) for the phone tests, plus the phone app's files.

Its files sit in a real folder standing for "Google Drive on the computer" (the computers run the real sync.py on
it). Like Google's drive.file permission, the phone only sees the files it created through the API; a file another
program made there stays invisible to it, and creating a file whose name is already there is recorded (Google
would make a second file of that name). Answers cross-origin requests (the Android app's page is on another
origin) like Google does. Used by mobile_sync_test.py and android_test.py.
"""

import functools
import http.server
import json
import socket
import threading
import urllib.parse
import uuid
from pathlib import Path

TOKEN = "test-token"


class FakeDrive:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.items: dict[str, dict] = {}  # id → {"path", "folder", "parent"}
        self.log: list[str] = []
        self.duplicates: list[str] = []
        self.lock = threading.Lock()

    def visible(self, item_id: str) -> dict | None:
        item = self.items.get(item_id)
        return item if item and item["path"].exists() else None

    def created_files(self) -> list[str]:
        return sorted(it["path"].name for it in self.items.values() if not it["folder"])


class Handler(http.server.SimpleHTTPRequestHandler):
    drive: FakeDrive = None  # set by start()
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript",
                      ".js": "text/javascript", ".wasm": "application/wasm",
                      ".webmanifest": "application/manifest+json"}

    def log_message(self, *args) -> None:
        pass

    def end_headers(self) -> None:
        if self.path.startswith("/fake-drive/"):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        super().end_headers()

    def _json(self, data, status=200) -> bool:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return True

    def _drive(self, method: str) -> bool:
        url = urllib.parse.urlsplit(self.path)
        if not url.path.startswith("/fake-drive/"):
            return False
        if method == "OPTIONS":
            self.send_response(204)
            self.end_headers()
            return True
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._json({"error": "unauthorized"}, 401)
        path = url.path[len("/fake-drive"):]
        qs = dict(urllib.parse.parse_qsl(url.query))
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if method in ("POST", "PATCH") else b""
        d = self.drive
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
                return self._json({"files": files})
            if method == "GET" and path.startswith("/drive/v3/files/"):
                item_id = path.rsplit("/", 1)[1]
                item = d.visible(item_id)
                if not item:
                    return self._json({"error": "not found"}, 404)
                if qs.get("alt") == "media":
                    data = item["path"].read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return True
                return self._json({"id": item_id, "trashed": False})
            if method == "POST" and path == "/drive/v3/files":  # a folder
                meta = json.loads(body)
                p = d.root / meta["name"]
                if p.exists():
                    d.duplicates.append(meta["name"])
                p.mkdir(exist_ok=True)
                item_id = uuid.uuid4().hex
                d.items[item_id] = {"path": p, "folder": True, "parent": None}
                return self._json({"id": item_id})
            if method == "POST" and path == "/upload/drive/v3/files":  # multipart: metadata + content
                boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
                parts = [p for p in body.split(b"--" + boundary) if p.strip() not in (b"", b"--")]
                meta = json.loads(parts[0].split(b"\r\n\r\n", 1)[1])
                content = parts[1].split(b"\r\n\r\n", 1)[1][:-2]  # minus the \r\n before the next boundary
                p = d.items[meta["parents"][0]]["path"] / meta["name"]
                if p.exists():
                    d.duplicates.append(meta["name"])
                p.write_bytes(content)
                item_id = uuid.uuid4().hex
                d.items[item_id] = {"path": p, "folder": False, "parent": meta["parents"][0]}
                return self._json({"id": item_id})
            if method == "PATCH" and path.startswith("/upload/drive/v3/files/"):
                item = d.visible(path.rsplit("/", 1)[1])
                if not item:
                    return self._json({"error": "not found"}, 404)
                with open(item["path"], "wb") as f:  # in place, as Google Drive brings a new version down
                    f.write(body)
                return self._json({"id": path.rsplit("/", 1)[1]})
        return self._json({"error": f"not faked: {method} {path}"}, 400)

    def do_GET(self):
        if not self._drive("GET"):
            super().do_GET()

    def do_POST(self):
        self._drive("POST")

    def do_PATCH(self):
        self._drive("PATCH")

    def do_OPTIONS(self):
        self._drive("OPTIONS")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(site: Path, drive_root: Path, host: str = "127.0.0.1") -> tuple[http.server.ThreadingHTTPServer, int, FakeDrive]:
    """Serve `site` and the fake Drive (under /fake-drive/) on a free port, in a thread."""
    drive = FakeDrive(drive_root)
    handler = type("BoundHandler", (Handler,), {"drive": drive})
    port = free_port()
    server = http.server.ThreadingHTTPServer((host, port), functools.partial(handler, directory=str(site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port, drive
