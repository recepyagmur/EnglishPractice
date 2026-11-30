"""The phone app (mobile/) in headless Edge, through the Chrome DevTools Protocol: the first visit (Python starts,
the service worker keeps the app on the "phone"), then with the network cut the app must open again and answer
from Python. Build it first (dev/tools/build_mobile.py) and serve it (dev/tools/serve_mobile.py).
Usage: python mobile_offline_test.py [http://127.0.0.1:8190/index.html]"""
import asyncio
import json
import subprocess
import sys
import tempfile
import time
import urllib.request

import websockets

sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # emoji in titles on a Windows (cp1254) console

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8190/index.html"
PORT = 9333

profile = tempfile.mkdtemp()  # a fresh browser profile: a first visit
edge = subprocess.Popen([EDGE, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
                         "--no-first-run", "--window-size=412,900", "about:blank"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def targets():
    for _ in range(50):
        try:
            return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2).read())
        except OSError:
            time.sleep(0.2)
    raise SystemExit("Edge açılmadı")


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
                return "EXC: " + json.dumps(r["exceptionDetails"])[:300]
            return r["result"].get("value")

        wait_ready = """(async () => {
          for (let i = 0; i < 150 && document.getElementById('phone-loading') == null && !document.querySelector('.lesson-card'); i++) await new Promise(r => setTimeout(r, 200));
          for (let i = 0; i < 150 && document.getElementById('phone-loading'); i++) {
            if (/Açılamadı/.test(document.getElementById('phone-loading-text')?.textContent || '')) return 'HATA: ' + document.getElementById('phone-loading-text').textContent;
            await new Promise(r => setTimeout(r, 400));
          }
          await new Promise(r => setTimeout(r, 1500));
          return JSON.stringify({cards: document.querySelectorAll('.lesson-card').length, title: document.querySelector('.page.active h2')?.textContent});
        })()"""

        await cmd("Page.enable")
        await cmd("Network.enable")
        await cmd("Page.navigate", url=URL)
        print("1) ilk ziyaret:", await js(wait_ready))
        sw = await js("""(async () => { const reg = await navigator.serviceWorker.ready;
            for (let i = 0; i < 300 && !(await caches.keys()).length; i++) await new Promise(r => setTimeout(r, 200));
            const keys = await caches.keys(); const c = await caches.open(keys[0]);
            for (let i = 0; i < 300 && (await c.keys()).length < 50; i++) await new Promise(r => setTimeout(r, 200));
            return JSON.stringify({active: reg.active?.state, cache: keys, files: (await c.keys()).length}); })()""", timeout=180)
        print("2) servis çalışanı:", sw)
        await cmd("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=-1, uploadThroughput=-1)
        await cmd("Page.reload", ignoreCache=False)
        await asyncio.sleep(1)
        print("3) internetsiz yeniden açılış:", await js(wait_ready))
        print("4) internetsiz API:", await js("""(async () => { const r = await fetch('/api/words/level/TOP3000'); const d = await r.json();
            return r.status + ' ' + d.words.length + ' kelime'; })()"""))
        print("5) internet gerçekten kapalı mı:", await js("""(async () => { try { await fetch('https://www.google.com/generate_204', {mode: 'no-cors'}); return 'AÇIK'; } catch (e) { return 'kapalı ✓'; } })()"""))


try:
    asyncio.run(main())
finally:
    edge.terminate()
