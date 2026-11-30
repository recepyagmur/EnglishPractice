"""Publish the phone app (mobile/README.md) on GitHub Pages: build it (build_mobile.py) and send build/mobile as
the only commit of the repository's gh-pages branch (replaced each time, so the repository does not grow with every
version). Pages serves it at https://<owner>.github.io/<repo>/. The dictionary is built on this computer
(setup/build_dictionary.py), so the site is published from here, not from GitHub's machines.

    runtime\\python\\python.exe dev\\tools\\publish_mobile.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "mobile"
GIT_DIR = ROOT / "build" / ".pages-git"  # outside the site: no .git folder is published
BRANCH = "gh-pages"


def git(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    subprocess.run([sys.executable, str(ROOT / "dev" / "tools" / "build_mobile.py")], check=True)
    remote = git("remote", "get-url", "origin")
    name, email = git("config", "user.name"), git("config", "user.email")
    version = (OUT / "sw.js").read_text(encoding="utf-8").split('const VERSION = "')[1].split('"')[0]
    source = git("rev-parse", "--short", "HEAD")

    shutil.rmtree(GIT_DIR, ignore_errors=True)
    site = ["git", f"--git-dir={GIT_DIR}", f"--work-tree={OUT}", "-c", f"user.name={name}", "-c", f"user.email={email}"]
    run = lambda *args: subprocess.run([*site, *args], cwd=OUT, check=True)  # noqa: E731
    run("init", "-q", "-b", BRANCH)
    run("add", "-A")
    run("commit", "-q", "-m", f"Telefon sürümü {version} (kaynak {source})")
    run("push", "--force", remote, f"{BRANCH}:{BRANCH}")
    shutil.rmtree(GIT_DIR, ignore_errors=True)
    print(f"Yayımlandı: {version} → {remote} ({BRANCH})")


if __name__ == "__main__":
    main()
