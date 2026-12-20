#!/usr/bin/env python3
"""
CineForge update package bananay wala helper (Muse / team lead ke liye).

Future fixes poori zip ki bajaye ek chhoti update file mein bhejein:

    python make_update.py --version 2.0.1 --files app.py cineforge.py \
        --notes "Caption fix" --out CineForge-Update-v2.0.1.zip

Abid tool ke Update hisse mein ye file select karke ek click mein laga lega.
Avatar bhi badalna ho to --include-avatar ke saath assets/avatar.png shamil karein,
warna updater avatar ko kabhi touch nahi karta.
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
APP_NAME = "Abid Grow More CineForge"


def build_update(version, file_paths, out_path, notes="", include_avatar=False,
                 base_dir=None, build=0):
    base = Path(base_dir or BASE_DIR)
    entries = []
    for raw in file_paths:
        rel = str(raw).replace("\\", "/").strip("/")
        src = base / rel
        if not src.is_file():
            raise SystemExit(f"File nahi mili: {src}")
        data = src.read_bytes()
        entries.append({"path": rel, "sha256": hashlib.sha256(data).hexdigest(),
                        "size": len(data)})
    if any(e["path"] == "assets/avatar.png" for e in entries) and not include_avatar:
        raise SystemExit("avatar.png shamil hai lekin --include-avatar nahi diya. "
                         "Avatar badalna hai to flag lazmi dein.")
    manifest = {"app": APP_NAME, "version": version, "build": int(build or 0),
                "notes": notes,
                "include_avatar": bool(include_avatar), "files": entries}
    out = Path(out_path)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        if any(e["path"] == "update_manifest.json" for e in entries):
            # Repo wala manifest hi zip ka manifest hai — duplicate entry nahi.
            # Shart: manifest mein likhi har file --files mein shamil ho.
            repo_manifest = json.loads(
                (base / "update_manifest.json").read_text(encoding="utf-8"))
            listed = {e["path"] for e in repo_manifest.get("files", [])}
            present = {e["path"] for e in entries}
            missing = listed - present
            if missing:
                raise SystemExit(
                    "update_manifest.json shamil hai lekin manifest ki ye files "
                    f"--files mein nahi hain: {sorted(missing)}. Saari files dein "
                    "ya manifest ko list se hata dein.")
            if str(repo_manifest.get("version")) != str(version):
                raise SystemExit("Manifest ka version --version se match nahi karta.")
            manifest = repo_manifest
        else:
            zf.writestr("update_manifest.json", json.dumps(manifest, indent=2))
        for entry in entries:
            zf.write(base / entry["path"], entry["path"])
    return out, manifest


def main():
    parser = argparse.ArgumentParser(description="CineForge chhoti update zip banao")
    parser.add_argument("--version", required=True, help="naya version, masalan 2.0.1")
    parser.add_argument("--files", nargs="+", required=True,
                        help="changed files, tool folder ke hisaab se (masalan app.py README.md)")
    parser.add_argument("--notes", default="", help="is update mein kya change hai")
    parser.add_argument("--out", default=None, help="output zip ka naam")
    parser.add_argument("--build", type=int, default=0,
                        help="monotonic build number (version reset ke baad)")
    parser.add_argument("--include-avatar", action="store_true",
                        help="sirf tab dein jab avatar bhi badalna ho")
    args = parser.parse_args()
    out = args.out or f"CineForge-Update-v{args.version}.zip"
    path, manifest = build_update(args.version, args.files, out, args.notes,
                                  args.include_avatar, build=args.build)
    print(f"Update package tayyar: {path} "
          f"({path.stat().st_size / 1024:.0f} KB, v{manifest['version']}, "
          f"{len(manifest['files'])} files)")
    print("Abid ko ye file bhej dein — woh tool ke Update hisse se ek click mein laga lega.")


if __name__ == "__main__":
    main()
