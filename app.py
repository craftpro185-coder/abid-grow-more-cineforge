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
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import cineforge
import updater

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


def start_job(kind, payload):
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"status": "running", "log": [], "result": None, "error": None, "cancelled": False}

    def log(msg):
        if JOBS[job_id].get("cancelled"):
            raise RuntimeError("Video cancel kar di gayi hai.")
        JOBS[job_id]["log"].append(str(msg))
        print(f"[{job_id}] {msg}", flush=True)

    def worker():
        try:
            if kind == "batch":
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
                    preset_row = (row.get("preset") or "general").strip().lower()
                    cfg = {
                        "topic": title,
                        "script": script_text,
                        "voiceover_file": voiceover or None,
                        "niche": (row.get("niche") or "").strip(),
                        "language": (row.get("language") or "en").strip().lower(),
                        "voice": (row.get("voice") or "male").strip().lower(),
                        "minutes": float(row.get("length") or row.get("minutes") or 10),
                        "channel": (row.get("channel") or "").strip(),
                        "preset": preset_row,
                        "color": (row.get("color") or "#7c3aed").strip(),
                        "thumb_text": (row.get("thumb_text") or "").strip(),
                        "burn_captions": preset_row != "politics",
                        "use_nvenc": bool(payload.get("use_nvenc")),
                    }
                    results.append(cineforge.generate(cfg, log))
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
                JOBS[job_id]["result"] = cineforge.generate(payload, log)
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
    return {name: bool(os.environ.get(env, "").strip()) for name, env in KEY_FIELDS.items()}


