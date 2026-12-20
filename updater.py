#!/usr/bin/env python3
"""
Abid Grow More CineForge — one-click update file system.

Abid ko har change par poori zip download/extract nahi karni parti.
Muse/team lead ek chhoti si update zip bhejta hai (make_update.py se bani),
Abid tool ke Update hisse mein woh file select karke "Update file lagayein"
dabata hai. Tool khud:
  1. Zip validate karta hai (manifest, version, file list, SHA-256)
  2. Replace honay wali files ka backup backups/<timestamp>/ mein rakhta hai
  3. Sirf manifest mein likhi code/asset files replace karta hai
  4. .env (API keys), outputs/ (videos), .venv/, bin/ (FFmpeg) aur
     assets/avatar.png ko KABHI touch nahi karta — avatar sirf tab badlega
     jab manifest mein "include_avatar": true saaf likha ho.

GitHub auto-update (v2.0.1 se): tool Abid ke PUBLIC repo
(craftpro185-coder/abid-grow-more-cineforge) ki main branch par VERSION
file check karta hai. Naya version ho to sirf batata hai; user confirm
kare to poora repo archive (codeload zip) download karke wohi validated
updater chalata hai — GitHub Release banane ki zaroorat nahi. Manual
update-file wala tareeqa fallback ke tor par hamesha mojood hai.
"""
import hashlib
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
APP_NAME = "Abid Grow More CineForge"
MANIFEST_NAME = "update_manifest.json"

PROTECTED_PREFIXES = ("outputs/", "outputs\\", ".venv/", ".venv\\",
                      "bin/", "bin\\", "uploads/", "uploads\\",
                      "backups/", "backups\\")
AVATAR_PATH = "assets/avatar.png"
ALLOWED_EXTENSIONS = {".py", ".md", ".txt", ".bat", ".sh", ".csv", ".png",
                      ".jpg", ".jpeg", ".json", ".example", ".b64"}
ALLOWED_NAMES = {"VERSION", ".gitignore", ".env.example"}
MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 80 * 1024 * 1024


class UpdateError(ValueError):
    """Roman Urdu error jo seedha user ko dikhaya ja sakta hai."""


def current_version(base_dir=None):
    base = Path(base_dir or BASE_DIR)
    try:
        return (base / "VERSION").read_text(encoding="utf-8").strip() or "2.0"
    except Exception:
        return "2.0"


def current_build(base_dir=None):
    """Local manifest se monotonic build number (version reset ke baad
    asal comparison build se hoti hai: v1.0.0 build 400 > v3.0.1)."""
    base = Path(base_dir or BASE_DIR)
    try:
        manifest = json.loads((base / MANIFEST_NAME).read_text(encoding="utf-8"))
        return int(manifest.get("build") or 0)
    except Exception:
        return 0


def _is_newer(new_version, new_build, base):
    """Build dono taraf ho to build compare; naya build>=400 aur purana
    bina build (v3.x) ho to bhi naya hai (version reset crossing)."""
    cur_build = current_build(base)
    if new_build and cur_build:
        return new_build > cur_build
    if new_build and new_build >= 400 and not cur_build:
        return True
    return _version_tuple(new_version) > _version_tuple(current_version(base))


def _version_tuple(value):
    parts = re.findall(r"\d+", str(value or ""))
    return tuple(int(p) for p in parts[:4]) or (0,)


def _safe_rel_path(raw):
    path = str(raw or "").strip().replace("\\", "/")
    if not path or path.startswith("/") or ":" in path.split("/")[0]:
        raise UpdateError(f"Update file mein ghalat path hai: {raw!r}. Ye update nahi lag sakti.")
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise UpdateError("Update file mein folder se bahar janay wala path hai. Ye update reject kar di gayi hai.")
    return "/".join(parts)


