#!/usr/bin/env python3
"""
Abid Grow More CineForge — HD Video Maker (v2.2.0)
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


def start_job(kind, payload):
    job_id = uuid.uuid4().hex[:10]
    JOBS[job_id] = {"status": "running", "log": [], "result": None, "error": None}

    def log(msg):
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
                        "channel": (row.get("channel") or "My Channel").strip(),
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
            JOBS[job_id]["status"] = "error"
            JOBS[job_id]["error"] = str(exc)
            log(f"ERROR: {exc}")

    threading.Thread(target=worker, daemon=True).start()
    return job_id


KEY_FIELDS = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "pexels": "PEXELS_API_KEY"}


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
:root{--bg:#0b0b14;--card:#161624;--line:#2a2a40;--txt:#f2f2fa;--mut:#a7a7c2;--acc:#7c3aed;--acc2:#f59e0b}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:radial-gradient(1000px 500px at 80% -10%,#3b1d7a55,transparent),var(--bg);color:var(--txt)}
.wrap{max-width:980px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:34px;margin:0}h1 span{background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{color:var(--mut);margin:6px 0 24px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:700px){.grid{grid-template-columns:1fr}}
label{display:block;font-size:13px;color:var(--mut);margin:0 0 6px}
input,select,textarea{width:100%;padding:11px 12px;border-radius:10px;border:1px solid var(--line);background:#0f0f1c;color:var(--txt);font-size:15px}
textarea{min-height:90px;resize:vertical}
.full{grid-column:1/-1}
button{background:linear-gradient(90deg,var(--acc),#9333ea);color:#fff;border:0;padding:14px 26px;border-radius:12px;font-size:16px;font-weight:700;cursor:pointer}
button:disabled{opacity:.5;cursor:wait}
button.alt{background:#23233a}
.check{display:flex;gap:8px;align-items:center;color:var(--txt);font-size:14px}.check input{width:auto}
#log{background:#07070f;border:1px solid var(--line);border-radius:12px;padding:14px;height:220px;overflow:auto;font-family:Consolas,monospace;font-size:13px;white-space:pre-wrap;display:none}
a.dl{display:inline-block;margin:6px 8px 0 0;padding:9px 14px;background:#23233a;border-radius:10px;color:#fff;text-decoration:none}
video{width:100%;border-radius:12px;margin-top:12px}
.thumbs img{width:31%;border-radius:10px;margin-right:1%}
small{color:var(--mut)}
.hero{display:flex;gap:20px;align-items:center;margin-bottom:6px}
.avatar{width:104px;height:104px;border-radius:50%;object-fit:cover;border:3px solid var(--acc);box-shadow:0 8px 30px #7c3aed66;flex:none;background:#1d1d33}
.owner{font-size:19px;font-weight:700;margin:4px 0 0}.owner small{font-weight:400}
@media(max-width:560px){.avatar{width:76px;height:76px}h1{font-size:25px}}
.steps{display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 18px;margin-bottom:12px;font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:18px}.chips span{background:#1d1d33;border:1px solid var(--line);padding:6px 12px;border-radius:999px;font-size:13px;color:var(--mut)}
#barwrap{display:none;background:#0f0f1c;border:1px solid var(--line);border-radius:999px;height:16px;overflow:hidden;margin:0 0 12px}
#bar{height:100%;width:2%;background:linear-gradient(90deg,var(--acc),var(--acc2));transition:width .6s}
#status{display:none;margin:0 0 10px;font-weight:700}
.presets{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}@media(max-width:900px){.presets{grid-template-columns:1fr 1fr}}@media(max-width:520px){.presets{grid-template-columns:1fr}}
.preset{display:block;background:#0f0f1c;border:2px solid var(--line);border-radius:14px;padding:14px;cursor:pointer;color:var(--txt);margin:0}
.preset input{width:auto;margin-right:8px}
.preset b{font-size:16px}.preset small{display:block;margin-top:6px;line-height:1.45}
.preset:has(input:checked){border-color:var(--acc2);background:#1d1830}
.ffmpegwarn{display:block;background:#3a1414;border:2px solid #ef4444;border-radius:12px;padding:14px 18px;margin:14px 0;color:#fecaca;font-weight:700}
.warnbox{display:none;background:#3a1414;border:1px solid #b91c1c;border-radius:12px;padding:12px 16px;margin-top:12px;color:#fecaca}
</style></head><body><div class="wrap">
<header class="hero">
<img class="avatar" src="/assets/avatar.png" alt="Abid Grow More">
<div>
<h1>🎬 <span>Abid Grow More CineForge</span></h1>
<p class="owner">Abid Grow More <small>· Founder &amp; Creator</small></p>
</div>
</header>
<p class="sub">HD Video Maker <b id="ver">v__VERSION__</b> — script, voiceover, motion graphics, infographics, captions aur thumbnail, sab ek jagah. Free resources only, aap ke apne laptop par.</p>
<div class="steps"><span>1️⃣ Script dein</span><span>→</span><span>2️⃣ Voiceover dein</span><span>→</span><span>3️⃣ Editing style chunein</span><span>→</span><span>▶ Generate — baaki sab auto</span></div>
__FFMPEG_WARNING__
<div class="chips"><span>🇬🇧 English</span><span>🇪🇸 Spanish</span><span>🇩🇪 German</span><span>🎙️ Male/Female voice</span><span>📺 1920×1080 HD</span><span>📦 Batch queue</span><span>🆓 Free only</span></div>

<div class="card">
<h3 style="margin-top:0">1️⃣ Script dein</h3>
<p><small>Pictures team ne <b>nahi</b> deni — visuals, characters, charts, captions aur thumbnail tool khud banayega. Aap bas script, voiceover aur style dein.</small></p>
<div class="grid">
<div class="full"><label>Video title (khaali chhorein to script se khud ban jayega)</label><input id="topic" placeholder="e.g. 98-1 Senate Vote Shocks Washington" oninput="thumbSuggest()"></div>
<div class="full"><label>Script paste karein — ya .txt file select karein</label><textarea id="script" style="min-height:170px" placeholder="Yahan poori script paste karein…"></textarea>
<input type="file" id="scriptfile" accept=".txt,text/plain" onchange="scriptFileChosen(this)" style="margin-top:8px"></div>
</div></div>

<div class="card">
<h3 style="margin-top:0">2️⃣ Voiceover dein</h3>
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

<div class="card"><h3 style="margin-top:0">3️⃣ Editing style chunein</h3>
<div class="presets">
<label class="preset"><input type="radio" name="preset" value="bible" checked onchange="presetChanged()"><b>📖 Bible / Faith</b><small>Parchment background, illustrated characters, bara handwritten text, scripture reference, chapters file.</small></label>
<label class="preset"><input type="radio" name="preset" value="warning" onchange="presetChanged()"><b>⚠️ Warning Listicle</b><small>Beige style, laal robe wala character, "NEVER" thumbnail, watermark, numbered warnings.</small></label>
<label class="preset"><input type="radio" name="preset" value="politics" onchange="presetChanged()"><b>🗞️ US Politics</b><small>Newspaper slides, highlighter headline, seat charts, map, document stamp, sources file.</small></label>
<label class="preset"><input type="radio" name="preset" value="general" onchange="presetChanged()"><b>🎬 General</b><small>Dark motion graphics, har niche ke liye.</small></label>
</div>
<div class="warnbox" id="factwarn">⚠️ <b>FACT-CHECK LAZMI HAI:</b> Politics preset mein tool script aur charts bana dega, lekin har number, date aur khabar publish karne se pehle apne verified source se check karein. Ghalat khabar channel ko nuqsan de sakti hai. Output mein <b>sources.txt</b> checklist milegi.</div>
<p style="margin-top:16px"><button id="go" onclick="generate()" style="font-size:19px;padding:14px 34px">▶ Video Banao</button>
<button class="alt" onclick="demo()">Demo (1 minute test)</button></p>
<small>Bas yehi 3 steps hain. Lambi video render honay mein waqt lagega — pehle Demo se test kar lein.</small>
<details style="margin-top:16px"><summary style="cursor:pointer;font-weight:700">⚙️ Advanced options (optional — zaroorat nahi)</summary>
<div class="grid" style="margin-top:12px">
<div class="full"><label>Thumbnail text (3–5 words) — khaali chhorein to tool khud bana dega</label><input id="thumb_text" maxlength="60" placeholder="e.g. NEVER DO THIS!"><small id="thumbsug" style="display:block;margin-top:6px"></small></div>
<div><label>Niche</label><input id="niche" placeholder="e.g. documentary, history, tech, health"></div>
<div><label>Channel name (output folder)</label><input id="channel" placeholder="e.g. Ocean Facts EN"></div>
<div><label>Target length (sirf auto-script ke liye)</label><select id="minutes"><option>8</option><option selected>10</option><option>15</option><option>20</option><option>25</option></select></div>
<div><label>Style color</label><input id="color" type="color" value="#7c3aed"></div>
<div class="full"><label>Reference images (bilkul optional — na dein to tool apne visuals use karega)</label><input id="refs" type="file" accept="image/*" multiple></div>
<label class="check"><input type="checkbox" id="burn" checked> Captions video mein burn karein (Politics mein default off)</label>
<label class="check"><input type="checkbox" id="watermark"> Thumbnail par mera avatar/logo watermark lagayein</label>
<label class="check"><input type="checkbox" id="nvenc"> Nvidia GPU render (NVENC) — fail ho to CPU par auto-switch</label>
</div></details>
</div>

<div class="card"><h3 style="margin-top:0">🔑 Settings — Free API Keys (optional)</h3>
<p><small>Tool bina key ke bhi poora chalta hai. Behtar AI script ke liye apni <b>free</b> key yahan ek dafa paste kar dein — key sirf aap ke laptop ki <b>.env</b> file mein save hogi, kahin bheji nahi jati, aur dobara screen par show bhi nahi hoti.<br>
Free key yahan se milegi: <a href="https://aistudio.google.com/apikey" target="_blank" style="color:#c4b5fd">Google Gemini</a> ·
<a href="https://console.groq.com/keys" target="_blank" style="color:#c4b5fd">Groq</a> ·
<a href="https://www.pexels.com/api/" target="_blank" style="color:#c4b5fd">Pexels (stock photos)</a></small></p>
<div class="grid">
<div><label>Gemini API key <span id="st-gemini"></span></label><input id="key-gemini" type="password" placeholder="AIza…"></div>
<div><label>Groq API key <span id="st-groq"></span></label><input id="key-groq" type="password" placeholder="gsk_…"></div>
<div><label>Pexels API key <span id="st-pexels"></span></label><input id="key-pexels" type="password" placeholder="Pexels key"></div>
<div style="align-self:end"><button class="alt" onclick="saveKeys()">💾 Keys Save Karein</button></div>
</div><p id="keymsg"><small></small></p></div>

<div class="card"><h3 style="margin-top:0">🔄 Update — poori zip dobara nahi!</h3>
<p><small>Abhi aap ka version: <b id="ver2">v__VERSION__</b>. Naya version aaye to tool GitHub se khud bata dega aur ek click mein update ho jayega — poori zip dobara download/extract nahi karni. Muse kabhi chhoti update file bheje to woh bhi neeche se lag sakti hai. <b>Aap ki videos, API keys aur avatar mehfooz rahenge.</b></small></p>
<div class="grid">
<div><label>GitHub repo (public) — format: username/repo</label><input id="ghrepo" value="craftpro185-coder/abid-grow-more-cineforge" placeholder="username/repo"></div>
<div style="align-self:end"><button class="alt" onclick="saveRepo()">💾 Repo Save Karein</button>
<button class="alt" onclick="checkUpdate(true)">🔍 Update check karein</button></div>
</div>
<p id="ghmsg"><small>Tool khulte hi GitHub repo se khud update check kar lega aur sirf batayega — code tabhi badlega jab aap khud "Update karein" dabayenge. Repo pehle se set hai, aap ko kuch type nahi karna. Koi GitHub password/token kabhi nahi manga jayega.</small></p>
<p id="ghbtn" style="display:none"><button onclick="githubUpdate()">⬆️ Update karein (confirm)</button></p>
<hr style="border-color:var(--line)">
<p><small><b>Manual tareeqa (fallback):</b> Muse ki bheji hui chhoti update file yahan se bhi laga sakte hain.</small></p>
<div class="grid">
<div><label>Update file (.zip) select karein</label><input id="updfile" type="file" accept=".zip"></div>
<div style="align-self:end"><button class="alt" onclick="applyUpdate()">⬆️ Update file lagayein</button></div>
</div><p id="updmsg"><small></small></p></div>

<div class="card"><h3 style="margin-top:0">📦 Batch Queue (team / multi-channel)</h3>
<p><small>CSV paste karein — har row ek video, ek ke baad ek render hogi, output har channel ke alag folder mein. 3-step batch: columns script_file,voiceover_file,preset,title — files tool ke folder ya uploads folder mein rakhein. Purane columns (topic,language,voice,length,channel) bhi chalte hain.</small></p>
<textarea id="csv" placeholder="topic,language,voice,length,channel&#10;Ocean Mysteries,en,male,10,Ocean Facts EN&#10;Misterios del océano,es,female,8,Ocean Facts ES"></textarea>
<p><button class="alt" onclick="batch()">Batch Start Karein</button></p></div>

<p id="status"></p><div id="barwrap"><div id="bar"></div></div><div id="log"></div><div id="result"></div>
</div>
<script>
const $=id=>document.getElementById(id);
function selectedPreset(){return document.querySelector('input[name=preset]:checked').value;}
function presetChanged(){const p=selectedPreset();$('factwarn').style.display=p==='politics'?'block':'none';$('burn').checked=(p!=='politics');thumbSuggest();}
let thumbTimer=null;
function thumbSuggest(){clearTimeout(thumbTimer);thumbTimer=setTimeout(async()=>{const t=$('topic').value.trim();if(!t){$('thumbsug').textContent='';return;}try{const r=await fetch('/api/thumb-suggestion?preset='+selectedPreset()+'&topic='+encodeURIComponent(t));const j=await r.json();if(j.suggestion)$('thumbsug').innerHTML='💡 Auto suggestion: <b>'+j.suggestion+'</b> — pasand ho to khaali chhor dein, tool yehi lagayega. Apna text likhna ho to sirf 3–5 bare alfaaz likhein, poora title nahi.';}catch(e){}},450);}
function showLog(lines){const el=$('log');el.style.display='block';el.textContent=lines.join('\n');el.scrollTop=el.scrollHeight;
  $('status').style.display='block';$('barwrap').style.display='block';
  let pct=5;const m=lines.join('\n').match(/Scene (\d+)\/(\d+) render/g);
  if(m){const last=m[m.length-1].match(/Scene (\d+)\/(\d+)/);pct=25+Math.round(70*last[1]/last[2]);}
  if(lines.some(l=>l.includes('Done!')))pct=100;
  $('bar').style.width=pct+'%';$('status').textContent='⏳ Kaam ho raha hai… '+pct+'% — '+(lines[lines.length-1]||'');}
async function poll(job){
  while(true){
    const r=await fetch('/api/job/'+job);const j=await r.json();showLog(j.log);
    if(j.status==='done'){$('status').textContent='✅ Mukammal! Video tayyar hai.';$('bar').style.width='100%';renderResult(j.result);$('go').disabled=false;return;}
    if(j.status==='error'){$('status').textContent='❌ Error: '+j.error;showLog(j.log.concat(['❌ '+j.error]));$('go').disabled=false;return;}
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
  $('go').disabled=true;$('result').innerHTML='';
  const payload={topic:$('topic').value,niche:$('niche').value,channel:$('channel').value||'My Channel',
    preset:selectedPreset(),language:$('language').value,voice:$('voice').value,minutes:parseFloat($('minutes').value),
    color:$('color').value,thumb_text:$('thumb_text').value,script:$('script').value,burn_captions:$('burn').checked,
    use_nvenc:$('nvenc').checked,avatar_watermark:$('watermark').checked,demo:!!demoMode,ref_images_b64:await readRefs(),voiceover_b64:demoMode?null:await readVoiceover()};
  const r=await fetch('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();if(!r.ok){alert('❌ '+j.error);$('go').disabled=false;return;}poll(j.job);
}
function demo(){generate(true);}
async function loadKeys(){
  const r=await fetch('/api/settings');const j=await r.json();
  for(const k of ['gemini','groq','pexels'])
    $('st-'+k).textContent=j[k]?'✅ lagi hui hai':'(nahi lagi)';
}
async function saveKeys(){
  const payload={gemini:$('key-gemini').value,groq:$('key-groq').value,pexels:$('key-pexels').value};
  const r=await fetch('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const j=await r.json();
  $('keymsg').innerHTML='<small>'+(r.ok?'✅ Keys save ho gayin. Ab AI script mode active hai.':'❌ '+j.error)+'</small>';
  if(r.ok){for(const k of ['gemini','groq','pexels'])$('key-'+k).value='';const dz=$('vodrop');if(dz){['dragover','dragenter'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='var(--acc2)';}));['dragleave','drop'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.style.borderColor='';}));dz.addEventListener('drop',e=>{const f=e.dataTransfer.files[0];if(f){const dt=new DataTransfer();dt.items.add(f);$('voiceover').files=dt.files;voiceChosen($('voiceover'));}});}
loadKeys();}
}
loadKeys();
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
  $('go').disabled=true;$('result').innerHTML='';
  const r=await fetch('/api/batch',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({csv:$('csv').value,use_nvenc:$('nvenc').checked})});
  const j=await r.json();if(!r.ok){alert('❌ '+j.error);$('go').disabled=false;return;}poll(j.job);
}
</script></body></html>"""



def ffmpeg_warning_html():
    """FFmpeg na ho to homepage par saaf Roman Urdu warning banner."""
    try:
        if cineforge.ffmpeg_available():
            return ""
    except Exception:
        return ""
    return ('<div class="ffmpegwarn">⚠️ FFmpeg nahi hai — video nahi banegi. '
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
                    return self._send(400, {"error": "CSV mein preset ghalat hai. Sirf bible, warning, politics ya general likhein."})
            return self._send(200, {"job": start_job("batch", payload)})
        return self._send(404, {"error": "not found"})


def main():
    parser = argparse.ArgumentParser(description="Abid Grow More CineForge")
    parser.add_argument("--demo", action="store_true", help="short test render, no UI")
    parser.add_argument("--preset", default="general",
                        choices=["general", "bible", "warning", "politics"],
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
        }
        result = cineforge.generate({
            "topic": demo_topics[args.preset],
            "niche": "documentary", "language": "en", "voice": "male",
            "minutes": 10, "channel": "Demo Channel", "color": "#7c3aed",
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
