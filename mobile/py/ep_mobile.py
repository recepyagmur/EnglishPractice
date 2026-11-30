"""English Practice on a phone: the computer's AI-free routes (backend/core_routes.py) on a database in the
browser (Pyodide), with no server. mobile/boot.js unpacks the app (backend/, content/) to /app, mounts the
learner's data (IndexedDB) at /data, calls setup() and then handle() for every /api/ request of the page.

The modules that talk to the AI models (llm_models, ollama_client, corrections) are replaced by stand-ins: the
phone shows none of the features that need them, and if one were called anyway it says so instead of failing
oddly.
"""

import json
import os
import sys
import types

APP = "/app"


class Unavailable:
    """A stand-in for anything of the AI modules: calling it explains that the phone has no AI."""

    def __init__(self, what: str) -> None:
        self.what = what

    def __getattr__(self, name: str) -> "Unavailable":
        return Unavailable(f"{self.what}.{name}")

    def __call__(self, *args, **kwargs):
        raise RuntimeError("Bu özellik telefonda yok: bilgisayardaki yapay zekâ gerekir.")


def _stand_in(name: str, **attrs) -> types.ModuleType:
    module = types.ModuleType(f"backend.{name}")
    module.__dict__.update(attrs)
    module.__getattr__ = lambda attr: Unavailable(f"{name}.{attr}")  # PEP 562: `from x import y` works too
    sys.modules[module.__name__] = module
    return module


def _no_threads() -> None:
    """FastAPI runs plain (def) endpoints in a worker thread; the browser has none: run them in place."""
    import fastapi.dependencies.utils
    import fastapi.routing
    import starlette.concurrency

    async def run_in_place(func, *args, **kwargs):
        return func(*args, **kwargs)

    for module in (fastapi.routing, fastapi.dependencies.utils, starlette.concurrency):
        if hasattr(module, "run_in_threadpool"):
            module.run_in_threadpool = run_in_place


app = None


def setup(data_dir: str, dictionary_path: str, machine_name: str) -> dict:
    """Prepare the app on this phone's data. Returns what the page shows about it."""
    global app
    os.environ["EP_DATA_DIR"] = data_dir
    os.environ["COMPUTERNAME"] = machine_name  # backend/machine.py: this phone's name (profile, sync)
    if APP not in sys.path:
        sys.path.insert(0, APP)
    _no_threads()

    import backend

    stand_ins = {
        "llm_models": _stand_in("llm_models"),
        "ollama_client": _stand_in("ollama_client", OllamaError=type("OllamaError", (Exception,), {})),
        "corrections": _stand_in("corrections"),
    }
    for name, module in stand_ins.items():
        setattr(backend, name, module)

    from fastapi import FastAPI

    from backend import core_routes, db, dictionary
    from pathlib import Path

    dictionary.DB_PATH = Path(dictionary_path)  # downloaded with the app, not part of the learner's data
    db.init_db()

    app = FastAPI(title="English Practice (telefon)")

    @app.get("/api/health")
    def health():
        off = {"ok": None, "state": "off", "message": "Telefonda yok (bilgisayarda çalışır)."}
        return {"mobile": True, "restart_needed": False, "start_script": "", "sync_notice": None,
                "sync_replaced_at": None, "update": None, "ollama": off, "whisper": off, "tts": off}

    @app.get("/api/exams")
    def exams():
        return []  # level exams have speaking and writing parts: on the computer

    app.include_router(core_routes.router)
    return {"python": sys.version.split()[0], "dictionary": dictionary.available()}


async def handle(method: str, url: str, body: str | None) -> list:
    """One request of the page → [status, body, content type], through the same FastAPI routing as the computer."""
    path, _, query = url.partition("?")
    data = (body or "").encode("utf-8")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method.upper(),
        "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
        "headers": [(b"content-type", b"application/json"), (b"host", b"phone")],
        "client": ("127.0.0.1", 0), "server": ("phone", 80),
    }
    sent, response = [], {"status": 500, "body": b"", "type": "application/json"}

    async def receive():
        if sent:
            return {"type": "http.disconnect"}
        sent.append(True)
        return {"type": "http.request", "body": data, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            response["status"] = message["status"]
            for key, value in message.get("headers", []):
                if key.lower() == b"content-type":
                    response["type"] = value.decode()
        elif message["type"] == "http.response.body":
            response["body"] += message.get("body", b"")

    try:
        await app(scope, receive, send)
    except Exception as e:  # an error in a route: the page shows it like the computer's server error
        return [500, json.dumps({"detail": f"{type(e).__name__}: {e}"}, ensure_ascii=False), "application/json"]
    return [response["status"], response["body"].decode("utf-8", "replace"), response["type"]]
