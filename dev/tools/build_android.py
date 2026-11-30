"""Build the Android app (android/, an APK): the phone app (build_mobile.py: the page, Python, lessons, dictionary)
goes inside the APK, which shows it from its own files (android/.../MainActivity.java). Needs JDK 17 and the
Android SDK (Android Studio's, or ANDROID_SDK_ROOT).

    runtime\\python\\python.exe dev\\tools\\build_android.py                 # debug APK (tests, emulator)
    runtime\\python\\python.exe dev\\tools\\build_android.py --release 1.0.0 # signed APK to publish

The release signing key stays outside the repository: ../english_app-imza/signing.properties next to this folder
(or EP_SIGNING=<path>) with storeFile, storePassword, keyAlias, keyPassword. Keep it safe: an APK signed with
another key cannot be installed over the old one.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "android"
ASSETS = ANDROID / "app" / "src" / "main" / "assets" / "www"
STAGE = ROOT / "build" / "android-www"


def sdk_dir() -> Path:
    for candidate in (os.environ.get("ANDROID_SDK_ROOT"), Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk",
                      os.environ.get("ANDROID_HOME")):
        if candidate and (Path(candidate) / "build-tools").is_dir():
            return Path(candidate)
    sys.exit("Android SDK bulunamadı (build-tools'lu). ANDROID_SDK_ROOT ile göster.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", metavar="VERSION", help="signed release APK, e.g. 1.0.0")
    args = parser.parse_args()

    subprocess.run([sys.executable, str(ROOT / "dev" / "tools" / "build_mobile.py"), str(STAGE)], check=True)
    shutil.rmtree(ASSETS, ignore_errors=True)
    shutil.copytree(STAGE, ASSETS, ignore=shutil.ignore_patterns("sw.js", ".nojekyll"))  # files are local: no cache worker

    sdk = sdk_dir()
    (ANDROID / "local.properties").write_text(f"sdk.dir={sdk.as_posix()}\n", encoding="utf-8")
    gradlew = ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew")
    cmd = [str(gradlew), "--no-daemon", "-q"]
    if args.release:
        signing = Path(os.environ.get("EP_SIGNING") or ROOT.parent / "english_app-imza" / "signing.properties")
        if not signing.exists():
            sys.exit(f"İmza dosyası yok: {signing}")
        major, minor, patch = (int(x) for x in args.release.split("."))
        cmd += ["assembleRelease", f"-PepSigning={signing}", f"-PepVersionName={args.release}",
                f"-PepVersionCode={major * 10000 + minor * 100 + patch}"]
        built, target = ANDROID / "app/build/outputs/apk/release/app-release.apk", \
            ROOT / "build" / f"EnglishPractice-{args.release}.apk"
    else:
        cmd += ["assembleDebug"]
        built, target = ANDROID / "app/build/outputs/apk/debug/app-debug.apk", ROOT / "build" / "EnglishPractice-debug.apk"
    subprocess.run(cmd, cwd=ANDROID, check=True)
    shutil.copy2(built, target)
    print(f"{target} ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