def _check_protected(rel_path, manifest):
    low = rel_path.lower()
    if low == ".env" or low.startswith((".env.",)) and low != ".env.example":
        raise UpdateError("Update file aap ki .env (API keys) ko chhoonay ki koshish kar rahi hai. Reject kar di gayi.")
    for prefix in PROTECTED_PREFIXES:
        if low == prefix.rstrip("/\\") or low.startswith(prefix.replace("\\", "/")):
            raise UpdateError(
                f"Update file protected hisse ({rel_path}) ko badalnay ki koshish kar rahi hai. "
                "Aap ki videos, keys aur setup mehfooz hain — update reject kar di gayi.")
    if low == AVATAR_PATH and not manifest.get("include_avatar"):
        raise UpdateError(
            "Update file aap ka avatar badalnay ki koshish kar rahi hai lekin manifest mein "
            "include_avatar nahi likha. Reject kar di gayi — aap ki photo mehfooz hai.")


def _open_update(data):
    if len(data) > MAX_ZIP_BYTES:
        raise UpdateError("Update file bohat bari hai (50 MB se zyada). Sahi chhoti update file select karein.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise UpdateError("Ye file sahi zip nahi hai. Muse ki bheji hui update zip select karein.")
    names = [n for n in zf.namelist() if not n.endswith("/")]
    if len(names) != len(set(names)):
        raise UpdateError(
            "Update zip mein duplicate files hain. Ye sahi update file nahi lagti — "
            "reject kar di gayi, kuch change nahi hua.")
    # Manifest root par, ya ek top folder ke andar ho sakta hai
    manifest_entry = None
    for name in names:
        if name == MANIFEST_NAME or name.endswith("/" + MANIFEST_NAME):
            manifest_entry = name
            break
    if not manifest_entry:
        raise UpdateError(
            "Ye CineForge ki update file nahi lagti — is mein update manifest nahi mila. "
            "Sirf wohi chhoti update zip lagayein jo Muse ne bheji ho, koi aur zip nahi.")
    prefix = manifest_entry[: -len(MANIFEST_NAME)]  # "" ya "folder/"
    try:
        manifest = json.loads(zf.read(manifest_entry).decode("utf-8"))
    except Exception:
        raise UpdateError("Update manifest parha nahi ja saka. File dobara download karke try karein.")
    if manifest.get("app") != APP_NAME:
        raise UpdateError("Ye update kisi aur tool ki lagti hai. Reject kar di gayi.")
    version = str(manifest.get("version") or "").strip()
    if not re.fullmatch(r"\d+(\.\d+){1,3}", version):
        raise UpdateError("Update manifest mein sahi version number nahi hai. Reject kar di gayi.")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise UpdateError("Update manifest mein file list khaali hai. Reject kar di gayi.")
    return zf, prefix, manifest, version, files


def validate_update(data, base_dir=None):
    """Zip ko check karo, kuch change kiye baghair. Manifest return karta hai."""
    base = Path(base_dir or BASE_DIR)
    zf, prefix, manifest, version, files = _open_update(data)
    new_build = int(manifest.get("build") or 0)
    if not _is_newer(version, new_build, base) and \
            _version_tuple(version) != _version_tuple(current_version(base)):
        raise UpdateError(
            f"Ye update purani hai (v{version}), aap ke paas pehle se "
            f"v{current_version(base)} hai. Kuch change nahi kiya gaya.")
    total = 0
    checked = []
    for entry in files:
        if not isinstance(entry, dict) or "path" not in entry:
            raise UpdateError("Update manifest ki file list sahi format mein nahi hai.")
        rel = _safe_rel_path(entry["path"])
        _check_protected(rel, manifest)
        ext = Path(rel).suffix.lower()
        if rel not in ALLOWED_NAMES and ext not in ALLOWED_EXTENSIONS:
            raise UpdateError(f"Update mein is type ki file allowed nahi: {rel}. Reject kar di gayi.")
        zip_name = prefix + rel
        if zip_name not in zf.namelist():
            raise UpdateError(f"Update zip mein file ghayb hai: {rel}. File dobara download karein.")
        info = zf.getinfo(zip_name)
        if info.file_size > MAX_FILE_BYTES:
            raise UpdateError(f"Update ki ek file bohat bari hai: {rel}. Reject kar di gayi.")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise UpdateError("Update file kul mila kar bohat bari hai. Reject kar di gayi.")
        expected = str(entry.get("sha256") or "").strip().lower()
        if expected:
            blob = zf.read(zip_name)
            actual = hashlib.sha256(blob).hexdigest()
            if actual != expected:
                # GitHub archive mein line endings (LF/CRLF) badal sakti hain —
                # wohi file ho to normalized hash match kar jayega.
                normalized = blob.replace(b"\r\n", b"\n")
                crlf = normalized.replace(b"\n", b"\r\n")
                if expected not in (hashlib.sha256(normalized).hexdigest(),
                                    hashlib.sha256(crlf).hexdigest()):
                    raise UpdateError(
                        f"File {rel} ka checksum match nahi hua — download adhoora ya file "
                        "badli hui ho sakti hai. Kuch change nahi kiya gaya, file dobara download karein.")
        checked.append(rel)
    return {"version": version, "build": new_build, "files": checked,
            "notes": str(manifest.get("notes") or ""),
            "include_avatar": bool(manifest.get("include_avatar"))}


def apply_update(data, base_dir=None, log=print):
    """
    Validated update lagao: backup banao, files replace karo, VERSION update karo.
    .env / outputs / .venv / bin / avatar (bina include_avatar) kabhi touch nahi hotay.
    """
    base = Path(base_dir or BASE_DIR)
    info = validate_update(data, base)
    zf, prefix, manifest, version, files = _open_update(data)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = base / "backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)

    replaced = []
    for entry in files:
        rel = _safe_rel_path(entry["path"])
        dest = base / rel
        if dest.exists():
            backup_path = backup_dir / rel
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dest, backup_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".update-tmp")
        tmp.write_bytes(zf.read(prefix + rel))
        tmp.replace(dest)  # atomic replace
        replaced.append(rel)
        log(f"Update: {rel} replace ho gayi (purani backup mein hai).")

    # update_manifest.json bhi sync ho jaye taake local copy purani na rahe.
    # (Manifest apni file list mein khud ko shamil nahi karta — us ka apna
    # hash khud ke andar likhna mumkin nahi. Is liye ye alag se copy hota hai.)
    if MANIFEST_NAME not in replaced:
        manifest_dest = base / MANIFEST_NAME
        if manifest_dest.exists():
            shutil.copyfile(manifest_dest, backup_dir / MANIFEST_NAME)
        manifest_dest.write_bytes(zf.read(prefix + MANIFEST_NAME))
        replaced.append(MANIFEST_NAME)

    # VERSION hamesha manifest wali ho jaye (backup ke saath)
    version_file = base / "VERSION"
    if version_file.exists() and "VERSION" not in replaced:
        shutil.copyfile(version_file, backup_dir / "VERSION")
    version_file.write_text(version + "\n", encoding="utf-8")

    log(f"Update mukammal: v{version} lag gaya. Backup: {backup_dir}")
    return {"version": version, "files": replaced, "backup_dir": str(backup_dir),
            "notes": info["notes"], "restart_required": True,
            "message": "Update ho gaya! Ab tool band karke start.bat dobara chalayein, "
                       "naya version chal jayega. Aap ki videos, API keys aur avatar mehfooz hain."}


