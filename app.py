#!/usr/bin/env python3
"""
Abid Grow More CineForge — HD Video Maker (v1.0.0, build 400)
Local web UI. Run:  python app.py            -> http://127.0.0.1:8765
Demo render:        python app.py --demo     -> short test video, no UI
"""
import argparse
import base64
import csv
import io
import json
import mimetypes
import os
import shutil
import threading
import time
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import cineforge
import updater
import youtube_upload

BASE_DIR = Path(__file__).resolve().parent
JOBS = {}  # job_id -> {status, log:[], result, error}


def ensure_avatar(base_dir=None):
    """
    Avatar bootstrap: GitHub repo mein binary photo nahi ja sakti, is liye
    photo assets/avatar.png.b64 (text) ki shakal mein repo mein hai.
    Agar assets/avatar.png mojood nahi (fresh GitHub clone), to b64 se
    decode karke bana do. Mojooda avatar kabhi overwrite nahi hota.
    """
    base = Path(base_dir or BASE_DIR)
    avatar = base / "assets" / "avatar.png"
    encoded = base / "assets" / "avatar.png.b64"
    if avatar.is_file() and avatar.stat().st_size > 0:
        return avatar
    if encoded.is_file():
        try:
            avatar.parent.mkdir(parents=True, exist_ok=True)
            avatar.write_bytes(base64.b64decode(
                "".join(encoded.read_text(encoding="ascii").split())))
            print("[avatar] assets/avatar.png.b64 se avatar bana liya gaya.", flush=True)
        except Exception as exc:
            print(f"[avatar] Avatar decode nahi ho saka: {exc}", flush=True)
    return avatar


ensure_avatar()


def ensure_working_avatar(base_dir=None):
    """Laptop par kaam karta avatar: assets/avatar-working.png.b64 se
    decode karo agar missing ho (fresh clone / auto-update)."""
    base = Path(base_dir or BASE_DIR)
    dest = base / "assets" / "avatar-working.png"
    encoded = base / "assets" / "avatar-working.png.b64"
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    if encoded.is_file():
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(base64.b64decode(
                "".join(encoded.read_text(encoding="ascii").split())))
            print("[avatar] working avatar b64 se bana liya gaya.", flush=True)
        except Exception as exc:
            print(f"[avatar] working avatar decode nahi ho saka: {exc}",
                  flush=True)
    return dest


ensure_working_avatar()


def ensure_character_assets(base_dir=None):
    """Character sprites: assets/characters/*.png.b64 se PNG banao agar
    missing hon (fresh GitHub clone). Mojooda PNG kabhi overwrite nahi."""
    base = Path(base_dir or BASE_DIR)
    folder = base / "assets" / "characters"
    if not folder.is_dir():
        return
    for encoded in sorted(folder.glob("*.png.b64")):
        png = folder / encoded.name[:-4]
        if png.is_file() and png.stat().st_size > 0:
            continue
        try:
            png.write_bytes(base64.b64decode(
                "".join(encoded.read_text(encoding="ascii").split())))
            print(f"[characters] {png.name} b64 se bana liya gaya.", flush=True)
        except Exception as exc:
            print(f"[characters] {png.name} decode nahi ho saka: {exc}",
                  flush=True)


ensure_character_assets()


def ensure_panel_assets(base_dir=None):
    """Scene panels (v2.3): assets/panels/*.jpg.b64 se JPG banao agar
    missing hon (fresh GitHub clone / auto-update). Mojooda kabhi
    overwrite nahi hota."""
    base = Path(base_dir or BASE_DIR)
    folder = base / "assets" / "panels"
    if not folder.is_dir():
        return
    for encoded in sorted(folder.glob("*.jpg.b64")):
        jpg = folder / encoded.name[:-4]
        if jpg.is_file() and jpg.stat().st_size > 0:
            continue
        try:
            jpg.write_bytes(base64.b64decode(
                "".join(encoded.read_text(encoding="ascii").split())))
            print(f"[panels] {jpg.name} b64 se bana liya gaya.", flush=True)
        except Exception as exc:
            print(f"[panels] {jpg.name} decode nahi ho saka: {exc}",
                  flush=True)


ensure_panel_assets()


def ensure_media_assets(base_dir=None):
    """SFX + music assets: .b64 se binary banao agar missing hon."""
    base = Path(base_dir or BASE_DIR)
    for folder in ("sfx", "music"):
        folder_path = base / "assets" / folder
        if not folder_path.is_dir():
            continue
        for encoded in sorted(folder_path.glob("*.b64")):
            dest = folder_path / encoded.name[:-4]
            if dest.is_file() and dest.stat().st_size > 0:
                continue
            try:
                dest.write_bytes(base64.b64decode(
                    "".join(encoded.read_text(encoding="ascii").split())))
                print(f"[media] {folder}/{dest.name} b64 se bana liya gaya.",
                      flush=True)
            except Exception as exc:
                print(f"[media] {dest.name} decode nahi ho saka: {exc}",
                      flush=True)


ensure_media_assets()


# ---------------------------------------------------------- 3 channel profiles
CHANNELS_FILE = BASE_DIR / "channels.json"
MAX_CHANNELS = 3
_CHANNEL_LOCK = threading.Lock()


def load_channels():
    """Channel profiles sirf local channels.json mein (max 3)."""
    if not CHANNELS_FILE.is_file():
        return []
    try:
        data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
        channels = data.get("channels", []) if isinstance(data, dict) else data
        return [c for c in channels if isinstance(c, dict)][:MAX_CHANNELS]
    except Exception:
        return []


def _save_channels(channels):
    tmp = CHANNELS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"channels": channels}, indent=2,
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(CHANNELS_FILE)


def validate_channel(payload, existing=None):
    """Profile saaf karke do; ghalti par Roman Urdu ValueError."""
    existing = existing or {}
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Channel ka naam likhein, masalan: Bible Undefeated.")
    if len(name) > 60:
        raise ValueError("Channel ka naam 60 alfaaz se chhota rakhein.")
    language = str(payload.get("language") or "en").strip().lower()
    if language not in ("en", "es", "de"):
        raise ValueError("Language sirf English, Spanish ya German ho sakti hai.")
    voice = str(payload.get("voice") or "male").strip().lower()
    if voice not in ("male", "female"):
        raise ValueError("Voice sirf male ya female ho sakti hai.")
    schedule = str(payload.get("schedule_time") or "").strip()
    if schedule:
        youtube_upload.next_schedule(schedule)  # format check (HH:MM)
    privacy = str(payload.get("privacy") or "private").strip().lower()
    if privacy not in youtube_upload.PRIVACIES:
        raise ValueError("Privacy sirf private, unlisted ya public ho sakti hai.")
    return {
        "id": existing.get("id") or uuid.uuid4().hex[:8],
        "name": name,
        "niche": str(payload.get("niche") or "").strip()[:80],
        "preset": cineforge.normalize_preset(payload.get("preset") or "auto"),
        "voice": voice,
        "language": language,
        "schedule_time": schedule,
        "privacy": privacy,
        "auto_upload": bool(payload.get("auto_upload")),
        "last_video": existing.get("last_video", ""),
        "last_video_at": existing.get("last_video_at", ""),
        "last_youtube_url": existing.get("last_youtube_url", ""),
    }


def save_channel(payload):
    """Create ya update. 3 se zyada profiles nahi ban sakti."""
    with _CHANNEL_LOCK:
        channels = load_channels()
        channel_id = str(payload.get("id") or "").strip()
        existing = next((c for c in channels if c.get("id") == channel_id),
                        None)
        if channel_id and not existing:
            raise ValueError("Ye channel profile nahi mila, page refresh karein.")
        if not existing and len(channels) >= MAX_CHANNELS:
            raise ValueError(
                "Max 3 channel profiles ban sakti hain. Naya channel add "
                "karne se pehle ek purana profile delete ya edit karein.")
        channel = validate_channel(payload, existing)
        if existing:
            channels[channels.index(existing)] = channel
        else:
            channels.append(channel)
        _save_channels(channels)
        return channel


def delete_channel(channel_id):
    with _CHANNEL_LOCK:
        channels = load_channels()
        kept = [c for c in channels if c.get("id") != str(channel_id)]
        if len(kept) == len(channels):
            return False
        _save_channels(kept)
        youtube_upload.disconnect(channel_id, base_dir=BASE_DIR)
        return True


def get_channel(channel_id):
    return next((c for c in load_channels()
                 if c.get("id") == str(channel_id or "")), None)


def channel_public(channel):
    """UI ke liye profile + YouTube status + next schedule. Token kabhi nahi."""
    public = dict(channel)
    status = youtube_upload.connected_status([channel["id"]],
                                             base_dir=BASE_DIR)[channel["id"]]
    public["youtube_connected"] = status["connected"]
    public["youtube_title"] = status["youtube_title"]
    public["connect_pending"] = youtube_upload.pending_status(channel["id"])
    nxt = youtube_upload.next_schedule(channel.get("schedule_time"))
    public["next_schedule"] = nxt.strftime("%d %b, %I:%M %p") if nxt else ""
    return public


def channels_public():
    return [channel_public(c) for c in load_channels()]


def record_channel_video(channel_id, title, youtube=None):
    with _CHANNEL_LOCK:
        channels = load_channels()
        for channel in channels:
            if channel.get("id") == str(channel_id):
                channel["last_video"] = str(title or "")[:120]
                channel["last_video_at"] = datetime.now().strftime(
                    "%d %b, %I:%M %p")
                if youtube and youtube.get("url"):
                    channel["last_youtube_url"] = youtube["url"]
                _save_channels(channels)
                return


def apply_channel_defaults(payload):
    """Channel select ho to usi ki style/voice/language/schedule lagao."""
    channel = get_channel(payload.get("channel_id"))
    if not channel:
        return None
    payload["channel"] = channel["name"]
    if not payload.get("channel_defaults_applied"):
        # UI ne pehle se profile apply nahi kiya (seedha API call) —
        # profile hi default hai.
        payload["preset"] = channel["preset"]
        payload["language"] = channel["language"]
        payload["voice"] = channel["voice"]
        if channel.get("niche"):
            payload["niche"] = channel["niche"]
    if "auto_upload" not in payload:
        payload["auto_upload"] = channel.get("auto_upload", False)
    return channel


def _upload_meta(title_hint, result, channel, script_hint=""):
    title = str(title_hint or "").strip()
    if not title and result:
        title = Path(result.get("out_dir", "video")).name.replace("-", " ")
    description = title
    script_path = (result or {}).get("script")
    script_text = script_hint
    if not script_text and script_path and Path(script_path).is_file():
        script_text = Path(script_path).read_text(
            encoding="utf-8", errors="ignore")
    if script_text.strip():
        description = title + "\n\n" + script_text.strip()[:1200]
    tags = [channel.get("niche"), channel.get("preset"), channel.get("name")]
    tags += [w.strip(".,!?") for w in title.split() if len(w) > 3]
    return title[:100], description, [t for t in tags if t]


def run_youtube_upload(channel, video_path, thumbnail_path, title,
                       description, tags, log, use_schedule=True):
    publish_at = None
    if use_schedule and channel.get("schedule_time"):
        publish_at = youtube_upload.publish_at_iso(channel["schedule_time"])
        log(f"Schedule set hai ({channel['schedule_time']}) — video private "
            "upload hogi aur waqt par khud public ho jayegi.")
    result = youtube_upload.upload_video(
        channel["id"], video_path, title, description=description,
        tags=tags, privacy=channel.get("privacy", "private"),
        publish_at=publish_at, thumbnail_path=thumbnail_path, log=log,
        base_dir=BASE_DIR)
    record_channel_video(channel["id"], title, result)
    return result


def auto_upload_result(channel, payload, result, log):
    """Render ke baad auto-upload; fail ho to video job fail nahi hota."""
    if not channel:
        log("Auto-upload on tha lekin koi channel select nahi tha — video "
            "laptop par tayyar hai, channel chunein to upload ho jayegi.")
        result["youtube"] = {"error": "Koi channel select nahi tha."}
        return
    title, description, tags = _upload_meta(
        payload.get("topic"), result, channel,
        script_hint=str(payload.get("script") or ""))
    try:
        result["youtube"] = run_youtube_upload(
            channel, result["video"],
            (result.get("thumbnails") or [None])[0],
            title, description, tags, log)
    except youtube_upload.YouTubeError as exc:
        log(f"YouTube upload nahi hua: {exc}")
        result["youtube"] = {"error": str(exc)}


def list_outputs(limit=8):
    """Tayyar videos (manual upload button ke liye), nayi pehle."""
    root = BASE_DIR / "outputs"
    videos = sorted(root.glob("*/*/video.mp4"),
                    key=lambda p: p.stat().st_mtime, reverse=True) \
        if root.is_dir() else []
    items = []
    for video in videos[:limit]:
        title = video.parent.name.replace("-", " ")
        project = video.parent / "project.json"
        if project.is_file():
            try:
                title = json.loads(project.read_text(
                    encoding="utf-8")).get("topic") or title
            except Exception:
                pass
        items.append({
            "title": title,
            "video": video.relative_to(root).as_posix(),
            "date": datetime.fromtimestamp(
                video.stat().st_mtime).strftime("%d %b, %I:%M %p"),
        })
    return items



