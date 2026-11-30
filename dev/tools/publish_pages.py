"""Publish the two small pages Google's consent screen links to (the app's home page and its privacy page) on GitHub
Pages: mobile/pages/index.html (points to the Android app on GitHub Releases), mobile/privacy.html and the icon. They
are the only commit of the gh-pages branch (replaced each time).

    runtime\\python\\python.exe dev\\tools\\publish_pages.py
"""

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "pages"
GIT_DIR = ROOT / "build" / ".pages-git"  # outside the site: no .git folder is published
BRANCH = "gh-pages"
FILES = {"index.html": ROOT / "mobile" / "pages" / "index.html", "privacy.html": ROOT / "mobile" / "privacy.html",
         "icon-192.png": ROOT / "app" / "frontend" / "icon-192.png"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    for name, src in FILES.items():
        shutil.copy2(src, OUT / name)
    (OUT / ".nojekyll").write_text("")

    remote = git("remote", "get-url", "origin")
    name, email = git("config", "user.name"), git("config", "user.email")
    shutil.rmtree(GIT_DIR, ignore_errors=True)
    site = ["git", f"--git-dir={GIT_DIR}", f"--work-tree={OUT}", "-c", f"user.name={name}", "-c", f"user.email={email}"]
    for args in (["init", "-q", "-b", BRANCH], ["add", "-A"],
                 ["commit", "-q", "-m", f"Ana sayfa ve gizlilik (kaynak {git('rev-parse', '--short', 'HEAD')})"],
                 ["push", "--force", remote, f"{BRANCH}:{BRANCH}"]):
        subprocess.run([*site, *args], cwd=OUT, check=True)
    shutil.rmtree(GIT_DIR, ignore_errors=True)
    print(f"Yayımlandı: {', '.join(FILES)} → {remote} ({BRANCH})")


if __name__ == "__main__":
    main()
