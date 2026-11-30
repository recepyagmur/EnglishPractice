"""Serve the built phone app (build/mobile, dev/tools/build_mobile.py) on this computer for testing, with the
content types a browser needs (Windows' own table sends .mjs as text/plain, which browsers refuse as a module).

    runtime\\python\\python.exe dev\\tools\\serve_mobile.py [port] [folder]
"""

import functools
import http.server
import mimetypes
import sys
from pathlib import Path

mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("application/manifest+json", ".webmanifest")

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8190
folder = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[2] / "build" / "mobile"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
                      ".webmanifest": "application/manifest+json"}


print(f"http://127.0.0.1:{port}/  ({folder})")
http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(folder))).serve_forever()