# ---------------------------------------------------------- GitHub auto-check
# Sirf PUBLIC repo ke saath chalta hai. Koi GitHub token/password kabhi
# manga ya save nahi kiya jata. Tool sirf notify karta hai — code tabhi
# badalta hai jab user khud "Update karein" par confirm kare.
import os
import urllib.error
import urllib.request

GITHUB_API = "https://api.github.com/repos/{owner}/{repo}/releases/latest"
UPDATE_ASSET_NAME = "cineforge-update.zip"
# Abid ka apna public repo — default pehle se set hai, type karne ki zaroorat nahi.
DEFAULT_GITHUB_REPO = "craftpro185-coder/abid-grow-more-cineforge"
RAW_VERSION_URL = "https://raw.githubusercontent.com/{owner}/{repo}/main/VERSION"
RAW_MANIFEST_URL = ("https://raw.githubusercontent.com/{owner}/{repo}/main/"
                    "update_manifest.json")
CODELOAD_URL = "https://codeload.github.com/{owner}/{repo}/zip/refs/heads/main"


def validate_repo_format(repo):
    repo = str(repo or "").strip().strip("/")
    if not repo:
        raise UpdateError(
            "GitHub repo set nahi hai. Settings mein apna repo is format mein "
            "likhein: username/repo-name (masalan abidgrowmore/cineforge).")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}", repo):
        raise UpdateError(
            "GitHub repo ka format sahi nahi hai. Is tarah likhein: username/repo-name "
            "(sirf naam, poora link nahi).")
    return repo