def start_job(kind, payload):
    job_id = uuid.uuid4().hex[:10]
    channel = apply_channel_defaults(payload) if kind == "generate" else \
        get_channel(payload.get("channel_id"))
    queue_label = (f"Channel: {channel['name']}" if channel else
                   "Batch queue (multi-channel)" if kind == "batch"
                   else "Video")
    JOBS[job_id] = {"status": "running", "log": [], "result": None,
                    "error": None, "cancelled": False, "kind": kind,
                    "channel_id": channel["id"] if channel else "",
                    "channel_name": channel["name"] if channel else "",
                    "queue_label": queue_label}

    def log(msg):
        if JOBS[job_id].get("cancelled"):
            raise RuntimeError("Video cancel kar di gayi hai.")
        JOBS[job_id]["log"].append(str(msg))
        print(f"[{job_id}] {msg}", flush=True)

    def worker():
        try:
            if kind == "upload":
                if not channel:
                    raise ValueError("Pehle channel select karein, phir "
                                     "YouTube upload karein.")
                title, description, tags = _upload_meta(
                    payload.get("title"), payload.get("result_hint"),
                    channel, script_hint=payload.get("description", ""))
                youtube = run_youtube_upload(
                    channel, payload["video_path"],
                    payload.get("thumbnail_path"), title, description,
                    tags, log,
                    use_schedule=payload.get("use_schedule", True))
                JOBS[job_id]["result"] = {
                    "upload_only": True, "youtube": youtube,
                    "video": payload["video_path"], "title": title}
            elif kind == "batch":
                rows = list(csv.DictReader(io.StringIO(payload["csv"])))
                results = []
                for i, row in enumerate(rows, 1):
                    title = (row.get("title") or row.get("topic") or "").strip()
                    log(f"--- Batch {i}/{len(rows)}: {title} ---")
                    script_text = (row.get("script") or "").strip()
                    script_file = (row.get("script_file") or "").strip()
                    if script_file and not script_text:
                        sp = Path(script_file)
                        if not sp.is_absolute():
                            sp = BASE_DIR / script_file
                        if not sp.is_file():
                            sp = BASE_DIR / "uploads" / script_file
                        script_text = sp.read_text(encoding="utf-8",
                                                   errors="ignore")
                    voiceover = (row.get("voiceover_file") or "").strip()
                    if voiceover:
                        vp = Path(voiceover)
                        if not vp.is_absolute():
                            vp = BASE_DIR / voiceover
                        if not vp.is_file():
                            vp = BASE_DIR / "uploads" / voiceover
                        voiceover = str(vp)
                    preset_row = (row.get("preset") or "").strip().lower()
                    row_channel_name = (row.get("channel") or "").strip()
                    profile = next(
                        (c for c in load_channels()
                         if c["name"].lower() == row_channel_name.lower()),
                        None)
                    if profile:
                        log(f"[Channel: {profile['name']}] queue mein hai")
                        preset_row = preset_row or profile["preset"]
                    preset_row = preset_row or "general"
                    cfg = {
                        "topic": title,
                        "script": script_text,
                        "voiceover_file": voiceover or None,
                        "niche": (row.get("niche") or "").strip(),
                        "language": (row.get("language") or
                                     (profile or {}).get("language")
                                     or "en").strip().lower(),
                        "voice": (row.get("voice") or
                                  (profile or {}).get("voice")
                                  or "male").strip().lower(),
                        "minutes": float(row.get("length") or row.get("minutes") or 10),
                        "channel": (row.get("channel") or "").strip(),
                        "preset": preset_row,
                        "color": (row.get("color") or "#7c3aed").strip(),
                        "thumb_text": (row.get("thumb_text") or "").strip(),
                        "burn_captions": preset_row != "politics",
                        "use_nvenc": bool(payload.get("use_nvenc")),
                    }
                    result = cineforge.generate(cfg, log)
                    if profile:
                        record_channel_video(profile["id"], title)
                        if profile.get("auto_upload"):
                            auto_upload_result(profile, cfg, result, log)
                    results.append(result)
                JOBS[job_id]["result"] = {"batch": results}
            else:
                # Save uploaded reference images (base64 from the browser)
                ref_paths = []
                uploads = payload.pop("ref_images_b64", []) or []
                if uploads:
                    up_dir = BASE_DIR / "uploads" / job_id
                    up_dir.mkdir(parents=True, exist_ok=True)
                    for i, item in enumerate(uploads[:12]):
                        name = Path(item.get("name", f"ref-{i}.jpg")).name
                        dest = up_dir / f"{i}-{name}"
                        dest.write_bytes(base64.b64decode(item["data"]))
                        ref_paths.append(str(dest))
                payload["ref_images"] = ref_paths
                # Pinkio auto-import: attach ke waqt copy/register ki hui
                # file wohi voiceover_file payload ban jati hai jo batch
                # aur cineforge pehle se samajhte hain. Manual upload
                # (voiceover_b64) ho to woh is par jeet jata hai.
                pinkio_token = payload.pop("pinkio_token", None)
                if pinkio_token:
                    registered = PINKIO_ATTACHED.get(str(pinkio_token))
                    if registered and Path(registered["path"]).is_file():
                        payload["voiceover_file"] = registered["path"]
                        log(f"Pinkio voiceover use ho raha hai: "
                            f"{registered['name']}")
                vo = payload.pop("voiceover_b64", None)
                if vo and vo.get("data"):
                    name = Path(vo.get("name", "voiceover.mp3")).name
                    ext = Path(name).suffix.lower()
                    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".aac"):
                        raise ValueError("Voiceover sirf mp3, wav, m4a ya ogg "
                                         "ho sakti hai.")
                    up_dir = BASE_DIR / "uploads" / job_id
                    up_dir.mkdir(parents=True, exist_ok=True)
                    dest = up_dir / f"voiceover{ext}"
                    dest.write_bytes(base64.b64decode(vo["data"]))
                    payload["voiceover_file"] = str(dest)
                result = cineforge.generate(payload, log)
                if channel:
                    record_channel_video(
                        channel["id"],
                        payload.get("topic") or
                        Path(result.get("out_dir", "")).name)
                if payload.get("auto_upload"):
                    auto_upload_result(channel, payload, result, log)
                JOBS[job_id]["result"] = result
            JOBS[job_id]["status"] = "done"
        except Exception as exc:
            # Screen par raw Python error kabhi nahi; detail job.log mein
            # cineforge.generate pehle hi likh deta hai.
            friendly = str(exc) if isinstance(exc, (ValueError, RuntimeError)) \
                else cineforge.FRIENDLY_ERROR_MSG
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = friendly
            log(f"ERROR: {friendly}")

    threading.Thread(target=worker, daemon=True).start()
    return job_id


KEY_FIELDS = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY"}


def settings_status():
    """Sirf ye batata hai key lagi hai ya nahi — key ki value kabhi return nahi hoti."""
    cineforge.load_env()
    status = {name: bool(os.environ.get(env, "").strip())
              for name, env in KEY_FIELDS.items()}
    status["youtube_client"] = youtube_upload.credentials_configured(BASE_DIR)
    pinkio = pinkio_settings()
    status["pinkio_folder"] = pinkio["folder"]
    status["pinkio_auto_import"] = pinkio["auto_import"]
    status["pinkio_folder_exists"] = bool(
        pinkio["folder"] and Path(pinkio["folder"]).is_dir())
    return status


def save_settings(payload):
    """Keys sirf is machine ki local .env file mein save hoti hain."""
    if payload.get("youtube_client_id") or payload.get("youtube_client_secret"):
        try:
            youtube_upload.save_client_credentials(
                payload.get("youtube_client_id"),
                payload.get("youtube_client_secret"), base_dir=BASE_DIR)
        except youtube_upload.YouTubeError as exc:
            raise ValueError(str(exc))
    # Pinkio settings (folder path + auto-import toggle) bhi isi local
    # .env mein save hoti hain. Sirf tab chhuo jab payload mein aayein,
    # taake keys save karne se Pinkio setting na ude aur ulta bhi.
    pinkio_updates = {}
    if "pinkio_folder" in payload:
        folder = str(payload.get("pinkio_folder") or "").strip().strip('"')
        if any(c in folder for c in "\n\r"):
            raise ValueError("Pinkio folder path sahi nahi hai — dobara "
                             "paste karein.")
        if folder and not Path(folder).is_dir():
            raise ValueError(
                "Pinkio export folder nahi mila: " + folder + " — Pinkio "
                "mein export folder yehi set karke ek dafa export karein, "
                "ya sahi path paste karein.")
        pinkio_updates["PINKIO_FOLDER"] = folder
    if "pinkio_auto_import" in payload:
        pinkio_updates["PINKIO_AUTO_IMPORT"] = (
            "1" if payload.get("pinkio_auto_import") in
            (True, 1, "1", "true", "True", "on") else "0")
    env_path = BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    for name, env_key in KEY_FIELDS.items():
        value = str(payload.get(name) or "").strip()
        if not value:
            continue
        if any(c in value for c in "\n\r \t"):
            raise ValueError(f"{name} key mein space ya newline hai — sahi key paste karein.")
        lines = [l for l in lines if not l.startswith(env_key + "=")]
        lines.append(f"{env_key}={value}")
        os.environ[env_key] = value
    for env_key, value in pinkio_updates.items():
        lines = [l for l in lines if not l.startswith(env_key + "=")]
        if value:
            lines.append(f"{env_key}={value}")
        os.environ[env_key] = value
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return settings_status()


# ---------------------------------------------------------- Pinkio auto-import
# Abid voiceover Pinkio software se banata hai. Koi API/login automation
# nahi — tool sirf woh folder dekhta hai jahan Pinkio export karta hai.
# Nayi mp3/wav/m4a aaye to UI khud attach kar leti hai; usi naam ki .txt
# saath ho to script bhi khud bhar jata hai.
PINKIO_EXTS = {".mp3", ".wav", ".m4a"}
PINKIO_ATTACHED = {}  # token -> {path, name, file_id}
_PINKIO_DURATION_CACHE = {}


def _read_env_values():
    """Local .env fresh parho (load_env setdefault hai, purani value
    chipak sakti hai — Pinkio path save hotay hi asar karna chahiye)."""
    values = {}
    env_path = BASE_DIR / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8",
                                       errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def pinkio_settings():
    values = _read_env_values()
    folder = (values.get("PINKIO_FOLDER")
              or os.environ.get("PINKIO_FOLDER", "")).strip()
    auto = (values.get("PINKIO_AUTO_IMPORT")
            or os.environ.get("PINKIO_AUTO_IMPORT", "")).strip().lower()
    return {"folder": folder, "auto_import": auto in ("1", "true", "on")}


def _pinkio_script_for(audio_path):
    """Usi naam ki .txt saath ho to (script_text, script_name) do."""
    folder = audio_path.parent
    candidates = [folder / (audio_path.stem + ".txt"),
                  folder / (audio_path.stem + ".TXT")]
    if not any(c.is_file() for c in candidates):
        try:  # stem ka case mukhtalif ho (Windows par aam hai)
            for item in folder.iterdir():
                if item.suffix.lower() == ".txt" and \
                        item.stem.lower() == audio_path.stem.lower():
                    candidates = [item]
                    break
        except OSError:
            pass
    for candidate in candidates:
        if candidate.is_file():
            try:
                if candidate.stat().st_size > 2_000_000:
                    return "", candidate.name
                text = candidate.read_text(encoding="utf-8",
                                           errors="ignore").strip()
                return text, candidate.name
            except OSError:
                return "", candidate.name
    return "", ""


def _pinkio_duration(path, size, mtime_ns):
    """ffprobe se duration (ho to), warna None. Poll har 8s hai is liye
    same file ka jawab cache se aata hai."""
    key = (str(path), size, mtime_ns)
    if key in _PINKIO_DURATION_CACHE:
        return _PINKIO_DURATION_CACHE[key]
    duration = None
    try:
        duration = round(float(cineforge.probe_duration(path)), 2)
    except Exception:
        duration = None
    if len(_PINKIO_DURATION_CACHE) > 64:
        _PINKIO_DURATION_CACHE.clear()
    _PINKIO_DURATION_CACHE[key] = duration
    return duration


def _pinkio_file_info(path):
    stat = path.stat()
    _, script_name = _pinkio_script_for(path)
    return {
        "name": path.name,
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "mtime_text": datetime.fromtimestamp(
            stat.st_mtime).strftime("%d %b, %I:%M %p"),
        "duration_seconds": _pinkio_duration(path, stat.st_size,
                                             stat.st_mtime_ns),
        # Naam+size+mtime badlay to nayi file samjho (dobara export bhi)
        "id": f"{path.name}|{stat.st_size}|{stat.st_mtime_ns}",
        "has_script": bool(script_name),
        "script_name": script_name,
    }


def pinkio_latest():
    """Export folder ki sab se nayi mp3/wav/m4a (sirf top level —
    poll har 8 second hai, poora darakht nahi khangalna)."""
    settings = pinkio_settings()
    folder = settings["folder"]
    result = {"configured": bool(folder), "folder": folder,
              "auto_import": settings["auto_import"],
              "folder_exists": False, "latest": None, "error": ""}
    if not folder:
        result["error"] = ("Pinkio export folder set nahi hai — Settings "
                           "mein Pinkio wala folder path daal dein.")
        return result
    root = Path(folder)
    if not root.is_dir():
        result["error"] = ("Pinkio export folder nahi mil raha: " + folder +
                           " — path check karein ya Pinkio se ek export "
                           "karke folder banayein.")
        return result
    result["folder_exists"] = True
    try:
        audios = [p for p in root.iterdir()
                  if p.is_file() and p.suffix.lower() in PINKIO_EXTS
                  and p.stat().st_size > 0]
    except OSError as exc:
        result["error"] = f"Pinkio folder parha nahi ja saka: {exc}"
        return result
    if audios:
        newest = max(audios, key=lambda p: p.stat().st_mtime_ns)
        result["latest"] = _pinkio_file_info(newest)
    return result


def _pinkio_wait_stable(path):
    """Export abhi chal raha ho to file aadhi copy na ho — size/mtime
    rukne tak thoda intezaar karo (max ~5 second)."""
    last = None
    for _ in range(10):
        stat = path.stat()
        current = (stat.st_size, stat.st_mtime_ns)
        if current == last and stat.st_size > 0:
            return stat
        last = current
        time.sleep(0.5)
    return path.stat()


def pinkio_attach(name=""):
    """Latest (ya naam di gayi) Pinkio file ko uploads/pinkio mein copy
    karke voiceover register karo. UI ko token milta hai; generate par
    wohi file voiceover_file ban jati hai (uploaded voiceover wala
    rasta). Saath wali same-name .txt ho to script text bhi wapas."""
    settings = pinkio_settings()
    if not settings["folder"]:
        raise ValueError("Pinkio export folder set nahi hai — Settings "
                         "mein Pinkio wala folder path daal dein.")
    root = Path(settings["folder"])
    if not root.is_dir():
        raise ValueError("Pinkio export folder nahi mil raha: "
                         + settings["folder"])
    if name:
        source = (root / Path(str(name)).name).resolve()
        if source.parent != root.resolve() or \
                source.suffix.lower() not in PINKIO_EXTS or \
                not source.is_file():
            raise ValueError("Pinkio voiceover file nahi mili — Pinkio se "
                             "dobara export karke phir uthayein.")
    else:
        latest = pinkio_latest()["latest"]
        if not latest:
            raise ValueError("Pinkio folder mein abhi koi mp3/wav/m4a "
                             "nahi hai — pehle Pinkio se voiceover "
                             "export karein.")
        source = root / latest["name"]
    stat = _pinkio_wait_stable(source)
    if stat.st_size <= 0:
        raise ValueError("Pinkio file khaali hai — export mukammal karke "
                         "phir uthayein.")
    safe_stem = "".join(c for c in source.stem
                        if c not in '<>:"/\\|?*').strip() or "voiceover"
    dest_dir = BASE_DIR / "uploads" / "pinkio" / uuid.uuid4().hex[:8]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (safe_stem + source.suffix.lower())
    shutil.copy2(source, dest)
    if dest.stat().st_size != source.stat().st_size:
        raise ValueError("Pinkio file copy mukammal nahi hui — export "
                         "khatam honay dein, phir dobara uthayein.")
    info = _pinkio_file_info(source)
    script_text, script_name = _pinkio_script_for(source)
    token = uuid.uuid4().hex
    PINKIO_ATTACHED[token] = {"path": str(dest), "name": source.name,
                              "file_id": info["id"]}
    # Purani copies saaf karo (aakhri 5 rakho) taake bari wav jama na hon
    try:
        copies = sorted((BASE_DIR / "uploads" / "pinkio").iterdir(),
                        key=lambda p: p.stat().st_mtime, reverse=True)
        for old in copies[5:]:
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass
    return {"ok": True, "token": token, "name": source.name,
            "size": info["size"], "mtime": info["mtime"],
            "mtime_text": info["mtime_text"],
            "duration_seconds": info["duration_seconds"],
            "file_id": info["id"], "script": script_text,
            "script_name": script_name,
            "preview_url": "/api/pinkio/preview?token=" + token}


HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Abid Grow More CineForge — HD Video Maker</title>
<style>
:root{--bg:#0d0e12;--panel:#15171e;--panel2:#1a1d26;--line:#262b38;--txt:#f4f5f8;--mut:#9aa1b1;--acc:#7c5cff;--acc-soft:#7c5cff22;--ok:#2fbf71;--err:#e5484d}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,"Segoe UI",system-ui,Arial,sans-serif;background:var(--bg);color:var(--txt);-webkit-font-smoothing:antialiased}
.wrap{max-width:1040px;margin:0 auto;padding:34px 22px 70px}
header.hero{display:flex;gap:22px;align-items:center;margin-bottom:26px}
.avatar-wrap{position:relative;width:252px;height:196px;flex:none;border-radius:18px;background:radial-gradient(120% 130% at 70% 20%,#232842 0%,#14161f 62%);border:1px solid var(--line);overflow:hidden;box-shadow:0 14px 38px #00000055}
.avatar-stage{position:absolute;left:50%;bottom:-4px;width:236px;aspect-ratio:900/802;transform:translateX(-50%);z-index:2}
.avatar{position:absolute;inset:0;width:100%;height:100%;filter:drop-shadow(0 10px 18px #000a)}
/* Rigged overlays — positions avatar-working.png ke face/laptop par naapi hui hain */
.eyelid{position:absolute;width:5.4%;height:3.6%;border-radius:50%;background:linear-gradient(#f2b98c,#df9a67);transform:scaleY(0);transform-origin:top center;z-index:4;animation:blink 4.8s ease-in-out infinite}
.eyelid.left{left:40.4%;top:24.4%}
.eyelid.right{left:49.9%;top:25%;animation-delay:.03s}
@keyframes blink{0%,91%,100%{transform:scaleY(0)}94.5%{transform:scaleY(1)}97%{transform:scaleY(.15)}}
.mouth{position:absolute;left:45.6%;top:36.4%;width:4.4%;height:2.7%;border-radius:50%;background:radial-gradient(ellipse at center,#7a3327 0%,#5c241b 70%,transparent 100%);opacity:0;transform:scaleY(.3);z-index:4}
.avatar-wrap.talking .mouth,.avatar-wrap.talking-now .mouth{opacity:.9;animation:mouthTalk .26s ease-in-out infinite alternate}
@keyframes mouthTalk{from{transform:scaleY(.25)}to{transform:scaleY(1.05)}}
.sound-bars{position:absolute;left:56.5%;top:32.5%;height:20px;display:flex;align-items:center;gap:2.5px;opacity:0;transition:opacity .25s;z-index:4}
.sound-bars i{display:block;width:3px;height:16px;border-radius:2px;background:var(--acc);transform:scaleY(.3)}
.avatar-wrap.talking .sound-bars,.avatar-wrap.talking-now .sound-bars{opacity:1}
.avatar-wrap.talking .sound-bars i,.avatar-wrap.talking-now .sound-bars i{animation:barBounce .5s ease-in-out infinite alternate}
.sound-bars i:nth-child(2){animation-delay:.09s}.sound-bars i:nth-child(3){animation-delay:.18s}.sound-bars i:nth-child(4){animation-delay:.27s}.sound-bars i:nth-child(5){animation-delay:.36s}
@keyframes barBounce{from{transform:scaleY(.25)}to{transform:scaleY(1)}}
.thought{position:absolute;left:57%;top:4%;z-index:4;opacity:0;transition:opacity .3s}
.thought i{position:absolute;border-radius:50%;background:#eef0ff;border:1px solid #c9cdf5}
.thought i:nth-child(1){width:7px;height:7px;left:0;top:22px}
.thought i:nth-child(2){width:11px;height:11px;left:9px;top:11px}
.thought i:nth-child(3){width:17px;height:17px;left:22px;top:-4px}
.avatar-wrap.thinking .thought{opacity:1}
.avatar-wrap.thinking .thought i{animation:thoughtBob 1.5s ease-in-out infinite}
.thought i:nth-child(2){animation-delay:.22s}.thought i:nth-child(3){animation-delay:.44s}
@keyframes thoughtBob{0%,100%{transform:translateY(0)}50%{transform:translateY(-4px)}}
.screen-glow{position:absolute;left:63.5%;top:56.5%;width:26%;height:29%;z-index:3;border-radius:5px;background:linear-gradient(120deg,#7c5cff38,#22d3ee2b);mix-blend-mode:screen;opacity:.35;pointer-events:none;transform:rotate(-1.5deg)}
.avatar-wrap.typing .screen-glow{animation:glowpulse 1.15s ease-in-out infinite}
.timeline-lines{position:absolute;left:66.5%;top:71%;width:21.5%;z-index:4;display:flex;flex-direction:column;gap:3.5px;opacity:0;transition:opacity .3s;pointer-events:none}
.timeline-lines i{display:block;height:4.5px;border-radius:3px;background:linear-gradient(90deg,#7c5cff,#22d3ee,#f472b6);background-size:200% 100%}
.avatar-wrap.typing .timeline-lines{opacity:.95}
.avatar-wrap.typing .timeline-lines i{animation:lineslide 1.15s linear infinite}
.timeline-lines i:nth-child(2){width:72%;animation-delay:.16s}
.timeline-lines i:nth-child(3){width:86%;animation-delay:.32s}
.playhead{position:absolute;left:66.5%;top:68.5%;width:2px;height:15%;background:#fff;box-shadow:0 0 6px #22d3ee;opacity:0;z-index:4;pointer-events:none}
.avatar-wrap.typing .playhead{opacity:.95;animation:playheadMove 2.6s linear infinite}
@keyframes playheadMove{from{left:66.5%}to{left:87.5%}}
.confetti{position:absolute;inset:0;z-index:6;pointer-events:none;overflow:hidden}
.confetti i{position:absolute;top:-8px;width:6px;height:9px;border-radius:2px;opacity:0}
.confetti i:nth-child(odd){border-radius:50%;width:7px;height:7px}
.avatar-wrap.done .confetti i{animation:confettiFall 1.7s ease-in 2}
@keyframes confettiFall{0%{transform:translateY(0) rotate(0);opacity:1}100%{transform:translateY(215px) rotate(560deg);opacity:0}}
/* States — asal job progress se chaltay hain (polling) */
.avatar-wrap.idle .avatar-stage{animation:breathe 4.2s ease-in-out infinite}
.avatar-wrap.thinking .avatar-stage{animation:headTilt 2.6s ease-in-out infinite}
.avatar-wrap.typing .avatar-stage{animation:typingBob .34s ease-in-out infinite}
.avatar-wrap.talking .avatar-stage{animation:talkNod .8s ease-in-out infinite}
.avatar-wrap.done .avatar-stage{animation:celebrate .7s ease-in-out 3}
.avatar-wrap.error .avatar-stage{animation:shake .45s ease-in-out 1}
.avatar-wrap.error .avatar{filter:grayscale(.55) drop-shadow(0 10px 18px #000a)}
@keyframes breathe{0%,100%{transform:translateX(-50%) translateY(0)}50%{transform:translateX(-50%) translateY(-3px)}}
@keyframes headTilt{0%,100%{transform:translateX(-50%) rotate(0)}35%{transform:translateX(-51%) rotate(-1.7deg) translateY(1px)}70%{transform:translateX(-49.4%) rotate(1.1deg)}}
@keyframes typingBob{0%,100%{transform:translateX(-50%) translateY(0) rotate(0)}50%{transform:translateX(-50%) translateY(2.5px) rotate(.35deg)}}
@keyframes talkNod{0%,100%{transform:translateX(-50%) translateY(0) rotate(0)}50%{transform:translateX(-50%) translateY(-1.8px) rotate(-.5deg)}}
@keyframes celebrate{0%,100%{transform:translateX(-50%) translateY(0)}40%{transform:translateX(-50%) translateY(-13px) rotate(-1.2deg)}}
@keyframes shake{0%,100%{transform:translateX(-50%)}25%{transform:translateX(-52.5%)}75%{transform:translateX(-47.5%)}}
@keyframes glowpulse{0%,100%{opacity:.35}50%{opacity:.95}}
@keyframes lineslide{from{background-position:0 0}to{background-position:200% 0}}
.avatar-ring{position:absolute;inset:0;border-radius:18px;border:2px solid transparent;z-index:5;pointer-events:none}
.avatar-wrap.typing .avatar-ring,.avatar-wrap.thinking .avatar-ring,.avatar-wrap.talking .avatar-ring{border-top-color:var(--acc);border-right-color:var(--acc);animation:ringpulse 1.1s ease-in-out infinite}
.avatar-wrap.done .avatar-ring{border-color:var(--ok);box-shadow:inset 0 0 26px #2fbf7133}
.avatar-wrap.error .avatar-ring{border-color:var(--err)}
@keyframes ringpulse{0%,100%{opacity:.45}50%{opacity:1}}
.avatar-badge{position:absolute;right:8px;bottom:8px;width:30px;height:30px;border-radius:50%;background:var(--panel);border:2px solid var(--line);display:none;align-items:center;justify-content:center;font-size:16px;font-weight:800;z-index:7}
.avatar-wrap.done .avatar-badge{display:flex;color:var(--ok);border-color:var(--ok)}
.avatar-wrap.error .avatar-badge{display:flex;color:var(--err);border-color:var(--err)}
@media(prefers-reduced-motion:reduce){.avatar-wrap *{animation:none!important}}
.channels{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}@media(max-width:860px){.channels{grid-template-columns:1fr}}
.chan{background:#0f1117;border:1.5px solid var(--line);border-radius:14px;padding:16px}
.chan.selected{border-color:var(--acc);background:var(--acc-soft)}
.chan h4{margin:0 0 4px;font-size:16px}
.chan .meta{font-size:12.5px;color:var(--mut);line-height:1.65}
.chan .row{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.chan button{padding:8px 13px;font-size:13px;border-radius:9px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:700;border:1px solid var(--line);color:var(--mut)}
.pill.ok{color:var(--ok);border-color:var(--ok)}
.pill.warn{color:#ffb020;border-color:#ffb020}
.outrow{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:11px 0;border-bottom:1px solid var(--line)}
.outrow:last-child{border-bottom:0}

h1{font-size:30px;letter-spacing:-.02em;margin:0;font-weight:750}
h1 span{color:var(--acc)}
.owner{color:var(--mut);margin:5px 0 0;font-size:14px}
#avatarStatus{margin:8px 0 0;font-size:14px;font-weight:600;color:var(--txt)}
#avatarStatus small{color:var(--mut);font-weight:400}
.sub{color:var(--mut);margin:0 0 22px;font-size:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:24px;margin-bottom:16px;box-shadow:0 10px 34px #00000038}
.card h3{margin:0 0 6px;font-size:17px;letter-spacing:-.01em}
.step-tag{font-size:11px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--acc)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:720px){.grid{grid-template-columns:1fr}}
label{display:block;font-size:13px;color:var(--mut);margin:0 0 6px}
input,select,textarea{width:100%;padding:12px 13px;border-radius:11px;border:1px solid var(--line);background:#0f1117;color:var(--txt);font-size:15px;outline:none;transition:border-color .15s}
input:focus,select:focus,textarea:focus{border-color:var(--acc)}
textarea{min-height:90px;resize:vertical}
.full{grid-column:1/-1}
button{background:var(--acc);color:#fff;border:0;padding:14px 30px;border-radius:12px;font-size:16px;font-weight:700;cursor:pointer;transition:filter .15s,transform .1s}
button:hover{filter:brightness(1.12)}button:active{transform:scale(.985)}
button:disabled{opacity:.45;cursor:wait}
button.alt{background:var(--panel2);border:1px solid var(--line);color:var(--txt);padding:11px 18px;font-size:14px}
button.danger{background:transparent;border:1px solid var(--err);color:#ff8589;padding:11px 18px;font-size:14px}
.linkbtn{background:none;border:0;color:var(--mut);font-size:13px;padding:6px 2px;font-weight:500;text-decoration:underline}
#log{background:#0a0b0f;border:1px solid var(--line);border-radius:12px;padding:14px;height:190px;overflow:auto;font-family:Consolas,monospace;font-size:12.5px;white-space:pre-wrap;display:none;color:#c9cedb}
a.dl{display:inline-block;margin:6px 8px 0 0;padding:9px 14px;background:var(--panel2);border:1px solid var(--line);border-radius:10px;color:#fff;text-decoration:none;font-size:14px}
video{width:100%;border-radius:14px;margin-top:12px;background:#000}
.thumbs img{width:31.5%;border-radius:10px;margin-right:1%}
small{color:var(--mut);line-height:1.55}
#barwrap{display:none;background:#0f1117;border:1px solid var(--line);border-radius:999px;height:12px;overflow:hidden;margin:0 0 12px}
#bar{height:100%;width:2%;background:var(--acc);transition:width .5s ease}
#status{display:none;margin:0 0 10px;font-weight:650}
.presets{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}@media(max-width:860px){.presets{grid-template-columns:1fr 1fr}}@media(max-width:540px){.presets{grid-template-columns:1fr}}
.preset{display:block;background:#0f1117;border:1.5px solid var(--line);border-radius:14px;padding:14px 16px;cursor:pointer;color:var(--txt);margin:0;transition:border-color .15s,background .15s}
.preset:hover{border-color:#3a4157}
.preset input{position:absolute;opacity:0;pointer-events:none}
.preset b{font-size:15px;display:block}
.preset small{display:block;margin-top:4px;line-height:1.45;font-size:12.5px}
.preset:has(input:checked){border-color:var(--acc);background:var(--acc-soft)}
.effects{display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:18px;padding-top:16px;border-top:1px solid var(--line)}
.effects .fx-title{width:100%;font-size:11px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--mut)}
.check{display:flex;gap:9px;align-items:center;color:var(--txt);font-size:14px;margin:0;cursor:pointer}
.check input{appearance:none;width:40px;height:22px;border-radius:999px;background:#2a2f3e;border:1px solid var(--line);position:relative;cursor:pointer;transition:background .18s;flex:none;padding:0}
.check input::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#c9cedb;transition:left .18s,background .18s}
.check input:checked{background:var(--acc)}
.check input:checked::after{left:20px;background:#fff}
.ffmpegwarn{display:block;background:#2a1214;border:1.5px solid var(--err);border-radius:14px;padding:16px 18px;margin:0 0 16px;color:#ffd7d8;font-weight:600}
.warnbox{display:none;background:#2a1214;border:1px solid #7a2b2e;border-radius:12px;padding:12px 16px;margin-top:14px;color:#ffd7d8;font-size:14px}
details.card{padding:0}details.card>summary{cursor:pointer;font-weight:650;padding:20px 24px;list-style:none}
details.card>summary::-webkit-details-marker{display:none}
details.card>.inner{padding:0 24px 24px}
#vodrop{border:1.5px dashed #343b4f;border-radius:14px;padding:22px;text-align:center;background:#0f1117}
@media(max-width:600px){.avatar-wrap{width:196px;height:154px}.avatar-stage{width:184px}h1{font-size:23px}.wrap{padding:22px 14px 50px}}
</style></head><body><div class="wrap">
<header class="hero">
<div class="avatar-wrap idle" id="avatarWrap">
<div class="avatar-stage">
<img class="avatar" src="/assets/avatar-working.png" alt="Abid laptop par video bana raha hai">
<div class="eyelid left"></div><div class="eyelid right"></div>
<div class="mouth"></div>
<div class="sound-bars"><i></i><i></i><i></i><i></i><i></i></div>
<div class="thought"><i></i><i></i><i></i></div>
<div class="screen-glow"></div>
<div class="timeline-lines"><i></i><i></i><i></i></div>
<div class="playhead"></div>
</div>
<div class="confetti"><i style="left:8%;background:#7c5cff;animation-delay:0s"></i><i style="left:18%;background:#22d3ee;animation-delay:0.25s"></i><i style="left:28%;background:#f472b6;animation-delay:0.1s"></i><i style="left:38%;background:#2fbf71;animation-delay:0.4s"></i><i style="left:48%;background:#ffb020;animation-delay:0.05s"></i><i style="left:58%;background:#7c5cff;animation-delay:0.3s"></i><i style="left:66%;background:#22d3ee;animation-delay:0.15s"></i><i style="left:74%;background:#f472b6;animation-delay:0.45s"></i><i style="left:82%;background:#2fbf71;animation-delay:0.2s"></i><i style="left:90%;background:#ffb020;animation-delay:0.35s"></i><i style="left:14%;background:#f472b6;animation-delay:0.55s"></i><i style="left:70%;background:#7c5cff;animation-delay:0.6s"></i></div>
<div class="avatar-ring"></div>
<div class="avatar-badge" id="avatarBadge">✓</div>
</div>
<div>
<h1>Abid Grow More <span>CineForge</span></h1>
<p class="owner">Universal HD Video Maker · <b id="ver">v__VERSION__</b> · aap ke apne laptop par, free resources se</p>
<p id="avatarStatus">Tayyar hoon <small>— script aur voiceover dein, video main bana dunga</small></p>
</div>
</header>
__FFMPEG_WARNING__

<div class="card">
<div class="step-tag">Mere Channels</div><h3>3 Channel Setup</h3>
<p><small>Har channel ki apni style, voice, language aur schedule save kar lein — phir video banatay waqt sirf channel chunein, baaki sab khud lag jayega. YouTube connect karne se render ke baad video khud upload (aur schedule) ho sakti hai. <b>Max 3 channels.</b></small></p>
<div class="channels" id="channelCards"><small>Channels load ho rahe hain…</small></div>
<details style="margin-top:16px" id="channelFormBox"><summary style="cursor:pointer;font-weight:700" id="channelFormTitle">+ Naya channel add karein</summary>
<div class="grid" style="margin-top:12px">
<input type="hidden" id="ch-id">
<div><label>Channel naam</label><input id="ch-name" maxlength="60" placeholder="e.g. Bible Undefeated"></div>
<div><label>Niche</label><input id="ch-niche" maxlength="80" placeholder="e.g. bible, politics, documentary"></div>
<div><label>Editing style</label><select id="ch-preset">
<option value="auto">Auto</option><option value="bible">Bible / Faith</option>
<option value="politics">News / Politics</option><option value="warning">Warning Listicle</option>
<option value="documentary">Documentary / History</option><option value="finance">Finance / Business</option>
<option value="health">Health</option><option value="story">Story / Motivation</option>
<option value="general">General</option><option value="whiteboard">Handwritten Whiteboard</option>
<option value="stick">Stick Figure Story</option></select></div>
<div><label>Language</label><select id="ch-language"><option value="en">English</option><option value="es">Spanish (Español)</option><option value="de">German (Deutsch)</option></select></div>
<div><label>Voice</label><select id="ch-voice"><option value="male">Male</option><option value="female">Female</option></select></div>
<div><label>Rozana schedule time (khaali = schedule nahi)</label><input id="ch-schedule" type="time"></div>
<div><label>YouTube privacy</label><select id="ch-privacy">
<option value="private" selected>Private (sirf main dekh sakoon — pehle check, phir public)</option>
<option value="unlisted">Unlisted (link walay dekh sakein)</option>
<option value="public">Public (sab ke liye)</option></select></div>
<label class="check" style="align-self:end"><input type="checkbox" id="ch-auto"> Render ke baad YouTube par khud upload karein</label>
</div>
<p style="display:flex;gap:10px;flex-wrap:wrap"><button class="alt" onclick="saveChannel()">Channel Save Karein</button>
<button class="linkbtn" onclick="resetChannelForm()">Form saaf karein</button></p>
<p id="chmsg"><small></small></p>
</details></div>

<div class="card">
<div class="step-tag">Step 1</div><h3>Script dein</h3>
<p><small>Pictures team ne <b>nahi</b> deni — visuals, characters, charts, captions aur thumbnail tool khud banayega. Aap bas script, voiceover aur style dein.</small></p>
<div class="grid">
<div class="full"><label>Channel chunein (style, voice, language aur schedule khud lag jayega)</label>
<select id="channelSelect" onchange="channelSelected()"><option value="">— koi channel nahi (manual settings) —</option></select>
<small id="channelHint" style="display:block;margin-top:6px"></small></div>
<div class="full"><label>Video title (khaali chhorein to script se khud ban jayega)</label><input id="topic" placeholder="e.g. 98-1 Senate Vote Shocks Washington" oninput="thumbSuggest()"></div>
<div class="full"><label>Script paste karein — ya .txt file select karein</label><textarea id="script" style="min-height:170px" placeholder="Yahan poori script paste karein…"></textarea>
<input type="file" id="scriptfile" accept=".txt,text/plain" onchange="scriptFileChosen(this)" style="margin-top:8px"></div>
</div></div>

<div class="card">
<div class="step-tag">Step 2</div><h3>Voiceover dein</h3>
<div id="vodrop" style="border:2px dashed var(--line);border-radius:14px;padding:20px;text-align:center">
<p style="margin:4px 0"><b>Voiceover audio yahan drag-drop karein</b> ya file select karein (mp3 / wav / m4a)</p>
<input type="file" id="voiceover" accept="audio/*,.mp3,.wav,.m4a,.ogg" onchange="voiceChosen(this)">
<p><small id="voname">Audio na dein to tool khud voiceover bana dega (neeche language/voice chunein).</small></p>
<audio id="vopreview" controls style="display:none;width:100%;margin-top:8px"></audio>
<p style="margin:14px 0 4px"><button class="alt" id="pinkioBtn" onclick="pinkioAttachManual()">🎙️ Pinkio se latest voiceover uthao</button></p>
<p style="margin:4px 0"><small id="pinkioStatus">Pinkio se voiceover export karein — yahan se latest file khud uth jayegi. Folder Settings mein set karein (Pinkio Auto-Import).</small></p>
</div>
<div class="grid" style="margin-top:12px">
<div><label>Language (auto voiceover ke liye)</label><select id="language"><option value="en">English</option><option value="es">Spanish (Español)</option><option value="de">German (Deutsch)</option></select></div>
<div><label>Auto voice</label><select id="voice"><option value="male">Male</option><option value="female">Female</option></select></div>
</div></div>

<div class="card"><div class="step-tag">Step 3</div><h3>Editing style chunein</h3>
<div class="presets">
<label class="preset"><input type="radio" name="preset" value="auto" checked onchange="presetChanged()"><b>Auto</b><small>Script se khud samjhe — har qisam ki video ke liye. Yehi rakhein, tool style khud choose karega.</small></label>
<label class="preset"><input type="radio" name="preset" value="politics" onchange="presetChanged()"><b>News / Politics</b><small>Newspaper slides, highlighter, seat charts, map, asal pictures.</small></label>
<label class="preset"><input type="radio" name="preset" value="bible" onchange="presetChanged()"><b>Bible / Faith</b><small>Illustrated panels, characters, bara text, scripture reference.</small></label>
<label class="preset"><input type="radio" name="preset" value="warning" onchange="presetChanged()"><b>Warning Listicle</b><small>Laal robe character, NEVER thumbnail, numbered warnings.</small></label>
<label class="preset"><input type="radio" name="preset" value="documentary" onchange="presetChanged()"><b>Documentary / History</b><small>Cinematic full-screen pictures, serif headlines, timeline.</small></label>
<label class="preset"><input type="radio" name="preset" value="finance" onchange="presetChanged()"><b>Finance / Business</b><small>Charts, counters, money visuals, saaf explainer style.</small></label>
<label class="preset"><input type="radio" name="preset" value="health" onchange="presetChanged()"><b>Health</b><small>Fresh teal style, wellness pictures, practical points.</small></label>
<label class="preset"><input type="radio" name="preset" value="story" onchange="presetChanged()"><b>Story / Motivation</b><small>Emotional cinematic scenes, particles, kahani wala andaaz.</small></label>
<label class="preset"><input type="radio" name="preset" value="general" onchange="presetChanged()"><b>General</b><small>Har niche ke liye motion graphics + asal pictures.</small></label>
<label class="preset"><input type="radio" name="preset" value="whiteboard" onchange="presetChanged()"><b>Handwritten Whiteboard</b><small>Board par haath se likhta text, sketch icons, marker underline — faith channels jaisa.</small></label>
<label class="preset"><input type="radio" name="preset" value="stick" onchange="presetChanged()"><b>Stick Figure Story</b><small>Stick figure acting karega — chale, bhaage, dua kare, gire, jeete. Kahani wali videos ke liye.</small></label>
</div>
<div class="warnbox" id="factwarn"><b>FACT-CHECK LAZMI HAI:</b> Politics preset mein tool script aur charts bana dega, lekin har number, date aur khabar publish karne se pehle apne verified source se check karein. Ghalat khabar channel ko nuqsan de sakti hai. Output mein <b>sources.txt</b> checklist milegi.</div>
<div class="effects"><span class="fx-title">Effects</span>
<label class="check"><input type="checkbox" id="infographics" checked> Infographics</label>
<label class="check"><input type="checkbox" id="motion_graphics" checked> Motion graphics</label>
<label class="check"><input type="checkbox" id="sfx" checked> SFX</label>
<label class="check"><input type="checkbox" id="vfx" checked> VFX</label>
<label class="check"><input type="checkbox" id="transitions" checked> Transitions</label>
<label class="check"><input type="checkbox" id="burn" checked> Captions</label>
<label class="check"><input type="checkbox" id="background_music"> Music</label>
<label class="check"><input type="checkbox" id="end_card" checked> End card</label>
</div>
<p style="margin:20px 0 4px;display:flex;gap:12px;align-items:center;flex-wrap:wrap">
<button id="go" onclick="generate()" style="font-size:18px;padding:16px 44px">Video Banao</button>
<button id="cancel" class="danger" onclick="cancelJob()" style="display:none">Cancel</button>
<button class="linkbtn" onclick="demo()">Pehli dafa? 1-minute demo test</button></p>
<p style="margin:8px 0 0"><label class="check"><input type="checkbox" id="autoUpload"> Render ke baad select kiye hue channel par YouTube upload bhi karein</label>
<small id="uploadHint" style="display:block;margin-top:6px"></small></p>
<details style="margin-top:16px"><summary style="cursor:pointer;font-weight:700">Advanced options</summary>
<div class="grid" style="margin-top:12px">
<div class="full"><label>Thumbnail text (3–5 words) — khaali chhorein to tool khud bana dega</label><input id="thumb_text" maxlength="60" placeholder="e.g. NEVER DO THIS!"><small id="thumbsug" style="display:block;margin-top:6px"></small></div>
<div><label>Niche</label><input id="niche" placeholder="e.g. documentary, history, tech, health"></div>
<div><label>Channel name (output folder)</label><input id="channel" placeholder="e.g. Ocean Facts EN"></div>
<div><label>Target length (sirf auto-script ke liye)</label><select id="minutes"><option>8</option><option selected>10</option><option>15</option><option>20</option><option>25</option></select></div>
<div><label>Style color</label><input id="color" type="color" value="#7c3aed"></div>
<div class="full"><label>Reference images (bilkul optional — na dein to tool apne visuals use karega)</label><input id="refs" type="file" accept="image/*" multiple></div>
<label class="check"><input type="checkbox" id="watermark"> Thumbnail par mera avatar/logo watermark lagayein</label>
<label class="check"><input type="checkbox" id="nvenc"> Nvidia GPU render (NVENC) — fail ho to CPU par auto-switch</label>
<div><label>Scene pictures kahan se aayein?</label><select id="picture_source">
<option value="auto" selected>Auto — Flow folder / stock (Pexels/Pixabay) / free photos / Gemini AI picture / panel</option>
<option value="ai">AI pictures (free, bina key — thoda waqt lagega)</option>
<option value="pexels">Stock photos — Pexels ya Pixabay (free key chahiye)</option>
<option value="panels">Sirf illustrated panels (sab se tez, offline)</option>
</select></div>
<div><label>SFX volume</label><input id="sfx_volume" type="range" min="0" max="100" value="35"></div>
<div class="full" style="border-top:1px solid var(--line);padding-top:16px">
<label><b>Sample video se style seekho</b> — 30 second se 1 minute ki sample video dein, tool usi type ki videos banana seekh lega (pacing, rang, captions, transitions)</label>
<div class="grid">
<div><input id="samplefile" type="file" accept="video/mp4,video/quicktime,.mp4,.mov"></div>
<div><input id="samplename" placeholder="Style ka naam, masalan: Mera Faith Style"></div>
</div>
<p><button class="alt" onclick="learnStyle()">Style Seekho</button> <small id="learnmsg"></small></p>
<label>Mera seekha hua style use karein (khaali rakhein to upar wala style chalega)</label>
<select id="customstyle"><option value="">— koi custom style nahi —</option></select>
<p><button class="linkbtn" onclick="deleteStyle()">Select kiya hua custom style delete karein</button></p>
</div>
</div></details>
</div>

<details class="card"><summary>Settings — Free API Keys + Pinkio (optional)</summary><div class="inner">
<p><small>Tool bina key ke bhi poora chalta hai. AI brain (script samajhna + scene plan + title se poori script) ke liye <b>Gemini free key</b> sab se behtar hai. Asal stock pictures ke liye <b>Pixabay free key</b> lagayein (Pexels ne nayi keys rok di hain, Pixabay free hai). <b>Gemini key</b> se AI pictures bhi banti hain — Google Flow ka API nahi hai, lekin Flow se banayi images tool ke <b>uploads/flow</b> folder mein daal dein to tool scene order mein khud use kar lega. Bina key ke bhi asal photos free sources (Wikimedia/Openverse) se aati hain aur rule engine script samajhta hai. Apni <b>free</b> key yahan ek dafa paste kar dein — key sirf aap ke laptop ki <b>.env</b> file mein save hogi, kahin bheji nahi jati, aur dobara screen par show bhi nahi hoti.<br>
Free key yahan se milegi: <a href="https://aistudio.google.com/apikey" target="_blank" style="color:#c4b5fd">Google Gemini</a> ·
<a href="https://console.groq.com/keys" target="_blank" style="color:#c4b5fd">Groq</a> ·
<a href="https://pixabay.com/api/docs/" target="_blank" style="color:#c4b5fd">Pixabay (stock photos)</a> ·
<a href="https://www.pexels.com/api/" target="_blank" style="color:#c4b5fd">Pexels</a></small></p>
<div class="grid">
<div><label>Gemini API key <span id="st-gemini"></span></label><input id="key-gemini" type="password" placeholder="AIza…"></div>
<div><label>Groq API key <span id="st-groq"></span></label><input id="key-groq" type="password" placeholder="gsk_…"></div>
<div><label>Pexels API key <span id="st-pexels"></span></label><input id="key-pexels" type="password" placeholder="Pexels key"></div>
<div><label>Pixabay API key <span id="st-pixabay"></span></label><input id="key-pixabay" type="password" placeholder="Pixabay key"></div>
<div class="full" style="border-top:1px solid var(--line);padding-top:16px">
<label><b>YouTube Auto-Upload</b> <span id="st-youtube"></span></label>
<small style="display:block;margin-bottom:10px">Apna Google Cloud OAuth <b>Client ID</b> aur <b>Client Secret</b> yahan daalein — ye sirf aap ke laptop ki local .env file mein save hotay hain, screen par dobara show nahi hotay. Banane ka poora tareeqa: tool ke folder mein <b>docs/YOUTUBE-SETUP-Roman-Urdu.md</b> guide parhein (10 minute, bilkul free). Phir upar channel card par <b>Connect YouTube</b> dabakar apne channel se login karein.</small>
<div class="grid">
<div><label>Google OAuth Client ID</label><input id="key-yt-id" type="password" placeholder="xxxx.apps.googleusercontent.com" autocomplete="off"></div>
<div><label>Google OAuth Client Secret</label><input id="key-yt-secret" type="password" placeholder="GOCSPX-…" autocomplete="off"></div>
</div></div>
<div class="full" style="border-top:1px solid var(--line);padding-top:16px">
<label><b>Pinkio Auto-Import</b> <span id="st-pinkio"></span></label>
<small style="display:block;margin-bottom:10px">Pinkio mein jo <b>export folder</b> set hai, usi ka path yahan daal dein. Tool koi login/API nahi use karta — sirf is folder ko dekhta hai. Auto-import on ho to Pinkio se naya voiceover export hotay hi woh Step 2 mein <b>khud attach</b> ho jayega, aur audio ke saath <b>usi naam ki .txt</b> file ho (masalan <b>video1.mp3</b> + <b>video1.txt</b>) to script bhi khud bhar jayega. Path sirf aap ke laptop ki local .env file mein save hota hai.</small>
<div class="grid">
<div><label>Pinkio export folder ka path</label><input id="pinkio-folder" placeholder="C:\Users\AapKaNaam\Documents\Pinkio Exports" autocomplete="off"></div>
<label class="check" style="align-self:end"><input type="checkbox" id="pinkio-auto"> Naya Pinkio voiceover aate hi khud attach karein (auto-import)</label>
</div>
<p style="margin:12px 0 0"><button class="alt" onclick="savePinkio()">Pinkio Settings Save Karein</button></p>
<p id="pinkiomsg" style="margin:8px 0 0"><small></small></p>
</div>
<div style="align-self:end"><button class="alt" onclick="saveKeys()">Keys Save Karein</button></div>
</div><p id="keymsg"><small></small></p></div></details>

<details class="card"><summary>Update — poori zip dobara nahi</summary><div class="inner">
<p><small>Abhi aap ka version: <b id="ver2">v__VERSION__</b>. Naya version aaye to tool GitHub se khud bata dega aur ek click mein update ho jayega — poori zip dobara download/extract nahi karni. Muse kabhi chhoti update file bheje to woh bhi neeche se lag sakti hai. <b>Aap ki videos, API keys aur avatar mehfooz rahenge.</b></small></p>
<div class="grid">
<div><label>GitHub repo (public) — format: username/repo</label><input id="ghrepo" value="craftpro185-coder/abid-grow-more-cineforge" placeholder="username/repo"></div>
<div style="align-self:end"><button class="alt" onclick="saveRepo()">Repo Save Karein</button>
<button class="alt" onclick="checkUpdate(true)">Update check karein</button></div>
</div>
<p id="ghmsg"><small>Tool khulte hi GitHub repo se khud update check kar lega aur sirf batayega — code tabhi badlega jab aap khud "Update karein" dabayenge. Repo pehle se set hai, aap ko kuch type nahi karna. Koi GitHub password/token kabhi nahi manga jayega.</small></p>
<p id="ghbtn" style="display:none"><button onclick="githubUpdate()">Update karein</button></p>
<hr style="border-color:var(--line)">
<p><small><b>Manual tareeqa (fallback):</b> Muse ki bheji hui chhoti update file yahan se bhi laga sakte hain.</small></p>
<div class="grid">
<div><label>Update file (.zip) select karein</label><input id="updfile" type="file" accept=".zip"></div>
<div style="align-self:end"><button class="alt" onclick="applyUpdate()">Update file lagayein</button></div>
</div><p id="updmsg"><small></small></p></div></details>

<details class="card"><summary>Team — Batch Queue (multi-channel)</summary><div class="inner">
<p><small>CSV paste karein — har row ek video, ek ke baad ek render hogi, output har channel ke alag folder mein. 3-step batch: columns script_file,voiceover_file,preset,title — files tool ke folder ya uploads folder mein rakhein. Purane columns (topic,language,voice,length,channel) bhi chalte hain.</small></p>
<textarea id="csv" placeholder="topic,language,voice,length,channel&#10;Ocean Mysteries,en,male,10,Ocean Facts EN&#10;Misterios del océano,es,female,8,Ocean Facts ES"></textarea>
<p><button class="alt" onclick="batch()">Batch Start Karein</button></p></div></details>

<details class="card"><summary>Tayyar Videos — YouTube par upload karein</summary><div class="inner">
<p><small>Video select karein, upar Step 1 mein channel chunein, phir Upload dabayein. Title, description, tags aur thumbnail khud lag jayenge; channel ka schedule/privacy use hoga.</small></p>
<div id="outputsList"><small>Videos load ho rahi hain…</small></div>
<p><button class="linkbtn" onclick="loadOutputs()">List refresh karein</button></p>
</div></details>

<p id="status"></p><div id="barwrap"><div id="bar"></div></div><div id="log"></div><div id="result"></div>
</div>
<script>
const $=id=>document.getElementById(id);
function esc(t){return String(t==null?'':t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function selectedPreset(){return document.querySelector('input[name=preset]:checked').value;}
function presetChanged(){const p=selectedPreset();$('factwarn').style.display=p==='politics'?'block':'none';$('burn').checked=(p!=='politics');thumbSuggest();}

let currentJob=null,lastAvatarText='',talkTimer=null,queueLabel='';
function setAvatar(state,text,sub){
  if(state==='working')state='typing';
  const w=$('avatarWrap');
  const changed=text!==lastAvatarText;lastAvatarText=text;
  w.className='avatar-wrap '+state;
  $('avatarBadge').textContent=state==='done'?'✓':state==='error'?'!':'';
  $('avatarStatus').innerHTML=esc(text)+(sub?' <small>— '+esc(sub)+'</small>':'');
  // Status badlay to avatar bolta hai: munh hiltay hai + sound bars
  if(changed&&state!=='done'&&state!=='error'&&state!=='talking'){
    w.classList.add('talking-now');clearTimeout(talkTimer);
    talkTimer=setTimeout(()=>w.classList.remove('talking-now'),1900);
  }
}
function avatarFromLog(lines,pct){
  const last=lines[lines.length-1]||'';
  let m=last.match(/YouTube upload (\d+)%/);
  if(m)return setAvatar('typing','YouTube par upload kar raha hoon',m[1]+'% ho gaya');
  if(/YouTube upload shuru/.test(last))return setAvatar('talking','YouTube upload shuru kar raha hoon','title, thumbnail aur tags lag rahe hain');
  m=last.match(/Scene (\d+)\/(\d+) picture/);
  if(m)return setAvatar('typing','Scene '+m[1]+'/'+m[2]+' ki picture bana raha hoon','asal picture har scene ke liye');
  m=last.match(/Scene (\d+)\/(\d+) render/);
  if(m)return setAvatar('typing','Video render ho rahi hai '+pct+'%','scene '+m[1]+'/'+m[2]);
  if(/AI brain|scene plan|script use ho|scenes\./.test(last))return setAvatar('thinking','Script samajh raha hoon','scenes aur headlines soch raha hoon');
  if(/Voiceover|voiceover/.test(last))return setAvatar('talking','Voiceover tayyar kar raha hoon','awaaz video ke saath set ho rahi hai');
  if(/animated scene frames|scene cards/.test(last))return setAvatar('typing','Motion graphics bana raha hoon','infographics aur animation');
  if(/Captions|thumbnails/.test(last))return setAvatar('typing','Captions aur thumbnail bana raha hoon','aakhri cheezein');
  if(/transitions|SFX/.test(last))return setAvatar('typing','Transitions aur SFX laga raha hoon','smooth editing');
  setAvatar('typing','Kaam kar raha hoon',pct+'% mukammal');
}
async function cancelJob(){
  if(!currentJob)return;
  await fetch('/api/job/'+currentJob+'/cancel',{method:'POST'});
  setAvatar('idle','Cancel kar raha hoon','ek lamha');
}
let thumbTimer=null;
function thumbSuggest(){clearTimeout(thumbTimer);thumbTimer=setTimeout(async()=>{const t=$('topic').value.trim();if(!t){$('thumbsug').textContent='';return;}try{const r=await fetch('/api/thumb-suggestion?preset='+selectedPreset()+'&topic='+encodeURIComponent(t));const j=await r.json();if(j.suggestion)$('thumbsug').innerHTML='💡 Auto suggestion: <b>'+j.suggestion+'</b> — pasand ho to khaali chhor dein, tool yehi lagayega. Apna text likhna ho to sirf 3–5 bare alfaaz likhein, poora title nahi.';}catch(e){}},450);}
function showLog(lines){const el=$('log');el.style.display='block';el.textContent=lines.join('\n');el.scrollTop=el.scrollHeight;
  $('status').style.display='block';$('barwrap').style.display='block';
  let pct=5;const m=lines.join('\n').match(/Scene (\d+)\/(\d+) render/g);
  if(m){const last=m[m.length-1].match(/Scene (\d+)\/(\d+)/);pct=25+Math.round(70*last[1]/last[2]);}
  if(lines.some(l=>l.includes('Done!')))pct=100;
  $('bar').style.width=pct+'%';$('status').textContent=(queueLabel?queueLabel+' • ':'')+'Kaam ho raha hai — '+pct+'%';avatarFromLog(lines,pct);}
async function poll(job){
  while(true){
    const r=await fetch('/api/job/'+job);const j=await r.json();if(j.queue_label)queueLabel=j.queue_label;showLog(j.log);
    if(j.status==='done'){const up=j.result&&j.result.upload_only;setAvatar('done',up?'YouTube upload ho gaya':'Video tayyar hai',up?'link neeche hai':'neeche dekh lein aur download karein');$('cancel').style.display='none';$('status').textContent=(j.queue_label?j.queue_label+' • ':'')+'Mukammal.';$('bar').style.width='100%';renderResult(j.result);$('go').disabled=false;loadChannels();loadOutputs();return;}
    if(j.status==='error'){setAvatar('error','Kuch ruk gaya hai','error neeche likha hai, screenshot bhej dein');$('cancel').style.display='none';$('status').textContent='Error: '+j.error;showLog(j.log.concat(['❌ '+j.error]));$('go').disabled=false;return;}
    await new Promise(s=>setTimeout(s,1500));
  }
}
function rel(p){const i=p.replace(/\\/g,'/').indexOf('/outputs/');return i>=0?'/outputs/'+p.replace(/\\/g,'/').slice(i+9):'#';}
function youtubeLine(r){
  if(!r.youtube)return '';
  if(r.youtube.error)return '<p><small>⚠️ YouTube upload nahi hua: '+esc(r.youtube.error)+' Video laptop par mehfooz hai — neeche Upload button se dobara try karein.</small></p>';
  return '<p>▶️ <a href="'+esc(r.youtube.url)+'" target="_blank" style="color:#c4b5fd"><b>YouTube par dekhein: '+esc(r.youtube.url)+'</b></a> <small>('
    +esc(r.youtube.privacy)+(r.youtube.publish_at?', schedule: '+esc(r.youtube.publish_at):'')
    +(r.youtube.thumbnail_ok?', thumbnail lag gaya':', thumbnail Studio se laga lein')+')</small></p>';
}
function renderResult(res){
  if(res.upload_only){$('result').innerHTML='<div class="card"><h3 style="margin-top:0">✅ YouTube Upload Mukammal!</h3><p><b>'+esc(res.title)+'</b></p>'+youtubeLine(res)+'</div>';return;}
  const items=res.batch||[res];let h='<div class="card"><h3 style="margin-top:0">✅ Tayyar!</h3>';
  for(const r of items){
    h+='<p><b>'+r.duration_seconds+'s</b> • '+r.scenes+' scenes • voice: '+r.voiceover+'<br><small>'+r.out_dir+'</small></p>';
    h+='<video controls src="'+rel(r.video)+'"></video><div class="thumbs">';
    for(const t of r.thumbnails)h+='<img src="'+rel(t)+'">';
    h+='</div><a class="dl" href="'+rel(r.video)+'" download>⬇ Video MP4</a>';
    r.thumbnails.forEach((t,i)=>h+='<a class="dl" href="'+rel(t)+'" download>⬇ Thumbnail '+(i+1)+'</a>');
    h+='<a class="dl" href="'+rel(r.srt)+'" download>⬇ Captions SRT</a><a class="dl" href="'+rel(r.script)+'" download>⬇ Script</a>';
    h+=youtubeLine(r);
    h+='<p><button class="alt" data-video="'+esc(rel(r.video).slice(9))+'" data-title="'+esc($('topic').value||'')+'" onclick="manualUpload(this)">▶️ YouTube par Upload karein</button> <small>upar Step 1 mein select kiye hue channel par</small></p>';
    if(r.extras)for(const k in r.extras)h+='<a class="dl" href="'+rel(r.extras[k])+'" download>⬇ '+k+'.txt</a>';
  }
  $('result').innerHTML=h+'</div>';
}
async function readRefs(){
  const files=[...$('refs').files].slice(0,12);const out=[];
  for(const f of files){
    const data=await new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});
    out.push({name:f.name,data});
  }
  return out;
}
function scriptFileChosen(input){const f=input.files[0];if(!f)return;const r=new FileReader();r.onload=()=>{$('script').value=r.result;if(!$('topic').value.trim()){const first=String(r.result).split(/[.!?\n]/)[0].trim();if(first)$('topic').value=first.slice(0,80);}thumbSuggest();};r.readAsText(f);}

// ---------------------------------------------------------- Pinkio auto-import
let pinkioToken=null,pinkioAttachedId=null,pinkioSeenId=null;
let pinkioBaselineDone=false,pinkioBusy=false,pinkioAuto=false,pinkioConfigured=false;
function pinkioFmtSize(n){if(!n)return '';if(n>=1048576)return (n/1048576).toFixed(1)+' MB';return Math.max(1,Math.round(n/1024))+' KB';}
function pinkioFmtDur(s){if(s==null)return '';const m=Math.floor(s/60),sec=Math.round(s%60);return m>0?(m+' min '+sec+' sec'):(sec+' sec');}
async function attachPinkio(latest,auto){
  if(pinkioBusy)return false;
  pinkioBusy=true;
  try{
    const r=await fetch('/api/pinkio/attach',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(latest?{name:latest.name,file_id:latest.id}:{})});
    const j=await r.json();
    if(!r.ok){$('pinkioStatus').textContent='⚠️ '+j.error;
      if(!auto)alert(j.error);
      return false;}
    pinkioToken=j.token;pinkioAttachedId=j.file_id;pinkioSeenId=j.file_id;pinkioBaselineDone=true;
    $('voiceover').value='';
    const p=$('vopreview');p.src=j.preview_url;p.style.display='block';
    const meta=[pinkioFmtDur(j.duration_seconds),pinkioFmtSize(j.size)].filter(Boolean).join(' • ');
    $('voname').textContent='🎙️ Pinkio: '+j.name+(meta?' ('+meta+')':'')+' — yehi voiceover video mein chalegi.';
    $('pinkioStatus').textContent='✅ Pinkio voiceover attach ho gaya: '+j.name+(j.script?' • Script bhi "'+j.script_name+'" se bhar gaya hai.':'');
    if(j.script){$('script').value=j.script;
      if(!$('topic').value.trim()){const first=String(j.script).split(/[.!?\n]/)[0].trim();if(first)$('topic').value=first.slice(0,80);}
      thumbSuggest();}
    setAvatar('talking','Pinkio voiceover mil gaya: '+j.name,
      j.script?'script bhi khud bhar gaya hai — ab Video Banao dabayein':'ab style chunein aur Video Banao dabayein');
    return true;
  }catch(e){$('pinkioStatus').textContent='⚠️ Pinkio voiceover nahi uth saka — dobara button dabayein.';return false;}
  finally{pinkioBusy=false;}
}
async function pinkioAttachManual(){
  $('pinkioStatus').textContent='⏳ Pinkio folder check kar raha hoon…';
  try{
    const r=await fetch('/api/pinkio/latest');const j=await r.json();
    pinkioConfigured=!!j.configured;pinkioAuto=!!j.auto_import;
    if(!j.latest){$('pinkioStatus').textContent='⚠️ '+(j.error||'Pinkio folder mein abhi koi mp3/wav/m4a nahi hai — pehle Pinkio se export karein.');
      alert(j.error||'Pinkio folder mein abhi koi voiceover nahi hai. Pehle Pinkio se export karein.');return;}
    await attachPinkio(j.latest,false);
  }catch(e){$('pinkioStatus').textContent='⚠️ Pinkio folder check nahi ho saka.';}
}
async function pinkioPoll(){
  if(!pinkioAuto||pinkioBusy||currentJob)return;
  try{
    const r=await fetch('/api/pinkio/latest');const j=await r.json();
    pinkioConfigured=!!j.configured;
    if(j.error&&!j.folder_exists){$('pinkioStatus').textContent='⚠️ '+j.error;return;}
    if(!j.latest){pinkioBaselineDone=true;pinkioSeenId=null;return;}
    if(!pinkioBaselineDone){
      // Page khulte hi purani file khud attach nahi karni — sirf is ke
      // BAAD aane wali nayi file auto-attach hogi. Purani chahiye to
      // button dabayein.
      pinkioBaselineDone=true;pinkioSeenId=j.latest.id;
      $('pinkioStatus').textContent='👀 Pinkio auto-import ON hai — naya voiceover export hotay hi khud attach ho jayega. (Abhi latest: '+j.latest.name+')';
      return;
    }
    if(j.latest.id===pinkioSeenId||j.latest.id===pinkioAttachedId)return;
    pinkioSeenId=j.latest.id;  // pehle nishan lagao — same file dobara attach na ho
    await attachPinkio(j.latest,true);
  }catch(e){}
}
setInterval(pinkioPoll,8000);
async function savePinkio(){
  const payload={pinkio_folder:$('pinkio-folder').value.trim(),pinkio_auto_import:$('pinkio-auto').checked};
  const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();
  if(!r.ok){$('pinkiomsg').innerHTML='<small>❌ '+esc(j.error)+'</small>';return;}
  pinkioAuto=!!j.pinkio_auto_import;pinkioConfigured=!!j.pinkio_folder;
  pinkioBaselineDone=false;pinkioSeenId=null;
  $('st-pinkio').textContent=j.pinkio_folder?'✅ folder set hai':'';
  $('pinkiomsg').innerHTML='<small>✅ Pinkio settings save ho gayin.'+(pinkioAuto?' Auto-import ON hai — Pinkio se export karein, voiceover khud attach ho jayega.':' Auto-import OFF hai — button se latest voiceover uthayein.')+'</small>';
  $('pinkioStatus').textContent=pinkioAuto?'👀 Pinkio auto-import ON hai — naya voiceover export hotay hi khud attach ho jayega.':'Pinkio folder set hai — "Pinkio se latest voiceover uthao" button dabayein.';
  pinkioPoll();
}

function voiceChosen(input){const f=input.files[0];const p=$('vopreview');if(!f){p.style.display='none';return;}pinkioToken=null;pinkioAttachedId=null;p.src=URL.createObjectURL(f);p.style.display='block';$('voname').textContent='🎙️ '+f.name+' — yehi voiceover video mein chalegi.';}
async function readVoiceover(){const f=$('voiceover').files[0];if(!f)return null;const data=await new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});return {name:f.name,data};}
async function generate(demoMode){
  if(!demoMode&&!$('script').value.trim()&&!$('voiceover').files[0]&&!pinkioToken&&!$('topic').value.trim()){alert('Script paste karein ya voiceover audio select karein — bas yehi chahiye.');return;}
  $('go').disabled=true;$('result').innerHTML='';setAvatar('thinking','Script samajh raha hoon','shuru kar raha hoon');
  const payload={channel_id:$('channelSelect').value,channel_defaults_applied:!!$('channelSelect').value,auto_upload:$('autoUpload').checked,topic:$('topic').value,niche:$('niche').value,channel:$('channel').value||'',
    preset:($('customstyle').value||selectedPreset()),language:$('language').value,voice:$('voice').value,minutes:parseFloat($('minutes').value),
    color:$('color').value,thumb_text:$('thumb_text').value,script:$('script').value,burn_captions:$('burn').checked,
    use_nvenc:$('nvenc').checked,avatar_watermark:$('watermark').checked,
    picture_source:$('picture_source').value,motion_graphics:$('motion_graphics').checked,
    infographics:$('infographics').checked,sfx:$('sfx').checked,vfx:$('vfx').checked,
    transitions:$('transitions').checked,background_music:$('background_music').checked,
    end_card:$('end_card').checked,sfx_volume:$('sfx_volume').value/100,demo:!!demoMode,ref_images_b64:await readRefs(),voiceover_b64:demoMode?null:await readVoiceover(),pinkio_token:demoMode?null:pinkioToken};
  const r=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();if(!r.ok){alert('Error: '+j.error);setAvatar('error','Shuru nahi ho saka',j.error);$('go').disabled=false;return;}currentJob=j.job;$('cancel').style.display='inline-block';poll(j.job);
}
function demo(){generate(true);}
async function loadStyles(){
  try{const r=await fetch('/api/styles');const j=await r.json();
  const sel=$('customstyle');const cur=sel.value;
  sel.innerHTML='<option value="">— koi custom style nahi —</option>';
  for(const st of j.styles){const o=document.createElement('option');
    o.value='custom:'+st.slug;o.textContent='Mera Style: '+st.name+
    (st.scene_seconds?' (scene ~'+st.scene_seconds+'s)':'');sel.appendChild(o);}
  sel.value=cur;}catch(e){}
}
async function learnStyle(){
  const f=$('samplefile').files[0];const name=$('samplename').value.trim();
  if(!f){alert('Pehle sample video select karein (mp4/mov).');return;}
  if(!name){alert('Style ka naam likhein.');return;}
  $('learnmsg').textContent='Style seekh raha hoon, thoda intezaar karein…';
  setAvatar('typing','Sample video ka style seekh raha hoon',name);
  const data=await new Promise(res=>{const r=new FileReader();
    r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});
  const r=await fetch('/api/learn-style',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:name,filename:f.name,data:data})});
  const j=await r.json();
  if(!r.ok){$('learnmsg').textContent='Error: '+j.error;
    setAvatar('error','Style nahi seekh saka',j.error);return;}
  $('learnmsg').textContent='Style seekh liya: scene ~'+j.profile.scene_seconds+
    's, accent '+j.profile.accent+', captions '+j.profile.caption.position;
  setAvatar('done','Style seekh liya','ab is style mein video bana sakta hoon');
  await loadStyles();$('customstyle').value='custom:'+j.profile.slug;
}
async function deleteStyle(){
  const v=$('customstyle').value;
  if(!v){alert('Pehle custom style select karein.');return;}
  const r=await fetch('/api/styles/delete',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({slug:v.slice(7)})});
  if(r.ok){await loadStyles();$('learnmsg').textContent='Custom style delete ho gaya.';}
}
async function loadKeys(){
  const r=await fetch('/api/settings');const j=await r.json();
  for(const k of ['gemini','groq','pexels','pixabay'])
    $('st-'+k).textContent=j[k]?'✅ lagi hui hai':'(nahi lagi)';
  $('st-youtube').textContent=j.youtube_client?'✅ Client ID/Secret lagay hue hain':'(abhi nahi lagay — guide parhein)';
  if(document.activeElement!==$('pinkio-folder'))$('pinkio-folder').value=j.pinkio_folder||'';
  $('pinkio-auto').checked=!!j.pinkio_auto_import;
  $('st-pinkio').textContent=j.pinkio_folder?(j.pinkio_folder_exists?'✅ folder set hai':'⚠️ folder nahi mil raha'):'(folder set nahi)';
  pinkioAuto=!!j.pinkio_auto_import;pinkioConfigured=!!j.pinkio_folder;
  if(pinkioAuto&&pinkioConfigured)pinkioPoll();
}
async function saveKeys(){
  const payload={gemini:$('key-gemini').value,groq:$('key-groq').value,pexels:$('key-pexels').value,pixabay:$('key-pixabay').value,youtube_client_id:$('key-yt-id').value,youtube_client_secret:$('key-yt-secret').value};
  const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();
  $('keymsg').innerHTML='<small>'+(r.ok?'✅ Keys save ho gayin. Ab AI script mode active hai.':'❌ '+j.error)+'</small>';
  if(r.ok){for(const k of ['gemini','groq','pexels','pixabay'])$('key-'+k).value='';$('key-yt-id').value='';$('key-yt-secret').value='';loadKeys();loadChannels();const dz=$('vodrop');if(dz){['dragover','dragenter'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='var(--acc2)';}));['dragleave','drop'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='';}));dz.addEventListener('drop',e=>{const f=e.dataTransfer.files[0];if(f){const dt=new DataTransfer();dt.items.add(f);$('voiceover').files=dt.files;voiceChosen($('voiceover'));}});}
}
}

// ------------------------------------------------------------- 3 channels
let CHANNELS=[],YT_CLIENT=false;
const PRESET_LABELS={auto:'Auto',bible:'Bible / Faith',politics:'News / Politics',warning:'Warning Listicle',documentary:'Documentary / History',finance:'Finance / Business',health:'Health',story:'Story / Motivation',general:'General',whiteboard:'Handwritten Whiteboard',stick:'Stick Figure Story'};
function selectedChannel(){return CHANNELS.find(c=>c.id===$('channelSelect').value)||null;}
async function loadChannels(){
  try{
    const r=await fetch('/api/channels');const j=await r.json();
    CHANNELS=j.channels||[];YT_CLIENT=!!j.youtube_client;
    const sel=$('channelSelect');const cur=sel.value;
    sel.innerHTML='<option value="">— koi channel nahi (manual settings) —</option>';
    for(const c of CHANNELS){const o=document.createElement('option');o.value=c.id;
      o.textContent=c.name+(c.youtube_connected?'  ▶️ YouTube connected':'');sel.appendChild(o);}
    sel.value=CHANNELS.some(c=>c.id===cur)?cur:'';
    renderChannelCards(j.youtube_client);
    channelHint();
  }catch(e){}
}
function renderChannelCards(ytClient){
  const box=$('channelCards');
  if(!CHANNELS.length){box.innerHTML='<small>Abhi koi channel nahi bana. Neeche "+ Naya channel add karein" se pehla channel banayein (max 3).</small>';return;}
  box.innerHTML=CHANNELS.map(c=>{
    const sel=c.id===$('channelSelect').value;
    const yt=c.youtube_connected
      ?'<span class="pill ok">▶️ YouTube: '+esc(c.youtube_title||'connected')+'</span>'
      :'<span class="pill warn">YouTube connect nahi</span>';
    const pending=c.connect_pending&&c.connect_pending.state==='waiting'
      ?'<div class="meta">⏳ Browser mein Google login ka intezaar hai…</div>':'';
    return '<div class="chan'+(sel?' selected':'')+'"><h4>'+esc(c.name)+'</h4>'+yt
      +'<div class="meta" style="margin-top:8px">'
      +esc(PRESET_LABELS[c.preset]||c.preset)+' • '+esc(c.language.toUpperCase())+' • '+esc(c.voice)
      +(c.niche?' • '+esc(c.niche):'')+'<br>'
      +'Privacy: '+esc(c.privacy)+(c.auto_upload?' • Auto-upload ON':'')+'<br>'
      +'Aakhri video: '+(c.last_video?esc(c.last_video)+(c.last_video_at?' <small>('+esc(c.last_video_at)+')</small>':''):'abhi koi nahi')+'<br>'
      +'Next schedule: '+(c.next_schedule?esc(c.next_schedule)+' ('+esc(c.schedule_time)+' rozana)':'schedule set nahi')
      +(c.last_youtube_url?'<br><a href="'+esc(c.last_youtube_url)+'" target="_blank" style="color:#c4b5fd">Aakhri YouTube video</a>':'')
      +'</div>'+pending
      +'<div class="row">'
      +'<button class="alt" onclick="pickChannel(\''+c.id+'\')">'+(sel?'✓ Select hai':'Is channel ke liye video')+'</button>'
      +(c.youtube_connected
        ?'<button class="alt" onclick="disconnectYouTube(\''+c.id+'\')">YouTube Disconnect</button>'
        :'<button onclick="connectYouTube(\''+c.id+'\',this)">▶️ Connect YouTube</button>')
      +'<button class="linkbtn" onclick="editChannel(\''+c.id+'\')">Edit</button>'
      +'<button class="linkbtn" onclick="deleteChannel(\''+c.id+'\')">Delete</button>'
      +'</div><p class="meta" id="ytmsg-'+c.id+'"></p></div>';
  }).join('')
  +(ytClient?'':'<small style="grid-column:1/-1">⚠️ YouTube connect karne se pehle Settings mein Google OAuth Client ID/Secret daalein — guide: <b>docs/YOUTUBE-SETUP-Roman-Urdu.md</b></small>');
}
function channelHint(){
  const c=selectedChannel();
  $('channelHint').textContent=c
    ?('Style: '+(PRESET_LABELS[c.preset]||c.preset)+' • '+c.language.toUpperCase()+' • '+c.voice
      +(c.schedule_time?' • Schedule: '+c.schedule_time+' rozana (next: '+c.next_schedule+')':' • Schedule nahi')
      +' • Privacy: '+c.privacy+(c.youtube_connected?' • YouTube connected ✓':' • YouTube connect nahi hai'))
    :'Channel chunein to us ki settings khud lag jayengi.';
  $('uploadHint').textContent=c
    ?(c.youtube_connected
      ?('Upload '+c.name+' par hoga — privacy: '+c.privacy+(c.schedule_time?', schedule '+c.schedule_time+' par khud public hogi':'')+'.')
      :('⚠️ '+c.name+' YouTube se connected nahi hai — pehle channel card par Connect YouTube dabayein.'))
    :'Auto-upload ke liye pehle channel chunein aur connect karein.';
}
function pickChannel(id){$('channelSelect').value=id;channelSelected();
  document.querySelector('.card .step-tag').scrollIntoView({behavior:'smooth'});}
function channelSelected(){
  const c=selectedChannel();
  if(c){
    const radio=document.querySelector('input[name=preset][value="'+c.preset+'"]');
    if(radio){radio.checked=true;presetChanged();}
    $('language').value=c.language;$('voice').value=c.voice;
    if(c.niche)$('niche').value=c.niche;
    $('channel').value=c.name;
    $('autoUpload').checked=!!c.auto_upload;
    setAvatar('talking',c.name+' select ho gaya','style, voice aur language lag gayi');
  }
  channelHint();renderChannelCards(YT_CLIENT);
}
function resetChannelForm(){
  $('ch-id').value='';$('ch-name').value='';$('ch-niche').value='';
  $('ch-preset').value='auto';$('ch-language').value='en';$('ch-voice').value='male';
  $('ch-schedule').value='';$('ch-privacy').value='private';$('ch-auto').checked=false;
  $('channelFormTitle').textContent='+ Naya channel add karein';$('chmsg').innerHTML='<small></small>';
}
function editChannel(id){
  const c=CHANNELS.find(x=>x.id===id);if(!c)return;
  $('ch-id').value=c.id;$('ch-name').value=c.name;$('ch-niche').value=c.niche||'';
  $('ch-preset').value=c.preset;$('ch-language').value=c.language;$('ch-voice').value=c.voice;
  $('ch-schedule').value=c.schedule_time||'';$('ch-privacy').value=c.privacy;
  $('ch-auto').checked=!!c.auto_upload;
  $('channelFormTitle').textContent='Channel edit karein: '+c.name;
  $('channelFormBox').open=true;$('ch-name').focus();
}
async function saveChannel(){
  const payload={id:$('ch-id').value,name:$('ch-name').value,niche:$('ch-niche').value,
    preset:$('ch-preset').value,language:$('ch-language').value,voice:$('ch-voice').value,
    schedule_time:$('ch-schedule').value,privacy:$('ch-privacy').value,auto_upload:$('ch-auto').checked};
  const r=await fetch('/api/channels',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();
  if(!r.ok){$('chmsg').innerHTML='<small>❌ '+esc(j.error)+'</small>';return;}
  $('chmsg').innerHTML='<small>✅ Channel save ho gaya: <b>'+esc(j.channel.name)+'</b> ('+j.channels.length+'/3)</small>';
  const wasNew=!payload.id;resetChannelForm();
  await loadChannels();
  if(wasNew){$('channelSelect').value=j.channel.id;channelSelected();}
}
async function deleteChannel(id){
  const c=CHANNELS.find(x=>x.id===id);
  if(!confirm('Channel profile "'+(c?c.name:id)+'" delete karein? Videos aur YouTube channel mehfooz rahenge, sirf profile aur us ka YouTube login is laptop se hatega.'))return;
  const r=await fetch('/api/channels/delete',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:id})});
  if(r.ok){if($('channelSelect').value===id)$('channelSelect').value='';await loadChannels();}
}
async function connectYouTube(id,btn){
  const msg=$('ytmsg-'+id);btn.disabled=true;
  if(msg)msg.textContent='Google login khul raha hai…';
  const r=await fetch('/api/youtube/connect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({channel_id:id})});
  const j=await r.json();
  if(!r.ok){btn.disabled=false;if(msg)msg.innerHTML='❌ '+esc(j.error);setAvatar('error','YouTube connect nahi hua',j.error);return;}
  window.open(j.auth_url,'_blank');
  if(msg)msg.innerHTML='Browser mein Google login mukammal karein. Tab na khula ho to <a href="'+esc(j.auth_url)+'" target="_blank" style="color:#c4b5fd">yahan click karein</a>.';
  setAvatar('thinking','YouTube login ka intezaar hai','browser mein Allow dabayein');
  for(let i=0;i<150;i++){
    await new Promise(res=>setTimeout(res,2000));
    try{
      const sr=await fetch('/api/youtube/status?channel_id='+encodeURIComponent(id));
      const sj=await sr.json();const pend=sj.channel.connect_pending||{};
      if(sj.channel.youtube_connected||pend.state==='done'){
        setAvatar('done','YouTube connect ho gaya',sj.channel.youtube_title||'');
        await loadChannels();return;
      }
      if(pend.state==='error'){if(msg)msg.textContent='❌ '+pend.message;
        setAvatar('error','YouTube connect nahi hua',pend.message);btn.disabled=false;return;}
    }catch(e){}
  }
  btn.disabled=false;if(msg)msg.textContent='Login ka waqt khatam ho gaya — dobara Connect dabayein.';
}
async function disconnectYouTube(id){
  if(!confirm('Is channel ka YouTube login is laptop se hata dein? Dobara Connect karke login karna hoga.'))return;
  await fetch('/api/youtube/disconnect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({channel_id:id})});
  await loadChannels();
}
async function manualUpload(btn){
  const c=selectedChannel();
  if(!c){alert('Pehle Step 1 mein channel chunein, phir Upload dabayein.');return;}
  if(!c.youtube_connected){alert(c.name+' YouTube se connected nahi hai. Pehle channel card par "Connect YouTube" dabakar login karein.');return;}
  const title=btn.dataset.title||'';
  if(!confirm('Video "'+c.name+'" par upload karein?\nPrivacy: '+c.privacy+(c.schedule_time?'\nSchedule: '+c.schedule_time+' par khud public hogi':'')+'\nTitle, description, tags aur thumbnail khud lag jayenge.'))return;
  $('go').disabled=true;$('result').innerHTML='';queueLabel='Channel: '+c.name;
  setAvatar('talking','YouTube upload shuru kar raha hoon',c.name);
  const r=await fetch('/api/youtube/upload',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({channel_id:c.id,video:btn.dataset.video,title:title})});
  const j=await r.json();
  if(!r.ok){alert('Error: '+j.error);setAvatar('error','Upload shuru nahi hua',j.error);$('go').disabled=false;return;}
  currentJob=j.job;$('cancel').style.display='inline-block';poll(j.job);
}
async function loadOutputs(){
  try{
    const r=await fetch('/api/outputs');const j=await r.json();
    const box=$('outputsList');
    if(!j.outputs.length){box.innerHTML='<small>Abhi koi tayyar video nahi hai. Pehle ek video banayein.</small>';return;}
    box.innerHTML=j.outputs.map(o=>'<div class="outrow"><div><b>'+esc(o.title)+'</b><br><small>'+esc(o.date)+' • '+esc(o.video)+'</small></div>'
      +'<button class="alt" data-video="'+esc(o.video)+'" data-title="'+esc(o.title)+'" onclick="manualUpload(this)">▶️ Upload</button></div>').join('');
  }catch(e){}
}

loadKeys();loadStyles();loadChannels();loadOutputs();
async function loadRepo(){
  try{const r=await fetch('/api/github-repo');const j=await r.json();
    if(j.repo)$('ghrepo').value=j.repo;}catch(e){}
}
async function saveRepo(){
  const r=await fetch('/api/github-repo',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({repo:$('ghrepo').value})});
  const j=await r.json();
  $('ghmsg').innerHTML='<small>'+(r.ok?'✅ Repo save ho gaya: '+j.repo+' — ab "Update check karein" dabayein.':'❌ '+j.error)+'</small>';
}
async function checkUpdate(manual){
  if(manual)$('ghmsg').innerHTML='<small>⏳ GitHub par update check ho raha hai…</small>';
  try{
    const r=await fetch('/api/update-check');const j=await r.json();
    if(!r.ok){if(manual)$('ghmsg').innerHTML='<small>❌ '+j.error+'</small>';return;}
    if(j.status==='update_available'){
      $('ghmsg').innerHTML='<small>🆕 <b>'+j.message+'</b>'+(j.notes?'<br><br>'+j.notes.replace(/</g,'&lt;').replace(/\n/g,'<br>'):'')+'</small>';
      $('ghbtn').style.display='block';
    }else{
      $('ghmsg').innerHTML='<small>✅ '+j.message+'</small>';$('ghbtn').style.display='none';
    }
  }catch(e){if(manual)$('ghmsg').innerHTML='<small>❌ Internet connect nahi ho raha, update check nahi ho saka.</small>';}
}
async function githubUpdate(){
  if(!confirm('Naya version download karke update lagayein? Aap ki videos, API keys aur avatar mehfooz rahenge, aur purani files ka backup ban jayega.'))return;
  $('ghmsg').innerHTML='<small>⏳ Update download aur install ho raha hai… window band na karein.</small>';
  const r=await fetch('/api/github-update',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({confirm:true})});
  const j=await r.json();
  if(r.ok&&j.applied){$('ghmsg').innerHTML='<small>✅ <b>'+j.message+'</b><br>Backup: '+j.backup_dir+'</small>';
    $('ver').textContent='v'+j.version;$('ver2').textContent='v'+j.version;$('ghbtn').style.display='none';}
  else{$('ghmsg').innerHTML='<small>'+(r.ok?'✅ '+j.message:'❌ '+j.error)+'</small>';}
}
loadRepo().then(()=>checkUpdate(false));  // startup par khud check, sirf notify
async function applyUpdate(){
  const f=$('updfile').files[0];
  if(!f){alert('Pehle update file select karein.');return;}
  $('updmsg').innerHTML='<small>⏳ Update check ho raha hai…</small>';
  const data=await new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});
  const r=await fetch('/api/update',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name:f.name,data})});
  const j=await r.json();
  if(r.ok){$('updmsg').innerHTML='<small>✅ <b>'+j.message+'</b><br>Naya version: v'+j.version+' • Files: '+j.files.join(', ')+'<br>Backup: '+j.backup_dir+'</small>';
    $('ver').textContent='v'+j.version;$('ver2').textContent='v'+j.version;}
  else{$('updmsg').innerHTML='<small>❌ '+j.error+'</small>';}
}
async function batch(){
  if(!$('csv').value.trim()){alert('CSV paste karein pehle.');return;}
  $('go').disabled=true;$('result').innerHTML='';queueLabel='Batch queue (multi-channel)';setAvatar('thinking','Batch queue shuru kar raha hoon','har video apne channel ke hisaab se');
  const r=await fetch('/api/batch',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({csv:$('csv').value,use_nvenc:$('nvenc').checked})});
  const j=await r.json();if(!r.ok){alert('Error: '+j.error);setAvatar('error','Shuru nahi ho saka',j.error);$('go').disabled=false;return;}currentJob=j.job;$('cancel').style.display='inline-block';poll(j.job);
}
</script></body></html>"""



def ffmpeg_warning_html():
    """FFmpeg na ho to homepage par saaf Roman Urdu warning banner."""
    try:
        if cineforge.ffmpeg_available():
            return ""
    except Exception:
        return ""
    return ('<div class="ffmpegwarn">FFmpeg nahi hai — video nahi banegi. '
            'Tool band karke <b>setup</b> chalaye, woh khud download kar dega. '
            'Tareeqa: ye page aur kaali window band karein, tool ke folder mein '
            '<b>setup</b> par double-click karein, setup mukammal honay dein '
            '(internet on rakhein), phir <b>start</b> dobara chalayein.</div>')

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            page = HTML.replace("__VERSION__", updater.current_version())
            page = page.replace("__FFMPEG_WARNING__", ffmpeg_warning_html())
            return self._send(200, page, "text/html; charset=utf-8")
        if path == "/api/styles":
            return self._send(200, {"styles": cineforge.list_custom_styles()})
        if path == "/api/settings":
            return self._send(200, settings_status())
        if path == "/api/pinkio/latest":
            return self._send(200, pinkio_latest())
        if path == "/api/pinkio/preview":
            q = parse_qs(urlparse(self.path).query)
            registered = PINKIO_ATTACHED.get((q.get("token") or [""])[0])
            if not registered or not Path(registered["path"]).is_file():
                return self._send(404, {"error": "Pinkio voiceover "
                                        "preview nahi mila."})
            target = Path(registered["path"])
            ctype = mimetypes.guess_type(target.name)[0] or "audio/mpeg"
            return self._send(200, target.read_bytes(), ctype)
        if path == "/api/channels":
            return self._send(200, {"channels": channels_public(),
                                    "max": MAX_CHANNELS,
                                    "youtube_client": youtube_upload
                                    .credentials_configured(BASE_DIR)})
        if path == "/api/youtube/status":
            q = parse_qs(urlparse(self.path).query)
            channel_id = (q.get("channel_id") or [""])[0]
            channel = get_channel(channel_id)
            if not channel:
                return self._send(404, {"error": "Channel profile nahi mila."})
            return self._send(200, {"channel": channel_public(channel)})
        if path == "/api/outputs":
            return self._send(200, {"outputs": list_outputs()})
        if path == "/api/thumb-suggestion":
            q = parse_qs(urlparse(self.path).query)
            try:
                preset = cineforge.normalize_preset((q.get("preset") or ["general"])[0])
            except ValueError:
                preset = "general"
            topic = (q.get("topic") or [""])[0][:200]
            return self._send(200, {"suggestion":
                                    cineforge.suggest_thumbnail_text(topic, preset)})
        if path == "/api/version":
            return self._send(200, {"version": updater.current_version()})
        if path == "/api/github-repo":
            return self._send(200, {"repo": updater.saved_github_repo()})
        if path == "/api/update-check":
            try:
                return self._send(200, updater.check_github_update())
            except updater.UpdateError as exc:
                return self._send(400, {"error": str(exc)})
        if path.startswith("/api/job/") and path.endswith("/cancel"):
            job_id = path.split("/")[3]
            if job_id in JOBS:
                JOBS[job_id]["cancelled"] = True
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "job nahi mila"})
        if path.startswith("/api/job/"):
            job = JOBS.get(path.rsplit("/", 1)[-1])
            return self._send(200 if job else 404, job or {"error": "job not found"})
        if path.startswith("/assets/"):
            ensure_avatar()  # avatar.png na ho to b64 se bana lo
            target = (BASE_DIR / unquote(path.lstrip("/"))).resolve()
            assets_root = (BASE_DIR / "assets").resolve()
            if assets_root not in target.parents or not target.is_file():
                return self._send(404, {"error": "not found"})
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            return self._send(200, target.read_bytes(), ctype)
        if path.startswith("/outputs/"):
            target = (BASE_DIR / unquote(path.lstrip("/"))).resolve()
            outputs_root = (BASE_DIR / "outputs").resolve()
            if outputs_root not in target.parents or not target.is_file():
                return self._send(404, {"error": "not found"})
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            return self._send(200, target.read_bytes(), ctype)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0))
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self._send(400, {"error": "invalid JSON"})
        if path == "/api/learn-style":
            try:
                data = base64.b64decode(payload.get("data") or "",
                                        validate=True)
            except Exception:
                return self._send(400, {"error": "Sample video parhi nahi ja saki."})
            if len(data) > 220_000_000:
                return self._send(400, {"error": "Sample video bohat bari hai (max ~160 MB). 30s-1min ki clip dein."})
            name = str(payload.get("name") or "").strip()
            if not name:
                return self._send(400, {"error": "Style ka naam likhein."})
            ext = Path(str(payload.get("filename") or "sample.mp4")).suffix.lower()
            if ext not in (".mp4", ".mov", ".mkv", ".webm"):
                return self._send(400, {"error": "Sample video mp4 ya mov ho."})
            sample_dir = BASE_DIR / "uploads" / "samples"
            sample_dir.mkdir(parents=True, exist_ok=True)
            sample_path = sample_dir / f"sample-{uuid.uuid4().hex[:8]}{ext}"
            sample_path.write_bytes(data)
            try:
                profile = cineforge.analyze_sample_video(
                    sample_path, name,
                    log=lambda m: print("[style-learn]", m, flush=True))
                return self._send(200, {"profile": profile})
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            except Exception as exc:
                return self._send(500, {"error": f"Style seekhne mein masla aaya: {exc}"})
        if path == "/api/styles/delete":
            ok = cineforge.delete_custom_style(payload.get("slug") or "")
            return self._send(200, {"ok": ok})
        if path == "/api/pinkio/attach":
            try:
                return self._send(200, pinkio_attach(payload.get("name")))
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
        if path == "/api/settings":
            try:
                return self._send(200, save_settings(payload))
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
        if path == "/api/github-repo":
            try:
                return self._send(200, {"repo": updater.save_github_repo(payload.get("repo"))})
            except updater.UpdateError as exc:
                return self._send(400, {"error": str(exc)})
        if path == "/api/github-update":
            if not payload.get("confirm"):
                return self._send(400, {"error": "Update ke liye pehle confirm karein."})
            try:
                result = updater.download_and_apply_github_update(
                    log=lambda m: print("[github-update]", m, flush=True))
                return self._send(200, result)
            except updater.UpdateError as exc:
                return self._send(400, {"error": str(exc)})
            except Exception as exc:
                return self._send(500, {"error": f"GitHub update mein masla aaya: {exc}. Aap ki files mehfooz hain."})
        if path == "/api/update":
            try:
                data = base64.b64decode(payload.get("data") or "", validate=True)
            except Exception:
                return self._send(400, {"error": "Update file parhi nahi ja saki. File dobara select karein."})
            try:
                result = updater.apply_update(data, log=lambda m: print("[update]", m, flush=True))
                return self._send(200, result)
            except updater.UpdateError as exc:
                return self._send(400, {"error": str(exc)})
            except Exception as exc:
                return self._send(500, {"error": f"Update laganay mein masla aaya: {exc}. Aap ki files mehfooz hain, backup folder check karein."})
        if path == "/api/channels":
            try:
                channel = save_channel(payload)
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(200, {"channel": channel_public(channel),
                                    "channels": channels_public()})
        if path == "/api/channels/delete":
            if not delete_channel(payload.get("id")):
                return self._send(404, {"error": "Channel profile nahi mila."})
            return self._send(200, {"ok": True,
                                    "channels": channels_public()})
        if path == "/api/youtube/connect":
            channel = get_channel(payload.get("channel_id"))
            if not channel:
                return self._send(400, {"error": "Pehle channel profile "
                                        "banayein, phir YouTube connect karein."})
            try:
                # opener=False: browser UI khud kholegi (popup link ke saath)
                result = youtube_upload.start_connect(
                    channel["id"], base_dir=BASE_DIR, opener=False)
            except youtube_upload.YouTubeError as exc:
                return self._send(400, {"error": str(exc)})
            return self._send(200, {"auth_url": result["auth_url"],
                                    "message": "Browser mein Google login "
                                               "mukammal karein, phir yahan "
                                               "wapas aayein."})
        if path == "/api/youtube/disconnect":
            channel = get_channel(payload.get("channel_id"))
            if not channel:
                return self._send(404, {"error": "Channel profile nahi mila."})
            youtube_upload.disconnect(channel["id"], base_dir=BASE_DIR)
            return self._send(200, {"ok": True,
                                    "channels": channels_public()})
        if path == "/api/youtube/upload":
            channel = get_channel(payload.get("channel_id"))
            if not channel:
                return self._send(400, {"error": "Pehle channel select "
                                        "karein, phir YouTube upload karein."})
            rel_video = str(payload.get("video") or "").strip()
            target = (BASE_DIR / "outputs" / rel_video).resolve()
            outputs_root = (BASE_DIR / "outputs").resolve()
            if outputs_root not in target.parents \
                    or target.suffix.lower() != ".mp4" \
                    or not target.is_file():
                return self._send(400, {"error": "Video file nahi mili. "
                                        "Pehle video render karein, phir "
                                        "upload karein."})
            thumb = target.parent / "thumbnail-1.jpg"
            script_file = target.parent / "script.txt"
            job_payload = {
                "channel_id": channel["id"],
                "video_path": str(target),
                "thumbnail_path": str(thumb) if thumb.is_file() else None,
                "title": str(payload.get("title") or "").strip(),
                "description": script_file.read_text(
                    encoding="utf-8", errors="ignore")[:1200]
                if script_file.is_file() else "",
                "result_hint": {"out_dir": str(target.parent),
                                "script": str(script_file)},
                "use_schedule": payload.get("use_schedule", True),
            }
            return self._send(200, {"job": start_job("upload", job_payload)})
        if path == "/api/generate":
            if payload.get("pinkio_token") and str(
                    payload["pinkio_token"]) not in PINKIO_ATTACHED:
                return self._send(400, {"error": "Pinkio voiceover attach "
                                        "purana ho gaya hai — 'Pinkio se "
                                        "latest voiceover uthao' dobara "
                                        "dabakar phir Video Banao dabayein."})
            if not (str(payload.get("topic") or "").strip()
                    or str(payload.get("script") or "").strip()
                    or payload.get("pinkio_token")
                    or (payload.get("voiceover_b64") or {}).get("data")):
                return self._send(400, {"error": "Script paste karein ya voiceover audio select karein — bas yehi chahiye."})
            vo_data = (payload.get("voiceover_b64") or {}).get("data") or ""
            if len(vo_data) > 280_000_000:  # ~200 MB audio
                return self._send(400, {"error": "Voiceover file bohat bari hai (max ~200 MB)."})
            if str(payload.get("language", "en")).lower() not in ("en", "es", "de"):
                return self._send(400, {"error": "Language sirf English, Spanish ya German ho sakti hai."})
            if str(payload.get("voice", "male")).lower() not in ("male", "female"):
                return self._send(400, {"error": "Voice sirf male ya female ho sakti hai."})
            if payload.get("channel_id") and not get_channel(
                    payload["channel_id"]):
                return self._send(400, {"error": "Select kiya hua channel "
                                        "profile nahi mila, page refresh "
                                        "karke dobara chunein."})
            try:
                payload["preset"] = cineforge.normalize_preset(payload.get("preset", "general"))
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            for item in payload.get("ref_images_b64") or []:
                if len(item.get("data", "")) > 14_000_000:  # ~10 MB per image
                    return self._send(400, {"error": "Ek reference image 10 MB se bari hai. Chhoti image use karein."})
            return self._send(200, {"job": start_job("generate", payload)})
        if path == "/api/batch":
            rows = list(csv.DictReader(io.StringIO(payload.get("csv") or "")))
            if not rows or not any((r.get("title") or r.get("topic")
                                    or r.get("script_file") or "").strip()
                                   for r in rows):
                return self._send(400, {"error": "CSV khaali hai. Columns: script_file,voiceover_file,preset,title — example dekhein."})
            if len(rows) > 100:
                return self._send(400, {"error": "Ek batch mein max 100 videos rakhein."})
            for r in rows:
                try:
                    cineforge.normalize_preset(r.get("preset") or "general")
                except ValueError:
                    return self._send(400, {"error": "CSV mein preset ghalat hai. auto, bible, warning, politics, documentary, finance, health, story ya general likhein."})
            return self._send(200, {"job": start_job("batch", payload)})
        return self._send(404, {"error": "not found"})


def main():
    parser = argparse.ArgumentParser(description="Abid Grow More CineForge")
    parser.add_argument("--demo", action="store_true", help="short test render, no UI")
    parser.add_argument("--preset", default="general",
                        choices=["auto", "general", "bible", "warning", "politics", "documentary", "finance", "health", "story"],
                        help="demo preset style")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if args.demo:
        demo_topics = {
            "general": "10 Unsolved Mysteries of the Deep Ocean",
            "bible": "How to Walk with God Every Day",
            "warning": "7 DANGEROUS Things Christians Do at Funerals",
            "politics": "98-1 Senate Vote Shocks Washington",
            "auto": "The Untold Story of the Roman Empire",
            "documentary": "The Untold Story of the Roman Empire",
            "finance": "How Money Really Works",
            "health": "5 Morning Habits for a Healthy Heart",
            "story": "The Man Who Never Gave Up",
        }
        result = cineforge.generate({
            "topic": demo_topics[args.preset],
            "niche": "documentary", "language": "en", "voice": "male",
            "minutes": 10, "channel": "", "color": "#7c3aed",
            "burn_captions": args.preset != "politics", "demo": True,
            "preset": args.preset,
        })
        print(json.dumps(result, indent=2))
        return

    ensure_avatar()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}"
    print(f"Abid Grow More CineForge chal raha hai: {url}  (band karne ke liye Ctrl+C)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBand kar diya.")


if __name__ == "__main__":
    main()
