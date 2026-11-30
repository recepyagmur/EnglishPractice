"""Build the phone app (mobile/README.md) as a static site: the computer's page + the phone's additions, the app's
Python code and content (app-bundle.zip), Pyodide with only the packages the app needs, the dictionary, and the
service worker's file list. The same script builds the site published on GitHub Pages.

    runtime\\python\\python.exe dev\\tools\\build_mobile.py [out_dir] [--dictionary data\\dictionary.db]

Downloads are cached (build/.cache) and checked against Pyodide's own SHA256 list.
"""

import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
MOBILE = ROOT / "mobile"
PYODIDE_VERSION = "314.0.8"
PYODIDE_URL = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"
PYODIDE_CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
PACKAGES = ["fastapi", "pydantic"]  # and what they depend on (from pyodide-lock.json)
CACHE = ROOT / "build" / ".cache" / f"pyodide-{PYODIDE_VERSION}"


def fetch(name: str, sha256: str | None = None) -> Path:
    """A Pyodide file, from the cache or downloaded (checked against the lock file's SHA256 when given)."""
    path = CACHE / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(PYODIDE_URL + name, headers={"User-Agent": "EnglishPractice-build"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        tmp = path.with_suffix(path.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(path)
    if sha256 and hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        path.unlink()
        sys.exit(f"{name}: SHA256 tutmadı (yeniden çalıştır)")
    return path


def pyodide_files() -> list[tuple[str, Path]]:
    files = [(name, fetch(name)) for name in PYODIDE_CORE]
    lock = json.loads((CACHE / "pyodide-lock.json").read_text(encoding="utf-8"))["packages"]
    wanted, todo = set(), list(PACKAGES)
    while todo:
        name = todo.pop().lower().replace("_", "-")  # the lock's names: pydantic-core (its depends: pydantic_core)
        if name in wanted:
            continue
        if name not in lock:
            sys.exit(f"Pyodide {PYODIDE_VERSION} içinde {name} paketi yok")
        wanted.add(name)
        todo += lock[name].get("depends", [])
    for name in sorted(wanted):
        info = lock[name]
        files.append((info["file_name"], fetch(info["file_name"], info.get("sha256"))))
    return files


def app_bundle(out: Path) -> None:
    """backend/*.py + content/** + ep_mobile.py, unpacked to /app on the phone."""
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted((APP / "backend").glob("*.py")):
            z.write(f, f"backend/{f.name}")
        for f in sorted((APP / "content").rglob("*")):
            if f.is_file():
                z.write(f, f"content/{f.relative_to(APP / 'content').as_posix()}")
        z.write(MOBILE / "py" / "ep_mobile.py", "ep_mobile.py")


def page(index: str) -> str:
    """The computer's index.html with the phone's additions."""
    swaps = [
        ('<link rel="manifest" href="manifest.json">', '<link rel="manifest" href="mobile/manifest.webmanifest">'),
        ('<link rel="stylesheet" href="style.css">',
         '<link rel="stylesheet" href="style.css">\n  <link rel="stylesheet" href="mobile/mobile.css">'),
        ('<script src="text.js"></script>', '<script src="mobile/boot.js"></script>\n  <script src="text.js"></script>'),
        ('<script src="selftest.js"></script>',
         '<script src="selftest.js"></script>\n  <script src="mobile/drive.js"></script>\n'
         '  <script src="mobile/phone.js"></script>'),
    ]
    for old, new in swaps:
        if index.count(old) != 1:
            sys.exit(f"index.html beklenen biçimde değil: {old}")
        index = index.replace(old, new)
    return index


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", nargs="?", default=str(ROOT / "build" / "mobile"))
    parser.add_argument("--dictionary", default=str(ROOT / "data" / "dictionary.db"))
    args = parser.parse_args()
    out = Path(args.out)
    dictionary = Path(args.dictionary)
    if not dictionary.exists():
        sys.exit(f"Sözlük bulunamadı: {dictionary}")

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(APP / "frontend", out)
    (out / "index.html").write_text(page((out / "index.html").read_text(encoding="utf-8")), encoding="utf-8")
    (out / "mobile").mkdir()
    for name in ("boot.js", "drive.js", "phone.js", "mobile.css", "manifest.webmanifest"):
        shutil.copy2(MOBILE / name, out / "mobile" / name)
    app_bundle(out / "app-bundle.zip")
    (out / "pyodide").mkdir()
    for name, src in pyodide_files():
        shutil.copy2(src, out / "pyodide" / name)
    (out / "data").mkdir()
    shutil.copy2(dictionary, out / "data" / "dictionary.db")
    shutil.copy2(MOBILE / "privacy.html", out / "privacy.html")  # linked from Google's consent screen
    (out / ".nojekyll").write_text("")  # GitHub Pages: serve every file as it is

    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != ".nojekyll")
    digest = hashlib.sha256()
    for name in files:
        digest.update(name.encode())
        digest.update(hashlib.sha256((out / name).read_bytes()).digest())
    version = f"ep-{digest.hexdigest()[:12]}"
    sw = (MOBILE / "sw.js").read_text(encoding="utf-8")
    sw = sw.replace('"__VERSION__"', json.dumps(version)).replace("__FILES__", json.dumps(["./", *files]))
    (out / "sw.js").write_text(sw, encoding="utf-8")

    size = sum((out / name).stat().st_size for name in files)
    print(f"{out} — {len(files)} dosya, {size / 1e6:.1f} MB, sürüm {version}")


if __name__ == "__main__":
    main()