def saved_github_repo(base_dir=None):
    """Repo naam .env se parho (ye secret nahi hai)."""
    base = Path(base_dir or BASE_DIR)
    env_path = base / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("GITHUB_REPO="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return DEFAULT_GITHUB_REPO  # default: Abid ka apna repo, type karna lazmi nahi


def save_github_repo(repo, base_dir=None):
    """Repo naam local .env mein save karo. API keys wali lines mehfooz rehti hain."""
    repo = validate_repo_format(repo)
    base = Path(base_dir or BASE_DIR)
    env_path = base / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    lines = [l for l in lines if not l.strip().startswith("GITHUB_REPO=")]
    lines.append(f"GITHUB_REPO={repo}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.environ["GITHUB_REPO"] = repo
    return repo


def _http_get(url, opener=None, timeout=20, not_found_ok=False):
    """GET request. opener test ke liye inject ho sakta hai (mock fixture)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": "AbidGrowMoreCineForge-Updater",
        "Accept": "application/vnd.github+json",
    })
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            if not_found_ok:
                return None
            raise UpdateError(
                "GitHub par repo nahi mila. Check karein: repo PUBLIC hai aur "
                "naam sahi likha hai (username/repo).")
        if exc.code in (403, 429):
            raise UpdateError(
                "GitHub ne abhi request rok di hai (rate limit). Kuch dair baad dobara "
                "try karein, ya manual update file laga lein.")
        raise UpdateError(f"GitHub se jawab nahi mila (HTTP {exc.code}). Baad mein try karein.")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise UpdateError(
            "Internet connect nahi ho raha, is liye update check nahi ho saka. "
            "Internet on karke dobara try karein — ya manual update file laga lein.")


def _check_github_release(repo, base, opener=None):
    """Purana tareeqa (fallback): latest GitHub Release check karo."""
    owner, name = repo.split("/", 1)
    raw = _http_get(GITHUB_API.format(owner=owner, repo=name), opener=opener)
    try:
        release = json.loads(raw.decode("utf-8"))
    except Exception:
        raise UpdateError("GitHub ka jawab samajh nahi aaya. Baad mein dobara try karein.")
    tag = str(release.get("tag_name") or "").strip()
    latest = tag.lstrip("vV").strip()
    if not re.fullmatch(r"\d+(\.\d+){1,3}", latest):
        raise UpdateError(
            f"GitHub release ka version tag samajh nahi aaya ({tag!r}). "
            "Release tag is format mein rakhein: v2.0.1")
    current = current_version(base)
    assets = release.get("assets") or []
    asset = next((a for a in assets if a.get("name") == UPDATE_ASSET_NAME), None) \
        or next((a for a in assets if str(a.get("name", "")).lower().endswith(".zip")), None)
    result = {"repo": repo, "current": current, "latest": latest, "source": "release",
              "notes": str(release.get("body") or "").strip()[:2000],
              "html_url": release.get("html_url") or "",
              "asset_name": (asset or {}).get("name") or "",
              "asset_url": (asset or {}).get("browser_download_url") or ""}
    if _version_tuple(latest) <= _version_tuple(current):
        result["status"] = "up_to_date"
        result["message"] = f"Aap ke paas latest version hai (v{current}). Koi update nahi hai."
        return result
    if not result["asset_url"]:
        raise UpdateError(
            f"Naya version v{latest} GitHub par hai lekin release mein update zip "
            f"({UPDATE_ASSET_NAME}) attach nahi hai. Manual update file laga lein.")
    result["status"] = "update_available"
    result["message"] = (f"Naya version v{latest} available hai (aap ke paas v{current} hai). "
                         "Update karne ke liye button dabayein — aap ki videos, keys aur "
                         "avatar mehfooz rahenge.")
    return result


def check_github_update(repo=None, base_dir=None, opener=None):
    """
    GitHub repo ki main branch par VERSION check karo (primary tareeqa,
    Release ki zaroorat nahi). Kuch download/replace NAHI hota — sirf khabar.
    Agar repo mein VERSION file na mile to purana Release wala tareeqa
    fallback ke tor par try hota hai.
    Return: {status: up_to_date|update_available, current, latest, notes,
             asset_name, asset_url, html_url, repo, source}
    """
    base = Path(base_dir or BASE_DIR)
    repo = validate_repo_format(saved_github_repo(base) if repo is None else repo)
    owner, name = repo.split("/", 1)
    raw = _http_get(RAW_VERSION_URL.format(owner=owner, repo=name),
                    opener=opener, not_found_ok=True)
    if raw is None:
        # Repo mein VERSION nahi mila — shayad purana release-based setup hai.
        return _check_github_release(repo, base, opener=opener)
    latest = raw.decode("utf-8", errors="ignore").strip().lstrip("vV").strip()
    if not re.fullmatch(r"\d+(\.\d+){1,3}", latest):
        raise UpdateError(
            "GitHub repo ki VERSION file samajh nahi aayi. Muse ko batayein, "
            "woh repo theek kar dega. Tab tak manual update file laga sakte hain.")
    current = current_version(base)
    notes = ""
    remote_build = 0
    raw_manifest = _http_get(RAW_MANIFEST_URL.format(owner=owner, repo=name),
                             opener=opener, not_found_ok=True)
    if raw_manifest:
        try:
            remote_manifest = json.loads(raw_manifest.decode("utf-8"))
            notes = str(remote_manifest.get("notes") or "")[:2000]
            remote_build = int(remote_manifest.get("build") or 0)
        except Exception:
            notes = ""
    result = {"repo": repo, "current": current, "latest": latest, "source": "repo",
              "notes": notes,
              "html_url": f"https://github.com/{owner}/{name}",
              "asset_name": f"{name}-main.zip (GitHub repo archive)",
              "asset_url": CODELOAD_URL.format(owner=owner, repo=name)}
    if not _is_newer(latest, remote_build, base):
        result["status"] = "up_to_date"
        result["message"] = f"Aap ke paas latest version hai (v{current}). Koi update nahi hai."
        return result
    result["status"] = "update_available"
    result["message"] = (f"Naya version v{latest} available hai (aap ke paas v{current} hai). "
                         "Update karne ke liye button dabayein — aap ki videos, keys aur "
                         "avatar mehfooz rahenge.")
    return result


def download_and_apply_github_update(repo=None, base_dir=None, log=print, opener=None):
    """
    User ke confirm karne ke BAAD hi bulaya jata hai: GitHub repo archive
    (ya fallback release asset) download karke wohi validated updater path
    chalata hai (manifest + backup + mehfooz files).
    """
    base = Path(base_dir or BASE_DIR)
    info = check_github_update(repo, base, opener=opener)
    if info["status"] != "update_available":
        return {**info, "applied": False}
    log(f"GitHub se update download ho raha hai: {info['asset_name']} (v{info['latest']})…")
    try:
        data = _http_get(info["asset_url"], opener=opener, timeout=120)
    except UpdateError as exc:
        raise UpdateError(f"Update download fail ho gaya. {exc}")
    if len(data) > MAX_ZIP_BYTES:
        raise UpdateError("Download hui update file bohat bari hai (50 MB se zyada). Reject kar di gayi.")
    result = apply_update(data, base, log=log)
    return {**result, "applied": True, "repo": info["repo"],
            "latest": info["latest"], "notes": info["notes"]}
