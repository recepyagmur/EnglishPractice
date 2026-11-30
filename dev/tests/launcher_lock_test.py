"""One app per folder (launcher.acquire_lock), offline in a temporary data folder: launchers started at the same
moment (a double click) — only one starts the app; a lock of a launcher that is gone is taken over; a lock being
written is read correctly; a lock of another computer asks first. Usage: python launcher_lock_test.py"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # ✓ on a Windows (cp1254) console

APP = Path(__file__).resolve().parents[2] / "app"
DATA = Path(tempfile.mkdtemp())
LOCK = DATA / ".lock"
problems = []


def check(ok, what):
    print(("✓ " if ok else "✗ ") + what)
    if not ok:
        problems.append(what)


CHILD = f"""
import sys, time, os
sys.path.insert(0, {str(APP)!r})
import launcher
launcher.LOCK_WAIT = 3
launcher.open_app_window = lambda url: print("WINDOW", url)
launcher.say = lambda m: None
start = float(sys.argv[1])
while time.time() < start:
    time.sleep(0.001)
got = launcher.acquire_lock(8000 + int(sys.argv[2]))
print("GOT" if got else "NO", flush=True)
if got:
    time.sleep(float(sys.argv[3]))
    launcher.release_lock()
"""


def launchers(n: int, hold: float = 6.0) -> list[str]:
    env = {**os.environ, "EP_DATA_DIR": str(DATA), "PYTHONIOENCODING": "utf-8"}
    start = time.time() + 1.5
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, str(start), str(i), str(hold)], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(n)]
    out = []
    for p in procs:
        o, e = p.communicate(timeout=60)
        out.append((o.strip().splitlines() or [e.strip()[-300:]])[-1])
    return out


# 1. Four launchers at the same moment: exactly one starts the app, the others wait (here its app never answers,
# so they give up after LOCK_WAIT while it still runs) and do not start a second app.
results = launchers(4, hold=20)
check(results.count("GOT") == 1 and results.count("NO") == 3, f"aynı anda 4 başlatıcı: yalnız biri açar ({results})")
check(not LOCK.exists(), "açan kapanınca kilit kalkar")

# 1b. The one that got the lock dies while starting: a waiting launcher takes over (one at a time, never two at
# once), so a second click still opens the app.
results = launchers(2, hold=2)
check(results.count("GOT") == 2, f"açan, hazır olmadan kapanırsa bekleyen devralır ({results})")

# 2. A lock left by a launcher that is gone (the process does not exist): taken over.
LOCK.write_text(json.dumps({"machine": "x", "pid": 999999, "port": 8000, "started_at": "2026-01-01T00:00:00"}))
env = {**os.environ, "EP_DATA_DIR": str(DATA)}
code = f"""
import sys; sys.path.insert(0, {str(APP)!r})
import launcher, json
from backend import machine
launcher.LOCK_PATH.write_text(json.dumps({{"machine": machine.machine_name(), "pid": 999999, "port": 8000,
                                          "started_at": "2026-01-01T00:00:00"}}))
launcher.say = lambda m: None
print(launcher.acquire_lock(8001), json.loads(launcher.LOCK_PATH.read_text())["pid"] == __import__("os").getpid())
launcher.release_lock()
"""
out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
check(out == "True True", f"ölmüş başlatıcının kilidi devralınır ({out})")

# 3. A lock that is being written right now (empty for a moment) is read again, not taken as stale.
code = f"""
import sys, threading, time, json; sys.path.insert(0, {str(APP)!r})
import launcher
launcher.LOCK_PATH.write_text("")
def finish():
    time.sleep(0.5)
    launcher.LOCK_PATH.write_text(json.dumps({{"machine": "M", "pid": 1, "port": 8000}}))
threading.Thread(target=finish).start()
print(launcher._read_lock())
"""
out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
check("'machine': 'M'" in out, "yazılmakta olan kilit beklenip doğru okunur")
LOCK.unlink(missing_ok=True)

# 4. A lock of another computer (folder on OneDrive and the like): asks; "H" keeps the app closed.
code = f"""
import sys, json, builtins; sys.path.insert(0, {str(APP)!r})
import launcher
launcher.LOCK_PATH.write_text(json.dumps({{"machine": "BASKA-PC", "pid": 1, "port": 8000, "started_at": "2026-01-01T00:00:00"}}))
launcher.say = lambda m: None
builtins.input = lambda prompt="": "h"
print(launcher.acquire_lock(8000), json.loads(launcher.LOCK_PATH.read_text())["machine"])
"""
out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip()
check(out == "False BASKA-PC", f"başka bilgisayarın kilidinde sorar, 'H' ile açılmaz ({out})")

print("Sorun yok ✓" if not problems else f"{len(problems)} sorun")
sys.exit(1 if problems else 0)
