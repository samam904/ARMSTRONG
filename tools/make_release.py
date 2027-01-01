#!/usr/bin/env python3
"""For whoever distributes ARMSTRONG: build an update package and its latest.json.

    python tools/make_release.py --base-url https://example.com/armstrong/  [--notes "What's new"]

Upload BOTH files from the dist/ folder to that address. Every installed copy whose update address points at
<base-url>latest.json will offer the update. Bump VERSION in armstrong/__init__.py first.
To bake the update address into the installer you hand out, put it in distribution.json ("update_url").
"""
import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE_TOP = ["README.txt", "requirements.txt", "requirements-windows.txt", "ARMSTRONG.cmd", "armstrong.sh", "uninstall.ps1"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True, help="where you'll upload the files, ending in /")
    ap.add_argument("--notes", default="")
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--desktop-zip", default="", help="the desktop app's zip (ARMSTRONG-Desktop-<version>.zip), published next to the update")
    ap.add_argument("--desktop-version", default="", help="the desktop app's version, e.g. 2.0.0")
    ap.add_argument("--desktop-url", default="", help="where the desktop zip lives, if it isn't next to this release (e.g. an older release)")
    ap.add_argument("--desktop-sha256", default="", help="with --desktop-url: the zip's fingerprint")
    a = ap.parse_args()
    version = re.search(r'VERSION = "([^"]+)"', (ROOT / "armstrong" / "__init__.py").read_text()).group(1)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    zname = f"v{version}.zip"     # the update package (not the installer): named after the version, e.g. v1.2.6.zip
    with zipfile.ZipFile(out / zname, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((ROOT / "armstrong").rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                z.write(p, p.relative_to(ROOT).as_posix())
        for name in INCLUDE_TOP:
            if (ROOT / name).exists():
                z.write(ROOT / name, name)
    digest = hashlib.sha256((out / zname).read_bytes()).hexdigest()
    base = a.base_url if a.base_url.endswith("/") else a.base_url + "/"
    manifest = {"version": version, "url": base + zname, "sha256": digest, "notes": a.notes}
    if a.desktop_zip:
        dz = Path(a.desktop_zip)
        import shutil
        if dz.resolve() != (out / dz.name).resolve():
            shutil.copy2(dz, out / dz.name)
        manifest["desktop"] = {"version": a.desktop_version or "2.0.0", "url": base + dz.name.replace(" ", "%20"),
                               "sha256": hashlib.sha256(dz.read_bytes()).hexdigest()}
    elif a.desktop_url and a.desktop_sha256:
        manifest["desktop"] = {"version": a.desktop_version or "2.0.0", "url": a.desktop_url, "sha256": a.desktop_sha256}
    (out / "latest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    extra = f" and {Path(a.desktop_zip).name}" if a.desktop_zip else ""
    print(f"Built {zname}{extra} and latest.json in {out}\nUpload them to {base}")


if __name__ == "__main__":
    main()