def save_settings(payload):
    """Keys sirf is machine ki local .env file mein save hoti hain."""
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
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return settings_status()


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
.avatar{position:absolute;left:50%;bottom:-4px;width:236px;transform:translateX(-50%);z-index:2;filter:drop-shadow(0 10px 18px #000a)}
.avatar-wrap.idle .avatar{animation:breathe 4.2s ease-in-out infinite}
.avatar-wrap.working .avatar{animation:typing .34s ease-in-out infinite}
.avatar-wrap.done .avatar{animation:celebrate .7s ease-in-out 3}
.avatar-wrap.error .avatar{filter:grayscale(.55) drop-shadow(0 10px 18px #000a)}
.screen-glow{position:absolute;right:16px;top:74px;width:96px;height:64px;z-index:3;border-radius:6px;background:linear-gradient(120deg,#7c5cff33,#22d3ee26);mix-blend-mode:screen;opacity:.35;pointer-events:none}
.avatar-wrap.working .screen-glow{animation:glowpulse 1.15s ease-in-out infinite}
.timeline-lines{position:absolute;right:24px;top:112px;width:82px;z-index:4;display:flex;flex-direction:column;gap:4px;opacity:0;pointer-events:none}
.timeline-lines i{display:block;height:5px;border-radius:3px;background:linear-gradient(90deg,#7c5cff,#22d3ee,#f472b6);background-size:200% 100%}
.avatar-wrap.working .timeline-lines{opacity:.92}
.avatar-wrap.working .timeline-lines i{animation:lineslide 1.3s linear infinite}
.timeline-lines i:nth-child(2){width:72%;animation-delay:.18s}
.timeline-lines i:nth-child(3){width:86%;animation-delay:.36s}
.avatar-ring{position:absolute;inset:0;border-radius:18px;border:2px solid transparent;z-index:5;pointer-events:none}
.avatar-wrap.working .avatar-ring{border-top-color:var(--acc);border-right-color:var(--acc);animation:ringpulse 1.1s ease-in-out infinite}
.avatar-wrap.done .avatar-ring{border-color:var(--ok);box-shadow:inset 0 0 26px #2fbf7133}
.avatar-wrap.error .avatar-ring{border-color:var(--err)}
@keyframes breathe{0%,100%{transform:translateX(-50%) translateY(0)}50%{transform:translateX(-50%) translateY(-3px)}}
@keyframes typing{0%,100%{transform:translateX(-50%) translateY(0) rotate(0)}50%{transform:translateX(-50%) translateY(2.5px) rotate(.35deg)}}
@keyframes celebrate{0%,100%{transform:translateX(-50%) translateY(0)}40%{transform:translateX(-50%) translateY(-13px) rotate(-1.2deg)}}
@keyframes glowpulse{0%,100%{opacity:.35}50%{opacity:.95}}
@keyframes lineslide{from{background-position:0 0}to{background-position:200% 0}}
@keyframes ringpulse{0%,100%{opacity:.45}50%{opacity:1}}
.avatar-badge{position:absolute;right:2px;bottom:2px;width:30px;height:30px;border-radius:50%;background:var(--panel);border:2px solid var(--line);display:none;align-items:center;justify-content:center;font-size:16px;font-weight:800;z-index:3}
.avatar-wrap.done .avatar-badge{display:flex;color:var(--ok);border-color:var(--ok)}
.avatar-wrap.error .avatar-badge{display:flex;color:var(--err);border-color:var(--err)}
.orbit{position:absolute;inset:-13px;z-index:0;display:none}
.avatar-wrap.working .orbit{display:block;animation:spin 2.6s linear infinite}
.orbit i{position:absolute;width:8px;height:8px;border-radius:50%;background:var(--acc)}
.orbit i:nth-child(1){top:0;left:50%}.orbit i:nth-child(2){bottom:8%;left:6%}.orbit i:nth-child(3){bottom:8%;right:6%}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes floaty{0%,100%{transform:translateY(0) scale(1)}50%{transform:translateY(-5px) scale(1.012)}}
@keyframes pulse{0%,100%{transform:scale(1)}50%{transform:scale(1.035)}}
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
@media(max-width:600px){.avatar-wrap{width:196px;height:154px}.avatar{width:184px}h1{font-size:23px}.wrap{padding:22px 14px 50px}}
</style></head><body><div class="wrap">
<header class="hero">
<div class="avatar-wrap idle" id="avatarWrap">
<img class="avatar" src="/assets/avatar-working.png" alt="Abid laptop par video bana raha hai">
<div class="screen-glow"></div>
<div class="timeline-lines"><i></i><i></i><i></i></div>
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
<div class="step-tag">Step 1</div><h3>Script dein</h3>
<p><small>Pictures team ne <b>nahi</b> deni — visuals, characters, charts, captions aur thumbnail tool khud banayega. Aap bas script, voiceover aur style dein.</small></p>
<div class="grid">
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

<details class="card"><summary>Settings — Free API Keys (optional)</summary><div class="inner">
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

<p id="status"></p><div id="barwrap"><div id="bar"></div></div><div id="log"></div><div id="result"></div>
</div>
<script>
const $=id=>document.getElementById(id);
function selectedPreset(){return document.querySelector('input[name=preset]:checked').value;}
function presetChanged(){const p=selectedPreset();$('factwarn').style.display=p==='politics'?'block':'none';$('burn').checked=(p!=='politics');thumbSuggest();}

let currentJob=null;
function setAvatar(state,text,sub){
  const w=$('avatarWrap');w.className='avatar-wrap '+state;
  $('avatarBadge').textContent=state==='done'?'✓':state==='error'?'!':'';
  $('avatarStatus').innerHTML=text+(sub?' <small>— '+sub+'</small>':'');
}
function avatarFromLog(lines,pct){
  const last=lines[lines.length-1]||'';
  let m=last.match(/Scene (\d+)\/(\d+) picture/);
  if(m)return setAvatar('working','Scene '+m[1]+'/'+m[2]+' ki picture bana raha hoon','asal picture har scene ke liye');
  m=last.match(/Scene (\d+)\/(\d+) render/);
  if(m)return setAvatar('working','Video render ho rahi hai '+pct+'%','scene '+m[1]+'/'+m[2]);
  if(/AI brain|scene plan/.test(last))return setAvatar('working','Script samajh raha hoon','AI brain scene plan bana raha hai');
  if(/script use ho|scenes\./.test(last))return setAvatar('working','Script samajh raha hoon','scenes aur headlines tayyar ho rahe hain');
  if(/Voiceover/.test(last))return setAvatar('working','Voiceover tayyar kar raha hoon','awaaz video ke saath set ho rahi hai');
  if(/animated scene frames|scene cards/.test(last))return setAvatar('working','Motion graphics bana raha hoon','infographics aur animation');
  if(/Captions|thumbnails/.test(last))return setAvatar('working','Captions aur thumbnail bana raha hoon','aakhri cheezein');
  if(/transitions|SFX/.test(last))return setAvatar('working','Transitions aur SFX laga raha hoon','smooth editing');
  setAvatar('working','Kaam kar raha hoon',pct+'% mukammal');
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
  $('bar').style.width=pct+'%';$('status').textContent='Kaam ho raha hai — '+pct+'%';avatarFromLog(lines,pct);}
async function poll(job){
  while(true){
    const r=await fetch('/api/job/'+job);const j=await r.json();showLog(j.log);
    if(j.status==='done'){setAvatar('done','Video tayyar hai','neeche dekh lein aur download karein');$('cancel').style.display='none';$('status').textContent='Mukammal — video tayyar hai.';$('bar').style.width='100%';renderResult(j.result);$('go').disabled=false;return;}
    if(j.status==='error'){setAvatar('error','Kuch ruk gaya hai','error neeche likha hai, screenshot bhej dein');$('cancel').style.display='none';$('status').textContent='Error: '+j.error;showLog(j.log.concat(['❌ '+j.error]));$('go').disabled=false;return;}
    await new Promise(s=>setTimeout(s,1500));
  }
}
function rel(p){const i=p.replace(/\\/g,'/').indexOf('/outputs/');return i>=0?'/outputs/'+p.replace(/\\/g,'/').slice(i+9):'#';}
function renderResult(res){
  const items=res.batch||[res];let h='<div class="card"><h3 style="margin-top:0">✅ Tayyar!</h3>';
  for(const r of items){
    h+='<p><b>'+r.duration_seconds+'s</b> • '+r.scenes+' scenes • voice: '+r.voiceover+'<br><small>'+r.out_dir+'</small></p>';
    h+='<video controls src="'+rel(r.video)+'"></video><div class="thumbs">';
    for(const t of r.thumbnails)h+='<img src="'+rel(t)+'">';
    h+='</div><a class="dl" href="'+rel(r.video)+'" download>⬇ Video MP4</a>';
    r.thumbnails.forEach((t,i)=>h+='<a class="dl" href="'+rel(t)+'" download>⬇ Thumbnail '+(i+1)+'</a>');
    h+='<a class="dl" href="'+rel(r.srt)+'" download>⬇ Captions SRT</a><a class="dl" href="'+rel(r.script)+'" download>⬇ Script</a>';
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
function voiceChosen(input){const f=input.files[0];const p=$('vopreview');if(!f){p.style.display='none';return;}p.src=URL.createObjectURL(f);p.style.display='block';$('voname').textContent='🎙️ '+f.name+' — yehi voiceover video mein chalegi.';}
async function readVoiceover(){const f=$('voiceover').files[0];if(!f)return null;const data=await new Promise(res=>{const r=new FileReader();r.onload=()=>res(r.result.split(',')[1]);r.readAsDataURL(f);});return {name:f.name,data};}
async function generate(demoMode){
  if(!demoMode&&!$('script').value.trim()&&!$('voiceover').files[0]&&!$('topic').value.trim()){alert('Script paste karein ya voiceover audio select karein — bas yehi chahiye.');return;}
  $('go').disabled=true;$('result').innerHTML='';setAvatar('working','Script samajh raha hoon','shuru kar raha hoon');
  const payload={topic:$('topic').value,niche:$('niche').value,channel:$('channel').value||'',
    preset:($('customstyle').value||selectedPreset()),language:$('language').value,voice:$('voice').value,minutes:parseFloat($('minutes').value),
    color:$('color').value,thumb_text:$('thumb_text').value,script:$('script').value,burn_captions:$('burn').checked,
    use_nvenc:$('nvenc').checked,avatar_watermark:$('watermark').checked,
    picture_source:$('picture_source').value,motion_graphics:$('motion_graphics').checked,
    infographics:$('infographics').checked,sfx:$('sfx').checked,vfx:$('vfx').checked,
    transitions:$('transitions').checked,background_music:$('background_music').checked,
    end_card:$('end_card').checked,sfx_volume:$('sfx_volume').value/100,demo:!!demoMode,ref_images_b64:await readRefs(),voiceover_b64:demoMode?null:await readVoiceover()};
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
  setAvatar('working','Sample video ka style seekh raha hoon',name);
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
}
async function saveKeys(){
  const payload={gemini:$('key-gemini').value,groq:$('key-groq').value,pexels:$('key-pexels').value,pixabay:$('key-pixabay').value};
  const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();
  $('keymsg').innerHTML='<small>'+(r.ok?'✅ Keys save ho gayin. Ab AI script mode active hai.':'❌ '+j.error)+'</small>';
  if(r.ok){for(const k of ['gemini','groq','pexels','pixabay'])$('key-'+k).value='';const dz=$('vodrop');if(dz){['dragover','dragenter'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='var(--acc2)';}));['dragleave','drop'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='';}));dz.addEventListener('drop',e=>{const f=e.dataTransfer.files[0];if(f){const dt=new DataTransfer();dt.items.add(f);$('voiceover').files=dt.files;voiceChosen($('voiceover'));}});}
}
}
loadKeys();loadStyles();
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
  $('go').disabled=true;$('result').innerHTML='';setAvatar('working','Script samajh raha hoon','shuru kar raha hoon');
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
        if path == "/api/generate":
            if not (str(payload.get("topic") or "").strip()
                    or str(payload.get("script") or "").strip()
                    or (payload.get("voiceover_b64") or {}).get("data")):
                return self._send(400, {"error": "Script paste karein ya voiceover audio select karein — bas yehi chahiye."})
            vo_data = (payload.get("voiceover_b64") or {}).get("data") or ""
            if len(vo_data) > 280_000_000:  # ~200 MB audio
                return self._send(400, {"error": "Voiceover file bohat bari hai (max ~200 MB)."})
            if str(payload.get("language", "en")).lower() not in ("en", "es", "de"):
                return self._send(400, {"error": "Language sirf English, Spanish ya German ho sakti hai."})
            if str(payload.get("voice", "male")).lower() not in ("male", "female"):
                return self._send(400, {"error": "Voice sirf male ya female ho sakti hai."})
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
