#!/usr/bin/env python3
"""
Abid Grow More CineForge — HD Video Maker (v3.0.1)
Core pipeline: script -> voiceover -> motion-graphic scenes -> captions
-> thumbnails -> 1920x1080 MP4 render with FFmpeg.

Free resources only:
- edge-tts for voiceover (no API key)
- Pillow for scene cards / infographics / thumbnails (local, unlimited)
- FFmpeg for Ken Burns motion, transitions and rendering (local, unlimited)
- OPTIONAL free-tier LLM (Gemini / Groq) using the USER'S OWN key in .env
- OPTIONAL Pexels free key for stock photos
No keys are embedded in this code. Never share your keys with anyone.
"""
import asyncio
import base64
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import textwrap
import time
import traceback
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE_DIR = Path(__file__).resolve().parent
BRAND = "Abid Grow More CineForge"

# ------------------------------------------------- character sprites (v2.2)
# AI-illustrated characters, transparent PNG. GitHub par binary nahi ja
# sakta is liye har sprite assets/characters/<name>.png.b64 (text) mein bhi
# hai; PNG na ho to b64 se khud ban jata hai (avatar wala hi tareeqa).
_SPRITE_CACHE = {}

def _load_sprite(name):
    if name in _SPRITE_CACHE:
        return _SPRITE_CACHE[name]
    folder = BASE_DIR / "assets" / "characters"
    png = folder / f"{name}.png"
    if not png.is_file():
        encoded = folder / f"{name}.png.b64"
        if encoded.is_file():
            try:
                folder.mkdir(parents=True, exist_ok=True)
                png.write_bytes(base64.b64decode(
                    "".join(encoded.read_text(encoding="ascii").split())))
            except Exception:
                pass
    sprite = None
    if png.is_file():
        try:
            sprite = Image.open(png).convert("RGBA")
        except Exception:
            sprite = None
    _SPRITE_CACHE[name] = sprite
    return sprite

def _paste_sprite(img, name, cx, bottom, height, scale=1):
    """Sprite ko img par lagao: centre cx, neechay bottom, di gayi height.
    Coordinates logical hain; scale thumbnail supersample ke liye hai.
    Sprite na mile to False (caller drawn character use karega)."""
    sprite = _load_sprite(name)
    if sprite is None:
        return False
    h = max(10, int(height * scale))
    w = max(10, int(sprite.width * h / sprite.height))
    resized = sprite.resize((w, h), Image.LANCZOS)
    img.paste(resized, (int(cx * scale - w / 2), int(bottom * scale - h)),
              resized)
    return True


# ------------------------------------------------- scene panels (v2.3)
# AI-illustrated bundled panels (assets/panels/*.jpg + .jpg.b64 text for
# GitHub). Har preset ke 6 alag panels; scene keywords se choose hote hain
# aur consecutive scenes mein kabhi same panel repeat nahi hota.
_PANEL_CACHE = {}
PANEL_SETS = {
    "politics": ["politics-capitol", "politics-whitehouse", "politics-chamber",
                 "politics-map", "politics-document", "politics-port"],
    "bible": ["bible-desert", "bible-temple", "bible-sea",
              "bible-mountain", "bible-village", "bible-scroll"],
    "warning": ["bible-sea", "bible-desert", "bible-temple",
                "bible-scroll", "bible-village", "bible-mountain"],
    "general": ["bible-mountain", "politics-map", "bible-desert",
                "politics-port", "bible-village", "bible-sea"],
    "documentary": ["bible-temple", "bible-desert", "bible-village",
                    "bible-mountain", "bible-scroll", "bible-sea"],
    "finance": ["politics-capitol", "politics-map", "politics-port",
                "politics-document", "politics-whitehouse", "bible-village"],
    "health": ["bible-mountain", "bible-village", "bible-sea",
               "bible-desert", "bible-temple", "bible-scroll"],
    "story": ["bible-desert", "bible-mountain", "bible-sea",
              "bible-village", "bible-temple", "bible-scroll"],
}
PANEL_CAPTIONS = {
    "politics-capitol": "U.S. CAPITOL / WASHINGTON, D.C.",
    "politics-whitehouse": "THE WHITE HOUSE / WASHINGTON, D.C.",
    "politics-chamber": "THE CHAMBER / CAPITOL HILL",
    "politics-map": "ACROSS THE UNITED STATES",
    "politics-document": "THE OFFICIAL RECORD",
    "politics-port": "PORTS, FACTORIES & SUPPLY LINES",
    "bible-desert": "THE JOURNEY",
    "bible-temple": "A PLACE OF PRAYER",
    "bible-sea": "PEACE IN THE STORM",
    "bible-mountain": "THE VALLEY OF PROMISE",
    "bible-village": "AMONG THE PEOPLE",
    "bible-scroll": "THE WORD",
}
_PANEL_KEYWORDS = [
    ("politics-port", r"\b(port|ports|shipping|factory|factories|supply|container|containers|trade|tariff|tariffs|manufacturing|imports?|exports?)\b"),
    ("politics-whitehouse", r"\b(white house|president|presidential|oval office|executive order)\b"),
    ("politics-chamber", r"\b(senate|house of representatives|congress|chamber|vote|voted|voting|floor debate|lawmakers?)\b"),
    ("politics-document", r"\b(court|judge|gavel|document|documents|files?|law|bill|signed|signing|ruling|legal)\b"),
    ("politics-map", r"\b(map|states|across america|nationwide|cities|counties|districts?)\b"),
    ("politics-capitol", r"\b(capitol|washington|d\.c\.)\b"),
    ("bible-sea", r"\b(sea|storm|boat|waves?|water|shore|fishermen|fear|afraid|anxious|anxiety)\b"),
    ("bible-temple", r"\b(temple|church|prayer|pray|worship|altar|sacrifice)\b"),
    ("bible-scroll", r"\b(scroll|scripture|word of god|bible|read|reading|verse|promise|promises)\b"),
    ("bible-mountain", r"\b(mountain|valley|river|hills?|shepherd|pasture|rest|peace)\b"),
    ("bible-village", r"\b(village|town|market|people|neighbours?|neighbors?|family|home|daily|every day)\b"),
    ("bible-desert", r"\b(desert|wilderness|road|journey|walk|walking|path|alone|waiting|wait|silence|silent)\b"),
]

def _load_panel(name):
    if name in _PANEL_CACHE:
        return _PANEL_CACHE[name]
    folder = BASE_DIR / "assets" / "panels"
    jpg = folder / f"{name}.jpg"
    if not jpg.is_file():
        encoded = folder / f"{name}.jpg.b64"
        if encoded.is_file():
            try:
                folder.mkdir(parents=True, exist_ok=True)
                jpg.write_bytes(base64.b64decode(
                    "".join(encoded.read_text(encoding="ascii").split())))
            except Exception:
                pass
    panel = None
    if jpg.is_file():
        try:
            panel = Image.open(jpg).convert("RGB")
        except Exception:
            panel = None
    _PANEL_CACHE[name] = panel
    return panel

def _choose_panel(scene, preset, index, previous=""):
    """Keyword match pehle, warna rotation; pichla panel kabhi repeat nahi."""
    allowed = PANEL_SETS.get(preset, PANEL_SETS["general"])
    text = ((scene.get("narration") or "") + " " +
            (scene.get("headline") or scene.get("title") or "")).lower()
    chosen = ""
    for name, pattern in _PANEL_KEYWORDS:
        if name in allowed and re.search(pattern, text):
            chosen = name
            break
    if not chosen or chosen == previous:
        start = index % len(allowed)
        for step in range(len(allowed)):
            cand = allowed[(start + step) % len(allowed)]
            if cand != previous and cand != chosen:
                chosen = cand
                break
    return chosen

def _display_channel(channel):
    name = str(channel or "").strip()
    if name.lower() in ("", "my channel", "demo channel", "channel",
                        "untitled", "my-channel"):
        return ""
    return name


VOICES = {
    ("en", "male"): "en-US-ChristopherNeural",
    ("en", "female"): "en-US-AriaNeural",
    ("es", "male"): "es-ES-AlvaroNeural",
    ("es", "female"): "es-ES-ElviraNeural",
    ("de", "male"): "de-DE-ConradNeural",
    ("de", "female"): "de-DE-KatjaNeural",
}
WORDS_PER_MINUTE = {"en": 145, "es": 150, "de": 135}


def _find_tool(name):
    """Pehle tool ke apne bin/ folder mein dekho (setup.bat wahan FFmpeg
    download karta hai), phir system PATH mein."""
    local = BASE_DIR / "bin" / (name + (".exe" if os.name == "nt" else ""))
    if local.exists():
        return str(local)
    return shutil.which(name) or name


FFMPEG = _find_tool("ffmpeg")
FFPROBE = _find_tool("ffprobe")

FFMPEG_MISSING_MSG = (
    "FFmpeg nahi hai — tool band karke setup chalaye, "
    "woh khud download kar dega. Tareeqa: browser aur kaali window band "
    "karein, tool ke folder mein setup par double-click karein, setup "
    "mukammal honay dein (internet on rakhein), phir start dobara chalayein.")


def ffmpeg_available():
    """FFmpeg + FFprobe dono mojood hain? Har dafa fresh check, taake
    setup ke baad (tool restart par) sahi jawab mile."""
    for name in ("ffmpeg", "ffprobe"):
        local = BASE_DIR / "bin" / (name + (".exe" if os.name == "nt" else ""))
        if not (local.exists() or shutil.which(name)):
            return False
    return True


# ---------------------------------------------------------------- utilities
def load_env():
    """Load simple KEY=VALUE pairs from .env next to this file (if present)."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def slugify(text, fallback="video"):
    text = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip()).strip("-").lower()
    return (text[:60] or fallback)


def run(cmd, cwd=None):
    """Run a command, raising with useful output on failure."""
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-2000:]
        raise RuntimeError(f"Command failed: {' '.join(map(str, cmd[:4]))}...\n{tail}")
    return proc


def probe_duration(path):
    out = run([
        FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ]).stdout.strip()
    return float(out)


def probe_video_duration(path):
    """Sirf video stream ki duration (audio lambi ho to format dhoka deta hai)."""
    out = run([
        FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ]).stdout.strip()
    return float(out)


def find_font(bold=True):
    candidates = []
    if os.name == "nt":  # Windows
        win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates += [win / ("arialbd.ttf" if bold else "arial.ttf"),
                       win / ("segoeuib.ttf" if bold else "segoeui.ttf")]
    candidates += [
        Path("/usr/share/fonts/truetype/dejavu/") / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
    ]
    for c in candidates:
        if Path(c).exists():
            return str(c)
    return None


def font(size, bold=True):
    path = find_font(bold)
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


FONT_STYLES = {
    # style: (Windows candidates, Linux candidates)
    "hand": (["comicbd.ttf", "comic.ttf", "segoeprb.ttf", "segoepr.ttf"],
             ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"]),
    "serif": (["georgiab.ttf", "georgia.ttf", "timesbd.ttf", "times.ttf"],
              ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
               "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"]),
    "condensed": (["impact.ttf", "arialnb.ttf", "ariblk.ttf", "arialbd.ttf"],
                  ["/usr/share/fonts/truetype/noto/NotoSans-CondensedExtraBold.ttf",
                   "/usr/share/fonts/truetype/noto/NotoSans-CondensedBold.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]),
    "mono": (["courbd.ttf", "cour.ttf"],
             ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]),
    "sans": (["segoeuib.ttf", "segoeui.ttf", "arialbd.ttf", "arial.ttf"],
             ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]),
}

def font_style(size, style="sans", bold=True):
    """Cross-platform font lookup with safe fallback (never crashes)."""
    win_names, linux_paths = FONT_STYLES.get(style, FONT_STYLES["sans"])
    candidates = []
    if os.name == "nt":
        win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        # bold pehle, phir regular — dono try karo
        candidates += [win / n for n in win_names]
    candidates += [Path(x) for x in linux_paths]
    if not bold:
        candidates = list(reversed(candidates))
    for c in candidates:
        try:
            if Path(c).exists():
                return ImageFont.truetype(str(c), size)
        except Exception:
            continue
    return font(size, bold)


def hex_to_rgb(value, default=(124, 58, 237)):
    try:
        value = value.lstrip("#")
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def wrap(draw, text, fnt, max_width):
    lines = []
    for para in (text or "").split("\n"):
        words, cur = para.split(), ""
        for w in words:
            trial = (cur + " " + w).strip()
            if draw.textlength(trial, font=fnt) <= max_width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


# ------------------------------------------------------------------- script
# Built-in "basic mode" generator. It produces a structured, presentable
# script in en/es/de without any key. It is NOT a real AI writer: for
# publish-quality scripts add a free Gemini/Groq key in .env, or paste
# your own script in the UI (best quality, zero cost).
TEMPLATES = {
    "en": {
        "hook": "What if everything you thought you knew about {topic} was only half the story? In the next few minutes, we break it down step by step, with clear examples you can actually use.",
        "intro": "Welcome back. Today we are exploring {topic}, a subject that matters in {niche} more than most people realise. Stay with me, because the most surprising part comes near the end.",
        "point_title": "Key point {n}",
        "point": "Here is key point number {n} about {topic}. Look at the evidence carefully, compare it with what you already know, and notice the pattern that keeps repeating. Small details like this are exactly what separate a guess from a real understanding, and they change how you should think about the whole subject.",
        "example": "Let us make this practical with an example. Imagine applying this idea about {topic} in real life. At first it looks simple, but the results compound over time, and that is why experienced people in {niche} pay so much attention to it.",
        "summary": "So let us recap {topic}. We covered the background, the key points, and a practical example. If you remember only three things, remember the pattern, the evidence, and the next step you can take today.",
        "outro": "Thanks for watching. If this helped you, subscribe for more videos like this, share it with someone who needs it, and tell us in the comments which part surprised you the most.",
        "titles": ["The Hook", "Introduction", "Going Deeper", "A Practical Example", "What Most People Miss", "Summary", "Final Thoughts"],
        "bullets": ["The main idea", "Why it matters", "What to watch for"],
    },
    "es": {
        "hook": "¿Y si todo lo que creías saber sobre {topic} fuera solo la mitad de la historia? En los próximos minutos lo explicamos paso a paso, con ejemplos claros que puedes aplicar.",
        "intro": "Bienvenidos de nuevo. Hoy exploramos {topic}, un tema que importa en {niche} más de lo que la mayoría imagina. Quédate hasta el final, porque la parte más sorprendente llega cerca del cierre.",
        "point_title": "Punto clave {n}",
        "point": "Este es el punto clave número {n} sobre {topic}. Observa la evidencia con cuidado, compárala con lo que ya sabes y nota el patrón que se repite. Detalles pequeños como este separan una suposición de una comprensión real y cambian la forma de pensar en todo el tema.",
        "example": "Hagámoslo práctico con un ejemplo. Imagina aplicar esta idea sobre {topic} en la vida real. Al principio parece simple, pero los resultados se acumulan con el tiempo, y por eso los expertos en {niche} le prestan tanta atención.",
        "summary": "Resumamos {topic}. Vimos el contexto, los puntos clave y un ejemplo práctico. Si recuerdas solo tres cosas, recuerda el patrón, la evidencia y el próximo paso que puedes dar hoy.",
        "outro": "Gracias por ver el video. Si te ayudó, suscríbete para ver más, compártelo con quien lo necesite y cuéntanos en los comentarios qué parte te sorprendió más.",
        "titles": ["El gancho", "Introducción", "En profundidad", "Un ejemplo práctico", "Lo que casi nadie nota", "Resumen", "Reflexión final"],
        "bullets": ["La idea principal", "Por qué importa", "Qué observar"],
    },
    "de": {
        "hook": "Was wäre, wenn alles, was du über {topic} zu wissen glaubtest, nur die halbe Geschichte wäre? In den nächsten Minuten erklären wir es Schritt für Schritt, mit klaren Beispielen zum Anwenden.",
        "intro": "Willkommen zurück. Heute geht es um {topic}, ein Thema, das in {niche} wichtiger ist, als die meisten denken. Bleib bis zum Ende dabei, denn der überraschendste Teil kommt gegen Schluss.",
        "point_title": "Kernpunkt {n}",
        "point": "Das ist Kernpunkt Nummer {n} zu {topic}. Schau dir die Belege genau an, vergleiche sie mit deinem Wissen und erkenne das Muster, das sich wiederholt. Kleine Details wie diese trennen eine Vermutung von echtem Verständnis und verändern den Blick auf das ganze Thema.",
        "example": "Machen wir es mit einem Beispiel praktisch. Stell dir vor, du wendest diese Idee zu {topic} im echten Leben an. Am Anfang wirkt es einfach, aber die Ergebnisse summieren sich mit der Zeit, und genau deshalb achten erfahrene Leute in {niche} so sehr darauf.",
        "summary": "Fassen wir {topic} zusammen. Wir haben Hintergrund, Kernpunkte und ein praktisches Beispiel besprochen. Wenn du dir nur drei Dinge merkst, dann das Muster, die Belege und den nächsten Schritt für heute.",
        "outro": "Danke fürs Zuschauen. Wenn dir das geholfen hat, abonniere den Kanal, teile das Video und schreib in die Kommentare, welcher Teil dich am meisten überrascht hat.",
        "titles": ["Der Einstieg", "Einführung", "Tiefer eintauchen", "Ein praktisches Beispiel", "Was die meisten übersehen", "Zusammenfassung", "Fazit"],
        "bullets": ["Die Hauptidee", "Warum es zählt", "Worauf zu achten ist"],
    },
}


def builtin_scenes(topic, niche, language, target_minutes, preset="general"):
    if preset in ("bible", "warning", "politics"):
        return preset_scenes(topic, niche, language, target_minutes, preset)
    t = TEMPLATES.get(language, TEMPLATES["en"])
    niche = niche or "this field"
    total_words = int(target_minutes * WORDS_PER_MINUTE.get(language, 145))
    scene_words = 40  # ~16 seconds of narration per scene
    count = max(4, min(120, round(total_words / scene_words)))
    scenes = []
    for i in range(count):
        if i == 0:
            title, text = t["titles"][0], t["hook"].format(topic=topic, niche=niche)
        elif i == 1:
            title, text = t["titles"][1], t["intro"].format(topic=topic, niche=niche)
        elif i == count - 1:
            title, text = t["titles"][6], t["outro"].format(topic=topic, niche=niche)
        elif i == count - 2:
            title, text = t["titles"][5], t["summary"].format(topic=topic, niche=niche)
        elif i % 4 == 3:
            title, text = t["titles"][3], t["example"].format(topic=topic, niche=niche)
        else:
            n = i - 1
            title = t["point_title"].format(n=n)
            text = t["point"].format(n=n, topic=topic, niche=niche)
        scenes.append({"title": title, "narration": text, "bullets": list(t["bullets"])})
    return scenes



# ------------------------------------------------------------------ presets
PRESETS = {
    "auto": {"label": "Auto (script se khud samjhe)"},
    "general": {"label": "General"},
    "bible": {"label": "Bible / Faith Teaching"},
    "warning": {"label": "Warning Listicle"},
    "politics": {"label": "News / US Politics Explainer"},
    "documentary": {"label": "Documentary / History"},
    "finance": {"label": "Finance / Business"},
    "health": {"label": "Health / Wellness"},
    "story": {"label": "Story / Motivation"},
    "whiteboard": {"label": "Handwritten Whiteboard"},
    "stick": {"label": "Stick Figure Story"},
}
PRESET_ALIASES = {"faith": "bible", "bible-faith": "bible", "listicle": "warning",
                  "us-politics": "politics", "news": "politics",
                  "history": "documentary", "business": "finance",
                  "money": "finance", "wellness": "health",
                  "motivation": "story", "handwritten": "whiteboard",
                  "white-board": "whiteboard", "stick-figure": "stick",
                  "stickfigure": "stick", "": "auto"}

# Universal style themes: rang + typography har style ki pehchan.
STYLE_THEMES = {
    "general":     {"accent": (124, 58, 237), "kicker": "THE FULL STORY", "font": "sans"},
    "documentary": {"accent": (196, 148, 58), "kicker": "DOCUMENTARY", "font": "serif"},
    "finance":     {"accent": (22, 163, 74),  "kicker": "MONEY & MARKETS", "font": "condensed"},
    "health":      {"accent": (13, 148, 136), "kicker": "HEALTH & WELLNESS", "font": "sans"},
    "story":       {"accent": (219, 112, 64), "kicker": "THE STORY", "font": "serif"},
    "bible":       {"accent": (196, 30, 42),  "kicker": "TODAY'S PROMISE", "font": "hand"},
    "warning":     {"accent": (196, 30, 42),  "kicker": "A BIBLICAL WARNING", "font": "condensed"},
    "politics":    {"accent": (196, 30, 42),  "kicker": "WASHINGTON, D.C.", "font": "serif"},
    "whiteboard":  {"accent": (24, 42, 92),   "kicker": "LET'S DRAW IT", "font": "hand"},
    "stick":       {"accent": (196, 30, 42),  "kicker": "THE STORY", "font": "sans"},
}

def normalize_preset(value):
    raw = str(value or "auto").strip().lower()
    if raw.startswith("custom:"):
        return "custom:" + re.sub(r"[^a-z0-9-]", "-", raw[7:]).strip("-")
    v = raw.replace("_", "-").replace(" ", "-")
    v = PRESET_ALIASES.get(v, v)
    if v not in PRESETS:
        raise ValueError("Style sirf auto, general, bible, warning, politics, "
                         "documentary, finance, health, story, whiteboard "
                         "ya stick ho sakta hai.")
    return v

_STYLE_KEYWORDS = [
    ("warning", r"\b(never do|dangerous things|warning|beware|funeral|signs you)\b"),
    ("bible", r"\b(god|jesus|bible|scripture|psalm|prayer|pray|faith|church|verse|lord|holy)\b"),
    ("politics", r"\b(senate|congress|president|white house|capitol|election|vote|voted|lawmakers?|washington)\b"),
    ("finance", r"\b(money|stock|stocks|market|invest|investment|business|economy|inflation|bank|profit|revenue|dollar|wealth|rich|finance)\b"),
    ("health", r"\b(health|doctor|diet|exercise|sleep|weight|vitamin|disease|heart|brain|nutrition|fitness|blood)\b"),
    ("documentary", r"\b(history|ancient|century|empire|war|king|queen|civilization|archaeolog|discovered|ruins|dynasty|revolution)\b"),
    ("story", r"\b(story|once upon|journey|dream|never gave up|motivation|success story|life of)\b"),
]

def suggest_style(text, topic=""):
    """Script/topic keywords se style khud choose karo (Auto mode)."""
    blob = ((topic or "") + " " + (text or "")[:4000]).lower()
    best, best_hits = "general", 0
    for style, pattern in _STYLE_KEYWORDS:
        hits = len(re.findall(pattern, blob))
        if hits > best_hits:
            best, best_hits = style, hits
    return best

_VISUAL_NOUNS = [
    (r"\b(port|shipping|container|factory|supply)\b", "container ship port"),
    (r"\b(senate|congress|capitol|vote|lawmaker|chamber)\b", "united states capitol"),
    (r"\b(white house|president)\b", "white house washington"),
    (r"\b(money|stock|market|invest|bank|dollar)\b", "stock market chart"),
    (r"\b(health|doctor|hospital|diet|exercise)\b", "doctor hospital patient"),
    (r"\b(ancient|empire|ruins|temple|king|war|history)\b", "ancient temple ruins"),
    (r"\b(god|prayer|bible|church|faith|storm|sea)\b", "sunrise mountain valley"),
    (r"\b(city|street|people|family|home)\b", "city street people"),
    (r"\b(mountain|river|forest|nature|ocean|sea)\b", "mountain river valley"),
    (r"\b(technology|computer|phone|internet|robot|ai)\b", "technology computer screen"),
    (r"\b(school|student|book|learn|education)\b", "library books shelves"),
    (r"\b(food|kitchen|cook|restaurant)\b", "kitchen cooking food"),
    (r"\b(deadline|clock|calendar|days left|running out)\b", "clock tower time"),
    (r"\b(document|documents|pages|files|court|judge|law|record)\b", "archive documents stack"),
    (r"\b(desert|sand|dunes)\b", "desert road dunes"),
    (r"\b(ocean|waves|beach|coast)\b", "ocean waves coast"),
]

def _visual_query(scene, preset, topic=""):
    """Rule engine: scene ke nouns se picture search query banao."""
    blob = ((scene.get("headline") or "") + " " +
            (scene.get("narration") or "")).lower()
    for pattern, query in _VISUAL_NOUNS:
        if re.search(pattern, blob):
            return query
    words = [w for w in re.findall(r"[a-z]{4,}", blob)
             if w not in ("this", "that", "with", "from", "they", "them",
                          "then", "when", "what", "your", "have", "will",
                          "about", "there", "their", "would", "could")]
    base = " ".join(words[:4]) or (topic or "cinematic landscape")
    return base + " cinematic"


SCRIPTURE_PLACEHOLDERS = ["Psalm 27:1", "Joshua 1:9", "Proverbs 3:5-6",
                          "Isaiah 41:10", "Romans 8:28", "Psalm 46:1",
                          "Philippians 4:13", "Jeremiah 29:11"]

# Basic-mode preset script structures. Ye template hai, publish se pehle
# apni script / free AI key se behtar karein aur references/facts check karein.
PRESET_TEMPLATES = {
 "bible": {
  "en": {
   "hook_t": "A Question For Your Heart", "hook": "Have you ever wondered why {topic} feels so hard, even when you are trying to do the right thing? Stay with me. In the next few minutes we will walk through simple, practical principles, one step at a time, and you will see a calmer way forward.",
   "point_t": "Principle {n}", "point": "Principle number {n} is this: slow down and remember who is with you. When {topic} fills your mind with noise, return to one clear truth, speak it out loud, and take the next small obedient step. You do not need to solve everything today. Faithfulness in the small step is where strength begins to grow.",
   "apply_t": "Walk It Out Today", "apply": "So how do you walk this out today? Start your morning with gratitude, read one short passage slowly, and write down one promise to carry with you. When pressure comes, pause, breathe, pray, and choose peace before you react. Small daily habits quietly build an unshakeable life.",
   "outro_t": "You Are Not Alone", "outro": "Remember, you are not walking through {topic} alone. Take today's principle, share this video with someone who needs encouragement, and subscribe for more calm, practical teaching every week. Write one word in the comments that describes what you are trusting God for today.",
   "bullets": ["Slow down", "Remember the promise", "Take one small step"]},
  "es": {
   "hook_t": "Una pregunta para tu corazón", "hook": "¿Alguna vez te has preguntado por qué {topic} se siente tan difícil, incluso cuando intentas hacer lo correcto? Quédate conmigo. Veremos principios sencillos y prácticos, paso a paso, para avanzar con calma.",
   "point_t": "Principio {n}", "point": "El principio número {n} es este: detente y recuerda quién está contigo. Cuando {topic} llene tu mente de ruido, vuelve a una verdad clara, dila en voz alta y da el siguiente paso pequeño. No tienes que resolver todo hoy.",
   "apply_t": "Vívelo hoy", "apply": "Empieza tu mañana con gratitud, lee un pasaje corto con calma y escribe una promesa para llevar contigo. Cuando venga la presión, pausa, respira, ora y elige la paz antes de reaccionar.",
   "outro_t": "No estás solo", "outro": "Recuerda, no caminas solo en {topic}. Comparte este video con alguien que necesite ánimo y suscríbete para recibir enseñanza práctica cada semana.",
   "bullets": ["Detente", "Recuerda la promesa", "Da un paso pequeño"]},
  "de": {
   "hook_t": "Eine Frage für dein Herz", "hook": "Hast du dich je gefragt, warum {topic} so schwer wirkt, selbst wenn du das Richtige tun willst? Bleib dabei. Wir gehen einfache, praktische Prinzipien Schritt für Schritt durch, damit du ruhiger weitergehen kannst.",
   "point_t": "Prinzip {n}", "point": "Prinzip Nummer {n} lautet: Werde langsamer und erinnere dich, wer bei dir ist. Wenn {topic} deinen Kopf mit Lärm füllt, kehre zu einer klaren Wahrheit zurück, sprich sie laut aus und geh den nächsten kleinen Schritt. Du musst heute nicht alles lösen.",
   "apply_t": "Heute leben", "apply": "Beginne den Morgen mit Dankbarkeit, lies einen kurzen Abschnitt langsam und schreibe eine Verheißung auf. Wenn Druck kommt, halte inne, atme, bete und wähle Frieden, bevor du reagierst.",
   "outro_t": "Du bist nicht allein", "outro": "Vergiss nicht, du gehst bei {topic} nicht allein. Teile dieses Video mit jemandem, der Ermutigung braucht, und abonniere den Kanal für ruhige, praktische Lehre jede Woche.",
   "bullets": ["Langsamer werden", "Verheißung erinnern", "Einen kleinen Schritt gehen"]}},
 "warning": {
  "en": {
   "hook_t": "{count} DANGEROUS Things", "hook": "This is a serious warning about {topic}. There are {count} dangerous patterns many people ignore until the damage is already done. Listen carefully, check your own life honestly, and do not skip the last one, because it is the one most people never see coming.",
   "point_t": "Warning {n}", "point": "Warning number {n}: pay attention to what looks harmless at first. In {topic}, small compromises grow quietly. What you tolerate today can shape your decisions tomorrow, so set a clear boundary now, before pressure makes the choice for you. Wisdom is seeing the danger early and turning away.",
   "apply_t": "What To Do Instead", "apply": "Instead, choose the safer path. Pray before you decide, ask a trusted person for counsel, and remove the trigger from your daily routine. You cannot always control what comes near you, but you can control what you allow to stay. Guard your heart with intention.",
   "outro_t": "Share This Warning", "outro": "If this warning about {topic} helped you, share it with someone you love and subscribe for more biblical warnings. In the comments, write a short prayer for protection, and read the other comments with kindness. Stay alert, stay humble, and stay close to God.",
   "bullets": ["See it early", "Set a boundary", "Turn away"]},
  "es": {
   "hook_t": "{count} cosas PELIGROSAS", "hook": "Esta es una advertencia seria sobre {topic}. Hay {count} patrones peligrosos que muchos ignoran hasta que el daño ya está hecho. Escucha con atención y no te saltes el último.",
   "point_t": "Advertencia {n}", "point": "Advertencia número {n}: presta atención a lo que al principio parece inofensivo. En {topic}, los pequeños compromisos crecen en silencio. Pon un límite claro ahora, antes de que la presión decida por ti.",
   "apply_t": "Qué hacer en su lugar", "apply": "Elige el camino más seguro. Ora antes de decidir, pide consejo a una persona de confianza y aleja el detonante de tu rutina diaria. Cuida tu corazón con intención.",
   "outro_t": "Comparte esta advertencia", "outro": "Si esta advertencia sobre {topic} te ayudó, compártela con alguien que amas y suscríbete. Escribe en los comentarios una oración corta de protección.",
   "bullets": ["Velo temprano", "Pon un límite", "Aléjate"]},
  "de": {
   "hook_t": "{count} GEFÄHRLICHE Dinge", "hook": "Dies ist eine ernste Warnung zu {topic}. Es gibt {count} gefährliche Muster, die viele ignorieren, bis der Schaden schon geschehen ist. Hör gut zu und überspringe den letzten Punkt nicht.",
   "point_t": "Warnung {n}", "point": "Warnung Nummer {n}: Achte auf das, was zuerst harmlos aussieht. Bei {topic} wachsen kleine Kompromisse leise. Setze jetzt eine klare Grenze, bevor der Druck für dich entscheidet.",
   "apply_t": "Was du stattdessen tun kannst", "apply": "Wähle den sichereren Weg. Bete vor der Entscheidung, bitte eine vertraute Person um Rat und entferne den Auslöser aus deinem Alltag. Bewache dein Herz bewusst.",
   "outro_t": "Teile diese Warnung", "outro": "Wenn dir diese Warnung zu {topic} geholfen hat, teile sie mit jemandem, den du liebst, und abonniere den Kanal. Schreibe ein kurzes Gebet um Schutz in die Kommentare.",
   "bullets": ["Früh erkennen", "Grenze setzen", "Abwenden"]}},
 "politics": {
  "en": {
   "hook_t": "The Number That Changed Everything", "hook": "The number is {number}, and it just changed the story on {topic}. In the next few minutes we will look at what actually happened, rewind the timeline, do the math behind the vote, and ask the one question nobody in Washington wants to answer out loud.",
   "point_t": "What Happened Next", "point": "Here is what happened next on {topic}. First came the announcement, then the reaction, and then the part most headlines skipped. Watch the sequence carefully, because in politics the order of events often matters as much as the events themselves. The dates and the count tell the real story.",
   "math_t": "Do The Math", "math": "Now do the math. A headline number only matters against the threshold it has to cross. Count the seats, count the votes still missing, and ask who actually holds the deciding vote. That is where the power is, and that is why both sides are fighting over a handful of names.",
   "next_t": "What Happens Next", "next": "So what happens next with {topic}? There are three realistic paths: it moves forward, it gets blocked, or it gets traded away in a bigger deal. Each path has a different winner, and the next deadline will tell us which one is real. Watch the calendar, not just the speeches.",
   "outro_t": "Your Forecast", "outro": "That is the full picture on {topic}, with the numbers on the table. Now it is your turn: what do you think happens next, and which number in this story matters most? Share your forecast in the comments, and check the sources listed in the description before you decide.",
   "bullets": ["The headline number", "The threshold", "Who decides"]},
  "es": {
   "hook_t": "El número que lo cambió todo", "hook": "El número es {number}, y acaba de cambiar la historia de {topic}. Veremos qué pasó, rebobinaremos la línea de tiempo, haremos las cuentas del voto y haremos la pregunta clave.",
   "point_t": "Qué pasó después", "point": "Esto es lo que pasó después con {topic}. Primero el anuncio, luego la reacción y después la parte que la mayoría de titulares omitió. El orden de los hechos importa tanto como los hechos.",
   "math_t": "Haz las cuentas", "math": "Ahora haz las cuentas. Un número solo importa frente al umbral que debe superar. Cuenta los escaños y los votos que faltan, y pregunta quién tiene el voto decisivo.",
   "next_t": "Qué sigue", "next": "¿Qué sigue con {topic}? Hay tres caminos realistas: avanza, se bloquea o se negocia en un acuerdo mayor. La próxima fecha límite dirá cuál es real.",
   "outro_t": "Tu pronóstico", "outro": "Ese es el panorama completo de {topic}. Ahora te toca a ti: ¿qué crees que pasará? Comparte tu pronóstico en los comentarios y revisa las fuentes de la descripción.",
   "bullets": ["El número principal", "El umbral", "Quién decide"]},
  "de": {
   "hook_t": "Die Zahl, die alles veränderte", "hook": "Die Zahl lautet {number}, und sie hat die Geschichte zu {topic} gerade verändert. Wir schauen, was passiert ist, spulen die Zeitleiste zurück, rechnen die Abstimmung nach und stellen die entscheidende Frage.",
   "point_t": "Was dann geschah", "point": "Das geschah als Nächstes bei {topic}. Zuerst die Ankündigung, dann die Reaktion und dann der Teil, den die meisten Schlagzeilen ausließen. Die Reihenfolge zählt oft so viel wie die Ereignisse selbst.",
   "math_t": "Rechne nach", "math": "Jetzt rechne nach. Eine Zahl zählt nur gegenüber der Schwelle, die sie erreichen muss. Zähle die Sitze und die fehlenden Stimmen und frage, wer die entscheidende Stimme hält.",
   "next_t": "Wie es weitergeht", "next": "Wie geht es mit {topic} weiter? Es gibt drei realistische Wege: Es geht voran, es wird blockiert oder in einem größeren Deal verhandelt. Die nächste Frist wird es zeigen.",
   "outro_t": "Deine Prognose", "outro": "Das ist das ganze Bild zu {topic}, mit den Zahlen auf dem Tisch. Jetzt bist du dran: Was passiert als Nächstes? Teile deine Prognose in den Kommentaren und prüfe die Quellen in der Beschreibung.",
   "bullets": ["Die Hauptzahl", "Die Schwelle", "Wer entscheidet"]}},
}


def _topic_numbers(topic):
    """Topic se sirf sanjeeda numbers: asal vote ya unit wala stat.
    Khali saal (2020) ya khali number kabhi headline number nahi."""
    out = []
    vote = _extract_vote(topic or "")
    if vote:
        out.append(vote["label"])
    stat = _extract_stat(topic or "")
    if stat and stat not in out:
        out.append(stat)
    return out

def _topic_count(topic, default=7):
    m = re.match(r"\s*(\d{1,2})\b", topic or "")
    return int(m.group(1)) if m else default


def preset_scenes(topic, niche, language, target_minutes, preset):
    tpl = PRESET_TEMPLATES[preset].get(language, PRESET_TEMPLATES[preset]["en"])
    total_words = int(target_minutes * WORDS_PER_MINUTE.get(language, 145))
    # Chhoti scenes: har layout takreeban 6-12 second narration.
    per_scene = 28 if preset == "politics" else 36
    count = max(5, min(120, round(total_words / per_scene)))
    vote = _extract_vote(topic)
    stat = _extract_stat(topic)
    number = vote["label"] if vote else stat
    fmt = {"topic": topic, "niche": niche or "",
           "number": number or "one decision",
           "count": _topic_count(topic)}
    scenes = []
    previous_panel = ""
    for i in range(count):
        n = max(1, i)
        f = dict(fmt, n=n)
        if i == 0:
            title, text = tpl["hook_t"], tpl["hook"]
        elif i == count - 1:
            title, text = tpl["outro_t"], tpl["outro"]
        elif preset == "politics" and i == count - 2:
            title, text = tpl["next_t"], tpl["next"]
        elif preset == "politics" and i % 4 == 3:
            title, text = tpl["math_t"], tpl["math"]
        elif preset != "politics" and i == count - 2:
            title, text = tpl["apply_t"], tpl["apply"]
        else:
            title, text = tpl["point_t"], tpl["point"]
        narration = text.format(**f)
        # Template ke placeholder number wale jumlay saaf karo jab asal
        # number mojood na ho (video mein placeholder kabhi nahi).
        if not number:
            narration = narration.replace(
                "The number is one decision, and it just changed the story on",
                "Something just changed the story on")
            narration = narration.replace(
                "El número es one decision, y acaba de cambiar la historia de",
                "Algo acaba de cambiar la historia de")
            narration = narration.replace(
                "Die Zahl lautet one decision, und sie hat die Geschichte zu",
                "Etwas hat die Geschichte gerade verändert:")
        headline = title.format(**f)
        if preset == "politics" and i == 0 and not number:
            headline = _shorten_phrase(topic, max_words=9) or "What Happened in Washington"
        scene = {"title": headline, "headline": headline,
                 "narration": narration, "bullets": list(tpl["bullets"]),
                 "preset": preset}
        if preset in ("bible", "warning"):
            scene["kicker"] = "A BIBLICAL WARNING" if preset == "warning" else "TODAY'S PROMISE"
        if preset == "politics":
            scene["kicker"] = ["WASHINGTON, D.C.", "WHAT HAPPENED",
             "THE DETAILS", "THE TIMELINE", "WHAT COMES NEXT",
             "ACROSS AMERICA", "THE REACTION", "THE DEADLINE"][i % 8]
            if vote and i in (0, 3):
                scene["vote"] = vote
                scene["big_number"] = vote["label"]
                scene["highlight"] = vote["label"]
                scene["data_type"] = "house_dots" if vote["chamber"] == "house" else "senate_dots"
            elif stat and i == 0:
                scene["big_number"] = stat
                scene["data_type"] = "big_stat"
            else:
                scene["data_type"] = ["timeline", "map", "document",
                                      "quote", "clock", "map"][i % 6]
        scene["panel"] = _choose_panel(scene, preset, i, previous_panel)
        previous_panel = scene["panel"]
        scenes.append(scene)
    return scenes

_SCRIPTURE_RE = re.compile(
    r"\b(Genesis|Exodus|Psalms?|Proverbs|Ecclesiastes|Isaiah|Jeremiah|"
    r"Matthew|Mark|Luke|John|Romans|Hebrews|James|Revelation|"
    r"1\s?Corinthians|2\s?Corinthians|Galatians|Ephesians|Philippians)"
    r"\s+\d{1,3}:\d{1,3}(?:\s*[-–]\s*\d{1,3})?", re.I)


def enrich_scenes(scenes, preset, topic):
    """Har scene ko saaf headline, key points, panel aur sirf asal
    numbers/charts do. Placeholder text video mein kabhi nahi jata:
    source sirf script se, reference sirf script se, vote chart sirf
    asal vote pattern par."""
    previous_panel = ""
    topic_vote = _extract_vote(topic)
    for i, s in enumerate(scenes):
        text = s.get("narration", "")
        # headline hamesha saaf mukammal phrase
        raw_head = s.get("headline") or s.get("title") or ""
        if (not raw_head or len(raw_head.split()) < 3 or
                raw_head.rstrip().endswith(("…", "...")) or
                "[" in raw_head):
            s["headline"] = _clean_headline(text, topic, raw_head)
        else:
            s["headline"] = _shorten_phrase(raw_head, max_words=11)
        s["title"] = s["headline"]
        if not [b for b in s.get("bullets", []) if b]:
            s["bullets"] = _key_points(text, s["headline"])
        s["preset"] = preset
        # scripture reference sirf script mein ho to
        ref_match = _SCRIPTURE_RE.search(text)
        if ref_match:
            s["reference"] = ref_match.group(0)
        elif s.get("reference") in SCRIPTURE_PLACEHOLDERS:
            s.pop("reference", None)
        # source sirf script se
        src = re.search(r"[Ss]ource:\s*([^\n.]{3,60})", text)
        if src:
            s["source"] = "Source: " + src.group(1).strip()
        elif "verified source" in str(s.get("source", "")):
            s.pop("source", None)
        # portrait name sirf script/title mein asal naam ho to
        if not s.get("portrait_name"):
            named = re.search(
                r"\b(President|Senator|Speaker|Governor|Judge|Secretary|"
                r"Representative)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)",
                text + " " + (topic or ""))
            if named:
                s["portrait_name"] = named.group(2)
                s["portrait_title"] = named.group(1).upper()
        if preset in ("bible", "warning"):
            s.setdefault("kicker", "A BIBLICAL WARNING" if preset == "warning"
                         else "TODAY'S PROMISE")
            if "VERSE CHECK" in str(s.get("kicker", "")):
                s["kicker"] = "A BIBLICAL WARNING"
        if preset == "politics":
            vote = _extract_vote(text) or (topic_vote if i == 0 else None)
            stat = _extract_stat(text)
            low = text.lower()
            if vote:
                s["vote"] = vote
                s["big_number"] = vote["label"]
                s["highlight"] = vote["label"]
                # dots aur bars alternate karo jab vote dobara aaye
                s["data_type"] = ("house_dots" if vote["chamber"] == "house"
                                  else "senate_dots")
            elif stat:
                s["big_number"] = stat
                s["highlight"] = stat
                s["data_type"] = "big_stat"
                s.pop("vote", None)
            else:
                s.pop("vote", None)
                if "[" in str(s.get("big_number", "")) or _is_year(
                        str(s.get("big_number", "")).strip()):
                    s.pop("big_number", None)
                if re.search(r"\b(deadline|clock|hours left|runs out|expires)\b", low):
                    s["data_type"] = "clock"
                elif re.search(r"\b(map|states|across america|nationwide)\b", low):
                    s["data_type"] = "map"
                elif re.search(r"\b(document|files?|court|judge|gavel|signed|law)\b", low):
                    s["data_type"] = "document"
                elif s.get("data_type") in ("house_dots", "senate_dots",
                                            "vote_bars", "big_number",
                                            "big_stat", "seat_dots", None, ""):
                    s["data_type"] = ["timeline", "map", "document",
                                      "quote"][i % 4]
            if not s.get("kicker") or "BREAKING VOTE" in str(s["kicker"]):
                s["kicker"] = ["WASHINGTON, D.C.", "WHAT HAPPENED",
                               "THE DETAILS", "THE TIMELINE",
                               "WHAT COMES NEXT", "ACROSS AMERICA"][i % 6]
            if s.get("highlight") and s["highlight"].lower() not in \
                    (s["headline"] + " " + text).lower():
                s["highlight"] = ""
        if preset != "politics" and not s.get("data_type"):
            stat = _extract_stat(text)
            if stat:
                s["big_number"] = stat
                s["data_type"] = "big_stat"
            else:
                # har scene mein visual element lazmi (quote/timeline/map)
                low2 = text.lower()
                if re.search(r"\b(map|states|across|nationwide|journey|road)\b", low2):
                    s["data_type"] = "map"
                elif re.search(r"\b(first|then|next|finally|years|history|began)\b", low2):
                    s["data_type"] = "timeline"
                else:
                    s["data_type"] = ["quote", "timeline", "quote", "map"][i % 4]
        # universal visual plan (AI brain fields, rule engine se bhare)
        theme = STYLE_THEMES.get(preset, STYLE_THEMES["general"])
        if preset not in ("bible", "warning", "politics"):
            s.setdefault("kicker", theme["kicker"])
        if not s.get("image_search_query"):
            s["image_search_query"] = _visual_query(s, preset, topic)
        if not s.get("ai_image_prompt"):
            s["ai_image_prompt"] = (
                (s.get("headline") or "") + ", " +
                s["image_search_query"] +
                ", bright cinematic wide shot, rich detail, clear subject, "
                "daylight, no text, no words, no watermark, not dark")
        if not s.get("visual_type"):
            if s.get("vote") or s.get("data_type") in (
                    "house_dots", "senate_dots", "vote_bars", "big_stat"):
                s["visual_type"] = "chart"
            elif s.get("data_type") == "map":
                s["visual_type"] = "map"
            elif s.get("data_type") == "quote":
                s["visual_type"] = "quote"
            else:
                s["visual_type"] = "photo"
        if s.get("vote"):
            s["chart_data"] = {"yes": s["vote"]["yes"], "no": s["vote"]["no"],
                               "chamber": s["vote"]["chamber"]}
        if not s.get("lower_third"):
            s["lower_third"] = s.get("portrait_name") or ""
        s["panel"] = _choose_panel(s, preset, i, previous_panel)
        previous_panel = s["panel"]
    return scenes

def preset_llm_instruction(preset):
    return {
        "bible": "Style: calm Bible/faith teaching. Hook question, numbered principles/habits, include a scripture reference placeholder in each scene title area, closing encouragement + subscribe CTA. Chapters-friendly scene titles.",
        "warning": "Style: solemn numbered-warning listicle. 'N DANGEROUS things' hook, scripture anchor, numbered warnings, closing prayer/share CTA.",
        "politics": "Style: US politics numbers explainer. Number-led hook, timeline rewind, vote/seat math, what-next paths, open question comment prompt. ONLY use facts/numbers given in the topic; mark anything uncertain as [FACT CHECK].",
        "documentary": "Style: documentary/history narration. Vivid scenes, timeline, places and people, wonder and evidence.",
        "finance": "Style: finance/business explainer. Clear numbers only when given, practical lessons, no financial advice promises.",
        "health": "Style: health/wellness explainer. Practical habits, careful language, no medical diagnosis or cure claims.",
        "story": "Style: emotional story/motivation. Narrative arc, turning point, lesson, inspiring close.",
        "general": "Style: engaging general explainer with hook, clear points, example and CTA.",
    }.get(preset, "")


# ------------------------------------------------- scene engine (v2.3)
_ABBREV = ("Mr", "Mrs", "Ms", "Dr", "St", "Sr", "Jr", "Prof", "Sen", "Rep",
           "Gov", "U.S", "U.S.A", "D.C", "e.g", "i.e", "vs", "No")

def _split_sentences(text):
    """Sentence-aware split: kabhi jumlay ke beech mein nahi todta.
    Abbreviations (U.S., Dr.) aur decimals (2.5) mehfooz rehte hain."""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    protected = text
    for ab in _ABBREV:
        protected = protected.replace(ab + ".", ab + "\u0001")
    protected = re.sub(r"(\d)\.(\d)", lambda m: m.group(1) + "\u0002" + m.group(2), protected)
    parts = re.split(r"(?<=[.!?])\s+(?=[\"\u201c'\(\[]?[A-Z0-9])", protected)
    out = []
    for part in parts:
        part = part.replace("\u0001", ".").replace("\u0002", ".").strip()
        if part:
            out.append(part)
    # akhri chhota tukra (masalan "center.") pichlay jumlay mein mila do
    merged = []
    for part in out:
        if merged and len(part.split()) <= 2:
            merged[-1] = merged[-1].rstrip() + " " + part
        else:
            merged.append(part)
    return merged

def _shorten_phrase(text, max_words=11, min_words=4):
    """Saaf mukammal phrase: clause boundary par kaato, ellipsis kabhi nahi,
    ek-lafz headline kabhi nahi."""
    text = re.sub(r"\s+", " ", (text or "")).strip().strip("\"\u201c\u201d")
    text = text.rstrip(".!?").strip()
    words = text.split()
    if len(words) <= max_words:
        return text
    # clause boundaries pehle try karo
    for sep in (" — ", " – ", "; ", ": ", ", "):
        if sep in text:
            head = text.split(sep)[0].strip()
            if min_words <= len(head.split()) <= max_words:
                return head
            if len(head.split()) > max_words:
                text = head
                words = text.split()
                break
    cut = words[:max_words]
    # latke hue alfaaz (and/the/of...) aakhir se hata do
    while len(cut) > min_words and cut[-1].lower().strip(",") in (
            "and", "the", "a", "an", "of", "to", "in", "on", "for", "with",
            "but", "or", "that", "when", "while", "because", "so", "than",
            "is", "are", "was", "were", "be", "been", "it", "its"):
        cut.pop()
    return " ".join(cut).rstrip(",;:—–-")

def _clean_headline(narration, topic="", title=""):
    sentences = _split_sentences(narration)
    for sent in sentences:
        if len(sent.split()) >= 4:
            head = _shorten_phrase(sent, max_words=11)
            if len(head.split()) >= 4:
                return head[0].upper() + head[1:]
    for cand in (title, topic):
        head = _shorten_phrase(cand or "", max_words=9)
        if len(head.split()) >= 3:
            return head[0].upper() + head[1:]
    return "The Full Story"


def _key_points(narration, headline="", count=3):
    """Scene text se 2-3 saaf key points: pehle jumlay, phir clauses.
    Box kabhi khaali nahi rehta."""
    points = []
    head_low = (headline or "").lower()

    def add(phrase):
        phrase = _shorten_phrase(phrase, max_words=8, min_words=3)
        if len(phrase.split()) < 3:
            return
        if phrase.lower() == head_low:
            return
        if any(phrase.lower() == p.lower() for p in points):
            return
        points.append(phrase[0].upper() + phrase[1:])

    for sent in _split_sentences(narration):
        if _shorten_phrase(sent, max_words=8).lower() not in head_low:
            add(sent)
        if len(points) >= count:
            return points[:count]
    # clause fallback: commas / and / but par todo
    for sent in _split_sentences(narration):
        for clause in re.split(r",\s+|\s+and\s+|\s+but\s+|—", sent):
            clause = clause.strip(" .!?")
            if len(clause.split()) >= 3 and \
                    clause.lower() not in head_low:
                add(clause)
            if len(points) >= count:
                return points[:count]
    if not points and headline:
        for clause in re.split(r",\s+|—", headline):
            if len(clause.split()) >= 3:
                add(clause)
    return points[:count]

def _is_year(value):
    try:
        return 1900 <= int(value) <= 2099
    except Exception:
        return False

_VOTE_CONTEXT = re.compile(
    r"\b(vote|voted|voting|votes|passed|pass|senate|house|congress|override|"
    r"tally|approved|rejected|yea|nay|yes|no votes?|in favou?r|against)\b", re.I)

def _extract_vote(text):
    """Sirf asal vote pattern: '415 to 2', '98-1' vote context ke saath, ya
    '415 yes, 2 no'. Saal (2020) kabhi vote nahi. House sum<=435,
    Senate sum<=100, warna chart discard."""
    text = text or ""
    m = re.search(r"\b(\d{1,3})\s*(?:yes|yea|in favou?r)\b[^.]{0,40}?"
                  r"\b(\d{1,3})\s*(?:no|nay|against)\b", text, re.I)
    if not m:
        m = re.search(r"\b(\d{1,3})\s*(?:no|nay|against)\b[^.]{0,40}?"
                      r"\b(\d{1,3})\s*(?:yes|yea|in favou?r)\b", text, re.I)
        if m:
            yes, no = int(m.group(2)), int(m.group(1))
            return _vote_sanity(yes, no, text[max(0, m.start()-90):m.end()+90])
    if m:
        return _vote_sanity(int(m.group(1)), int(m.group(2)),
                            text[max(0, m.start()-90):m.end()+90])
    for m in re.finditer(r"\b(\d{1,3})\s*(?:to|-|–|:)\s*(\d{1,3})\b", text):
        yes, no = int(m.group(1)), int(m.group(2))
        if _is_year(yes) or _is_year(no):
            continue
        window = text[max(0, m.start()-90):m.end()+90]
        # scripture reference (Psalm 27:1) vote nahi hai
        if re.search(r"\b(psalm|john|romans|isaiah|matthew|proverbs|genesis|"
                     r"chapter|verse)\b", window, re.I):
            continue
        if not _VOTE_CONTEXT.search(window):
            continue
        return _vote_sanity(yes, no, window)
    return None

def _vote_sanity(yes, no, context=""):
    if yes < 0 or no < 0 or yes + no == 0 or yes + no > 435:
        return None
    low = (context or "").lower()
    if "house" in low:
        chamber = "house"
    elif "senate" in low:
        chamber = "senate"
    else:
        chamber = "house" if yes + no > 100 else "senate"
    if chamber == "senate" and yes + no > 100:
        return None
    if chamber == "house" and yes + no > 435:
        return None
    return {"yes": yes, "no": no, "chamber": chamber,
            "label": f"{yes}-{no}"}

def _extract_stat(text):
    """Big-stat sirf unit wali value: %, million/billion, pages, dollars.
    Khali saal ya khali number kabhi headline stat nahi."""
    text = text or ""
    patterns = [
        r"\$\s?[\d,.]+\s*(?:billion|million|trillion)?",
        r"\b[\d,.]+\s*(?:%|percent)\b",
        r"\b[\d,.]+\s*(?:million|billion|trillion)\s+"
        r"(?:pages|dollars|people|jobs|homes|families|workers|documents|files)\b",
        r"\b[\d,]{4,}\s+(?:pages|documents|files|jobs|people)\b",
    ]
    for pattern in patterns:
        m = re.search(pattern, text, re.I)
        if m:
            value = re.sub(r"\s+", " ", m.group(0)).strip()
            num = re.search(r"[\d,.]+", value)
            if num and _is_year(num.group(0).replace(",", "")) and \
                    not re.search(r"[%$]|million|billion|pages", value, re.I):
                continue
            return value.upper()
    return ""



def scenes_from_user_script(script, topic, preset="general"):
    """Sentence-aware scene splitting, asal order bilkul mehfooz.
    Intro pehle, jumla kabhi beech mein nahi toot-ta, chhota tukra
    (masalan 'center.') pichlay scene mein mil jata hai."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", script or "") if p.strip()]
    if not paras:
        return builtin_scenes(topic, "", "en", 8, preset)
    target = 20 if preset == "politics" else 26
    maximum = 36 if preset == "politics" else 44
    minimum = 12
    chunks = []
    current = []

    def words_of(sentences):
        return sum(len(x.split()) for x in sentences)

    def flush():
        nonlocal current
        if current:
            chunks.append(" ".join(current))
            current = []

    def add_long_sentence(sentence):
        """Bohat lamba jumla clause boundaries par todo, tukra orphan nahi."""
        pieces = re.split(r"(?<=,)\s+|(?<=;)\s+|\s+(?=and\b)|\s+(?=but\b)",
                          sentence)
        buf = ""
        for piece in pieces:
            trial = (buf + " " + piece).strip()
            if len(trial.split()) > maximum and len(buf.split()) >= minimum:
                chunks.append(buf)
                buf = piece
            else:
                buf = trial
        if buf:
            if chunks and len(buf.split()) < minimum:
                chunks[-1] = chunks[-1].rstrip() + " " + buf
            else:
                chunks.append(buf)

    for para_index, para in enumerate(paras):
        sentences = _split_sentences(para)
        is_intro = para_index == 0 and re.search(
            r"\b(welcome|hi,? i'?m|hello|thanks for (joining|watching))\b",
            para, re.I)
        for sentence in sentences:
            if len(sentence.split()) > maximum:
                flush()
                add_long_sentence(sentence)
                continue
            if current and words_of(current) >= target:
                flush()
            current.append(sentence)
            if words_of(current) >= maximum:
                flush()
        # paragraph khatam: intro apna scene, warna kaafi alfaaz hon to band
        if is_intro and current:
            flush()
        elif current and words_of(current) >= minimum:
            flush()
    flush()
    # aakhri chhota scene pichlay mein mila do
    if len(chunks) > 1 and len(chunks[-1].split()) < minimum:
        chunks[-2] = chunks[-2].rstrip() + " " + chunks[-1]
        chunks.pop()
    scenes = []
    for i, text in enumerate(chunks):
        headline = _clean_headline(text, topic)
        scenes.append({"title": headline, "headline": headline,
                       "narration": text,
                       "bullets": _key_points(text, headline)})
    return scenes or builtin_scenes(topic, "", "en", 8, preset)

def _http_json(url, payload, headers, timeout=90):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))



def _llm_call(prompt, log):
    """Gemini (pehle) ya Groq free tier, user ki apni key .env se.
    Fail ho to None — caller rule engine par fallback karega."""
    load_env()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    try:
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            log(f"AI brain: Gemini free tier ({model}) use ho raha hai…")
            data = _http_json(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}],
                 "generationConfig": {"responseMimeType": "application/json",
                                      "temperature": 0.6}},
                {"x-goog-api-key": gemini_key})
            return data["candidates"][0]["content"]["parts"][0]["text"]
        if groq_key:
            model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
            log(f"AI brain: Groq free tier ({model}) use ho raha hai…")
            data = _http_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": model,
                 "messages": [{"role": "user", "content": prompt}],
                 "temperature": 0.6},
                {"Authorization": f"Bearer {groq_key}"})
            return data["choices"][0]["message"]["content"]
    except Exception as exc:
        log(f"AI brain fail ({exc}). Rule engine use ho raha hai.")
    return None

def _parse_json_list(text):
    if not text:
        return None
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, list) else None
    except Exception:
        # trailing commas jaisi aam ghaltiyan saaf karke dobara try
        try:
            cleaned = re.sub(r",\s*([\]}])", r"\1", match.group(0))
            data = json.loads(cleaned)
            return data if isinstance(data, list) else None
        except Exception:
            return None

def llm_scene_plan(script, topic, niche, language, target_minutes, log,
                   preset="general"):
    """AI BRAIN: script ko samajh kar per-scene visual plan banao.
    Script di ho to narration bilkul wohi rakho (order + alfaaz), sirf
    scenes/headlines/visuals plan karo. Script na ho to pehle poori
    script likho, phir plan. Koi key/fail = None (rule fallback)."""
    load_env()
    if not (os.environ.get("GEMINI_API_KEY", "").strip() or
            os.environ.get("GROQ_API_KEY", "").strip()):
        return None
    lang_name = {"en": "English", "es": "Spanish",
                 "de": "German"}.get(language, "English")
    scene_words = 20 if preset == "politics" else 26
    if script:
        words = len(script.split())
        count = max(3, min(80, round(words / scene_words)))
        task = (
            "You are a professional YouTube video editor. Split the script "
            "below into scenes IN THE ORIGINAL ORDER. Keep narration_text "
            "EXACTLY as written (do not rewrite, do not reorder, intro "
            "first). Never split a sentence in the middle. "
            f"About {count} scenes, each roughly {scene_words} words.\n\n"
            f"SCRIPT:\n{script[:60000]}\n")
    else:
        total_words = int(target_minutes * WORDS_PER_MINUTE.get(language, 145))
        count = max(5, min(80, round(total_words / scene_words)))
        task = (
            f"Write a complete YouTube video script in {lang_name} about: "
            f"{topic}. Niche: {niche or 'general'}. Target "
            f"{target_minutes} minutes (about {total_words} spoken words). "
            f"Split it into about {count} scenes of roughly "
            f"{scene_words} words each. Strong hook first, call to action "
            "last. Only use facts you are confident about; never invent "
            "vote counts, dates or statistics.\n")
    prompt = task + (
        "\nReturn ONLY a valid JSON list. Each item exactly: "
        '{"narration_text": "spoken words for this scene", '
        '"headline": "complete short headline, 4-10 words, no ellipsis", '
        '"visual_type": "photo|ai_image|chart|map|quote|title", '
        '"image_search_query": "3-6 word stock photo search", '
        '"ai_image_prompt": "detailed image prompt, cinematic, no text", '
        '"chart_data": {"yes": 0, "no": 0, "chamber": "house|senate"} or null, '
        '"lower_third": "person name or empty string", '
        '"bullets": ["2-3 short key points"]}. '
        "chart_data ONLY when the narration contains a real explicit vote "
        "count; years are never chart data. No markdown, JSON only. "
        + preset_llm_instruction(preset))
    raw = _llm_call(prompt, log)
    plan = _parse_json_list(raw)
    if not plan:
        if raw:
            log("AI plan parse nahi hua. Rule engine use ho raha hai.")
        return None
    scenes = []
    for item in plan:
        if not isinstance(item, dict):
            continue
        narration = str(item.get("narration_text") or
                        item.get("narration") or "").strip()
        if len(narration.split()) < 3:
            continue
        scene = {"narration": narration,
                 "headline": _shorten_phrase(
                     str(item.get("headline") or item.get("title") or ""),
                     max_words=11),
                 "visual_type": str(item.get("visual_type") or "photo").lower(),
                 "image_search_query": str(
                     item.get("image_search_query") or "")[:90],
                 "ai_image_prompt": str(item.get("ai_image_prompt") or "")[:400],
                 "lower_third": str(item.get("lower_third") or "")[:60],
                 "bullets": [str(b)[:70] for b in item.get("bullets", [])
                             if b][:3]}
        if scene["visual_type"] not in ("photo", "ai_image", "chart", "map",
                                        "quote", "title"):
            scene["visual_type"] = "photo"
        chart = item.get("chart_data")
        if isinstance(chart, dict) and chart.get("yes") is not None:
            try:
                vote = _vote_sanity(int(chart["yes"]), int(chart.get("no", 0)),
                                    str(chart.get("chamber", "")))
            except Exception:
                vote = None
            # chart sirf tab jab narration mein asal vote bhi mojood ho
            if vote and _extract_vote(narration):
                scene["vote"] = vote
                scene["chart_data"] = chart
                scene["data_type"] = ("house_dots" if vote["chamber"] == "house"
                                      else "senate_dots")
                scene["big_number"] = vote["label"]
        if len(scene["headline"].split()) < 3:
            scene["headline"] = _clean_headline(narration, topic)
        scene["title"] = scene["headline"]
        scenes.append(scene)
    if not scenes:
        return None
    if script:
        # narration asal script se milti hai ya nahi — warna fallback
        def word_set(t):
            return set(re.findall(r"[a-z0-9']+", t.lower()))
        original = word_set(script)
        planned = word_set(" ".join(x["narration"] for x in scenes))
        overlap = len(original & planned) / max(1, len(original))
        if overlap < 0.65:
            log("AI plan script se match nahi hua. Rule engine use ho raha hai.")
            return None
    log(f"AI brain scene plan tayyar — {len(scenes)} scenes.")
    return scenes

def llm_scenes(topic, niche, language, target_minutes, log, preset="general"):
    """Title-only mode: AI pehle script likhta hai, phir scene plan."""
    return llm_scene_plan("", topic, niche, language, target_minutes, log,
                          preset)

# ------------------------------------------------------------------- images
def gradient_image(w, h, color, variant=0):
    """Dark cinematic gradient with accent glow + diagonal shapes."""
    base = tuple(max(8, int(c * 0.16)) for c in color)
    img = Image.new("RGB", (w, h), base)
    px = img.load()
    # Vertical gradient (drawn in strips for speed)
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(h):
        f = y / h
        r = int(base[0] + (color[0] * 0.55 - base[0]) * (1 - f) ** 2)
        g = int(base[1] + (color[1] * 0.55 - base[1]) * (1 - f) ** 2)
        b = int(base[2] + (color[2] * 0.55 - base[2]) * (1 - f) ** 2)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    # Accent circles / bars (motion-graphic feel)
    cx = [int(w * 0.82), int(w * 0.15), int(w * 0.5)][variant % 3]
    cy = [int(h * 0.25), int(h * 0.8), int(h * 0.15)][variant % 3]
    for radius, alpha in [(420, 46), (300, 60), (190, 80)]:
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius],
                      fill=color + (alpha,))
    draw.polygon([(0, h), (int(w * 0.45), h), (0, int(h * 0.55))], fill=(0, 0, 0, 70))
    return img.filter(ImageFilter.GaussianBlur(2))


def cover_crop(img, w, h):
    return _cover_zoom(img, w, h, 1.0, 0.0)


def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _cover_zoom(img, w, h, zoom=1.0, pan=0.0):
    """Cover crop + slow zoom/pan. zoom 1.0-1.12, pan -1..1.
    Focus center se thoda upar (chehray/subject safe), edges kabhi
    khaali nahi — picture hamesha poora frame bharti hai."""
    img = img.convert("RGB")
    scale = max(w / img.width, h / img.height) * max(1.0, zoom)
    img = img.resize((math.ceil(img.width * scale),
                      math.ceil(img.height * scale)), Image.LANCZOS)
    max_x, max_y = img.width - w, img.height - h
    x = int(max_x * (0.5 + 0.32 * max(-1.0, min(1.0, pan))))
    y = int(max_y * 0.42)
    x = max(0, min(max_x, x)); y = max(0, min(max_y, y))
    return img.crop((x, y, x + w, y + h))


def darken(img, alpha=120):
    overlay = Image.new("RGB", img.size, (0, 0, 0))
    return Image.blend(img, overlay, alpha / 255)




def _kinetic_words(text, progress, mode=0):
    """Premiere-style kinetic typography, har scene mode badalta hai:
    0 word-stagger, 1 pop (words tez), 2 typewriter (chars),
    3 tracking (words dheere), 4 bounce (words + y bounce caller par)."""
    words = (text or "").split()
    if progress >= 1 or not words:
        return text
    if mode == 2:
        chars = max(1, int(len(text) * progress))
        return text[:chars]
    speed = {0: 1.0, 1: 1.5, 3: 0.8, 4: 1.2}.get(mode, 1.0)
    shown = max(1, int(math.ceil(len(words) * min(1.0, progress * speed))))
    return " ".join(words[:shown])


def _extruded_text(draw, xy, text, fnt, fill, depth=6,
                   shadow=(28, 24, 34), stroke_width=0, stroke_fill=None):
    """3D extruded text: peeche gehri offset copies, upar asal text."""
    x, y = xy
    for d in range(depth, 0, -1):
        shade = tuple(int(shadow[i] + (fill[i] - shadow[i]) *
                          (depth - d) / max(1, depth) * 0.45)
                      for i in range(3))
        draw.text((x + d, y + d), text, font=fnt, fill=shade)
    draw.text((x, y), text, font=fnt, fill=fill,
              stroke_width=stroke_width, stroke_fill=stroke_fill)


def _headline_offset(index, progress, mode=None):
    """Kinetic mode ke hisaab se headline slide/bounce offset."""
    mode = index % 5 if mode is None else mode
    e = _ease(progress)
    if mode == 1:      # pop: neeche se scale-feel rise
        return 0, int((1 - e) * 46)
    if mode == 4:      # bounce
        return 0, int(abs(math.sin(progress * math.pi * 2)) * -26 * (1 - progress))
    if mode == 3:      # tracking expand feel: halka right drift
        return int((1 - e) * 40), 0
    return int((1 - e) * -36), 0   # slide

def _particles(img, seed=0, count=70):
    """Faith/story ke liye narm dust/particle overlay."""
    draw = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(1000 + seed)
    for _ in range(count):
        x, y = rng.uniform(0, img.width), rng.uniform(0, img.height)
        r = rng.uniform(2, 6)
        draw.ellipse([x - r, y - r, x + r, y + r],
                     fill=(255, 230, 170, rng.randint(50, 150)))
    return img

def _draw_universal_scene(scene, index, total, topic, channel, preset,
                          ref_image=None, reveal=2, progress=1.0, zoom_t=1.0):
    """Universal full-bleed picture scene: gradient, kicker chip, bara
    headline, key points / lower-third, chart-map-quote overlay card.
    Documentary/Finance/Health/Story/General sab isi engine par,
    theme rang + typography badal jati hai."""
    W, H = 1920, 1080
    theme = STYLE_THEMES.get(preset, STYLE_THEMES["general"])
    accent = theme["accent"]
    picture = ref_image or scene.get("picture") or ""
    img = None
    _zoom = 1.0 + 0.11 * _ease(zoom_t)
    _pan = (-0.8 + 1.6 * _ease(zoom_t)) * (1 if index % 2 == 0 else -1)
    if picture and Path(picture).exists():
        try:
            img = _cover_zoom(Image.open(picture), W, H, _zoom, _pan)
        except Exception:
            img = None
    if img is None:
        raw = _load_panel(scene.get("panel") or
                          _choose_panel(scene, preset, index))
        img = _cover_zoom(raw, W, H, _zoom, _pan) if raw is not None else \
            gradient_image(W, H, accent, variant=index)
    # cinematic gradients: left + bottom
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for x in range(0, 1300, 10):
        od.rectangle([x, 0, x + 10, H],
                     fill=(8, 10, 18, int(165 * (1 - x / 1300))))
    for y in range(H - 520, H, 10):
        od.rectangle([0, y, W, y + 10],
                     fill=(8, 10, 18, int(190 * (y - (H - 520)) / 520)))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    # top: kicker chip + counter + channel
    kicker = (scene.get("kicker") or theme["kicker"]).upper()[:42]
    if progress < 1:
        kicker = kicker[:max(1, int(len(kicker) * progress))]
    kf = font_style(34, "condensed")
    kw = draw.textlength(kicker, font=kf) + 56
    draw.rounded_rectangle([72, 56, 72 + kw, 122], radius=16,
                           fill=accent + (255,))
    draw.text((100, 70), kicker, font=kf, fill=(255, 255, 255))
    counter = f"{index + 1:02d} / {total:02d}"
    draw.rounded_rectangle([W - 228, 56, W - 72, 122], radius=16,
                           fill=(8, 10, 18, 190))
    draw.text((W - 204, 70), counter, font=font_style(32, "sans"),
              fill=(255, 255, 255))
    name = _display_channel(channel)
    if name:
        nf = font_style(32, "condensed")
        draw.text((W - 72 - draw.textlength(name.upper(), font=nf), 140),
                  name.upper()[:36], font=nf, fill=(255, 255, 255))
    # headline lower-left, bara aur saaf
    headline = _kinetic_words(scene.get("headline") or scene.get("title") or topic, progress, scene.get("_kinetic_mode", index % 5))
    # HAR scene mein infographic/visual card — kabhi sirf photo+headline nahi
    has_overlay = reveal >= 1
    head_w = 980 if has_overlay else 1500
    fnt, lines = _fit_font(draw, headline, head_w, 330, theme["font"], 96,
                           min_size=50)
    y = H - 150 - len(lines[:3]) * int(fnt.size * 1.16) - 190
    slide, dy = _headline_offset(index, progress, scene.get("_kinetic_mode", index % 5))
    draw.rectangle([72 + slide, y - 26 + dy, 72 + 120 + slide, y - 14 + dy],
                   fill=accent + (255,))
    for line in lines[:3]:
        _extruded_text(draw, (72 + slide, y + dy), line, fnt,
                       (255, 255, 255), depth=7, shadow=(16, 14, 30),
                       stroke_width=2, stroke_fill=(0, 0, 0))
        y += int(fnt.size * 1.16)
    # key points / lower-third build-in (reveal>=1)
    if reveal >= 1:
        points = [b for b in scene.get("bullets", []) if b][:3] or \
            _key_points(scene.get("narration", ""), headline)
        py = y + 18
        for bi, point in enumerate(points[:2]):
            bp = _ease((progress - 0.35 - bi * 0.22) / 0.3)
            if bp <= 0:
                py += 58
                continue
            bx = int((1 - bp) * -70)
            draw.ellipse([78 + bx, py + 13, 96 + bx, py + 31],
                         fill=accent + (255,))
            pf, plines = _fit_font(draw, str(point), head_w - 60, 60,
                                   "sans", 42, min_size=32, bold=False)
            for line in plines[:1]:
                draw.text((116 + bx, py), line, font=pf, fill=(240, 242, 248))
            py += 58
        lower = str(scene.get("lower_third") or
                    scene.get("portrait_name") or "").strip()
        if lower:
            lf = font_style(40, "condensed")
            lw = draw.textlength(lower.upper(), font=lf) + 64
            slide = int((1 - progress) * -420)
            draw.rounded_rectangle([72 + slide, H - 132, 72 + lw + slide, H - 58], radius=14,
                                   fill=(255, 255, 255, 242))
            draw.rectangle([72 + slide, H - 132, 86 + slide, H - 58], fill=accent + (255,))
            draw.text((104 + slide, H - 114), lower.upper()[:40], font=lf,
                      fill=(18, 18, 20))
    # overlay card right (chart/map/quote) — sirf asal data par
    if has_overlay:
        card_slide = int((1 - _ease(progress)) * 110)
        card = (1130 + card_slide, 210, 1848 + card_slide, 760)
        draw.rounded_rectangle(card, radius=22, fill=(255, 255, 255, 246),
                               outline=(60, 60, 66), width=3)
        inner = (card[0] + 38, card[1] + 32, card[2] - 38, card[3] - 26)
        dtype = scene.get("data_type") or scene.get("visual_type") or "quote"
        if dtype == "photo":
            dtype = "quote"
        pair = _vote_pair(topic, scene)
        if dtype in ("house_dots", "senate_dots", "vote_bars", "chart") and pair:
            if dtype == "senate_dots" or (scene.get("vote") or {}).get(
                    "chamber") == "senate":
                _dot_grid(draw, inner, 100, pair[0], pair[1], 25,
                          "SENATE — 100 SEATS", "2/3 NEEDED: 67", progress)
            elif dtype == "vote_bars":
                _vote_bars(draw, inner, topic, scene, progress)
            else:
                _dot_grid(draw, inner, 435, pair[0], pair[1], 45,
                          "HOUSE — 435 SEATS", "2/3 NEEDED TO OVERRIDE: 290", progress)
        elif dtype == "map":
            _map_card(draw, inner, progress)
        elif dtype == "clock":
            _clock_card(draw, inner, scene, progress)
        elif dtype == "document":
            _document_card(draw, inner, scene, progress)
            draw = ImageDraw.Draw(img, "RGBA")
        elif dtype == "timeline":
            _timeline_card(draw, inner, progress)
        elif dtype == "big_stat" and scene.get("big_number"):
            if re.search(r"%|percent", str(scene["big_number"]), re.I):
                _donut_card(draw, inner, scene, progress)
            else:
                _big_stat_card(draw, inner, scene, progress)
        else:
            _quote_card(draw, inner, scene, progress)
    if preset == "story" and scene.get("vfx", True):
        img = _particles(img, seed=index + 40)
    draw = ImageDraw.Draw(img, "RGBA")
    _progress(draw, W, H, index, total, accent)
    return img

def draw_scene_card(scene, index, total, topic, channel, color, ref_image=None, preset="general", reveal=2, progress=1.0, zoom_t=1.0):
    """1920x1080 scene card. progress = animation (text/chart build-in),
    zoom_t = poori scene par picture ka slow zoom/pan (0..1)."""
    if preset == "bible":
        return _draw_bible_scene(scene, index, total, topic, channel, ref_image, progress, zoom_t)
    if preset == "warning":
        return _draw_warning_scene(scene, index, total, topic, channel, ref_image, progress, zoom_t)
    if preset == "politics":
        return _draw_politics_scene(scene, index, total, topic, channel, ref_image, reveal=reveal, progress=progress, zoom_t=zoom_t)
    if preset == "whiteboard":
        return _draw_whiteboard_scene(scene, index, total, topic, channel,
                                      ref_image, progress, zoom_t)
    if preset == "stick":
        return _draw_stick_scene(scene, index, total, topic, channel,
                                 ref_image, progress, zoom_t)
    if preset in ("general", "documentary", "finance", "health", "story"):
        return _draw_universal_scene(scene, index, total, topic, channel,
                                     preset, ref_image, reveal=reveal,
                                     progress=progress, zoom_t=zoom_t)
    W, H = 1920, 1080
    if ref_image:
        img = darken(cover_crop(Image.open(ref_image), W, H), 105)
    else:
        img = gradient_image(W, H, color, variant=index)
    draw = ImageDraw.Draw(img, "RGBA")

    # Top bar: channel + scene counter
    draw.rectangle([0, 0, W, 86], fill=(0, 0, 0, 120))
    draw.rectangle([0, 86, W, 92], fill=color + (255,))
    draw.text((56, 24), (_display_channel(channel) or topic).upper()[:48], font=font(34), fill=(255, 255, 255))
    counter = f"{index + 1:02d} / {total:02d}"
    tw = draw.textlength(counter, font=font(34))
    draw.text((W - 56 - tw, 24), counter, font=font(34), fill=(255, 255, 255))

    # Big scene number (infographic style)
    draw.text((64, 150), f"{index + 1:02d}", font=font(150), fill=color + (255,))

    # Title
    title_font = font(84)
    lines = wrap(draw, scene["title"], title_font, 1500)[:3]
    y = 330
    for line in lines:
        draw.text((70, y), line, font=title_font, fill=(255, 255, 255),
                  stroke_width=2, stroke_fill=(0, 0, 0))
        y += 100

    # Bullets
    bullets = [b for b in scene.get("bullets", []) if b][:3]
    y += 26
    for b in bullets:
        draw.ellipse([76, y + 16, 96, y + 36], fill=color + (255,))
        for line in wrap(draw, str(b), font(46, bold=False), 1400)[:2]:
            draw.text((126, y), line, font=font(46, bold=False), fill=(235, 235, 245))
            y += 58
        y += 14

    # Lower-third: topic strip
    draw.rectangle([0, H - 118, W, H], fill=(0, 0, 0, 165))
    draw.rectangle([56, H - 92, 66, H - 26], fill=color + (255,))
    topic_lines = wrap(draw, topic, font(42), 1700)[:1]
    if topic_lines:
        draw.text((92, H - 88), topic_lines[0], font=font(42), fill=(255, 255, 255))
    # Progress bar
    draw.rectangle([0, H - 10, int(W * (index + 1) / max(total, 1)), H], fill=color + (255,))
    return img



# ------------------------------------------------------- preset scene art
def _fit_font(draw, text, max_w, max_h, style, start, min_size=34, bold=True):
    size = start
    while size > min_size:
        fnt = font_style(size, style, bold)
        lines = wrap(draw, text, fnt, max_w)
        if len(lines) * int(size * 1.18) <= max_h:
            return fnt, lines
        size -= 8
    fnt = font_style(min_size, style, bold)
    return fnt, wrap(draw, text, fnt, max_w)

def _parchment(w, h, base=(243, 231, 201), edge=(214, 190, 145)):
    img = Image.new("RGB", (w, h), base)
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(h):  # soft vertical warmth
        f = abs(y / h - 0.45)
        c = tuple(int(base[i] + (edge[i] - base[i]) * f * 0.85) for i in range(3))
        draw.line([(0, y), (w, y)], fill=c)
    for i in range(0, w, 46):  # faint paper grain lines
        draw.line([(i, 0), (i - 120, h)], fill=(190, 165, 115, 26), width=2)
    # vignette corners
    for r in range(340, 0, -40):
        a = int(34 * (1 - r / 340))
        draw.ellipse([-r, -r, r, r], fill=(120, 90, 45, a))
        draw.ellipse([w - r, h - r, w + r, h + r], fill=(120, 90, 45, a))
    return img

def _paste_rounded(base, panel, box, radius=36):
    x0, y0, x1, y1 = box
    panel = cover_crop(panel, x1 - x0, y1 - y0)
    mask = Image.new("L", panel.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, panel.width, panel.height],
                                            radius=radius, fill=255)
    base.paste(panel, (x0, y0), mask)
    ImageDraw.Draw(base, "RGBA").rounded_rectangle(
        box, radius=radius, outline=(255, 255, 255, 210), width=5)

def _illustrated_panel(w, h, variant=0, ref_image=None):
    """Pillow se bana soft illustrated-style panel (sunrise/hills/book/dove).
    Ye asal AI illustration nahi — reference image dein to wohi lagegi."""
    if ref_image:
        return cover_crop(Image.open(ref_image), w, h)
    img = Image.new("RGB", (w, h), (250, 226, 178))
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(h):
        f = y / h
        draw.line([(0, y), (w, y)], fill=(int(252 - 60 * f), int(228 - 70 * f), int(180 - 40 * f)))
    sx, sy = int(w * (0.68 if variant % 2 == 0 else 0.34)), int(h * 0.30)
    for r, a in [(230, 46), (165, 70), (105, 110)]:
        draw.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 196, 64, a))
    draw.ellipse([sx - 62, sy - 62, sx + 62, sy + 62], fill=(255, 214, 92, 255))
    for ang in range(0, 360, 30):  # sun rays
        rad = math.radians(ang)
        draw.line([(sx + 84 * math.cos(rad), sy + 84 * math.sin(rad)),
                   (sx + 138 * math.cos(rad), sy + 138 * math.sin(rad))],
                  fill=(240, 170, 60, 170), width=7)
    # rolling hills
    draw.polygon([(0, h), (0, int(h * .72)), (int(w * .34), int(h * .58)),
                  (int(w * .62), int(h * .74)), (w, int(h * .62)), (w, h)],
                 fill=(122, 158, 96, 255))
    draw.polygon([(0, h), (0, int(h * .84)), (int(w * .45), int(h * .70)),
                  (w, int(h * .86)), (w, h)], fill=(84, 124, 74, 255))
    # simple path to the light
    draw.polygon([(int(w * .44), h), (int(w * .58), h), (sx + 26, int(h * .68)),
                  (sx - 26, int(h * .68))], fill=(246, 226, 176, 230))
    # open book silhouette bottom-centre
    bx, by, bw, bh = w // 2, int(h * .88), int(w * .24), int(h * .09)
    draw.polygon([(bx - bw - 14, by + 8), (bx, by - bh // 2 + 8), (bx, by + bh + 14),
                  (bx - bw - 14, by + bh // 2 + 14)], fill=(146, 64, 44, 255))
    draw.polygon([(bx + bw + 14, by + 8), (bx, by - bh // 2 + 8), (bx, by + bh + 14),
                  (bx + bw + 14, by + bh // 2 + 14)], fill=(146, 64, 44, 255))
    draw.polygon([(bx - bw, by), (bx, by - bh // 2), (bx, by + bh), (bx - bw, by + bh // 2)],
                 fill=(255, 250, 235, 255), outline=(150, 110, 60, 255))
    draw.polygon([(bx + bw, by), (bx, by - bh // 2), (bx, by + bh), (bx + bw, by + bh // 2)],
                 fill=(255, 244, 214, 255), outline=(150, 110, 60, 255))
    draw.line([(bx, by - bh // 2), (bx, by + bh)], fill=(150, 110, 60, 255), width=5)
    for t in (0.3, 0.55, 0.8):  # page text lines
        ly = by - bh // 2 + int(bh * 1.3 * t)
        draw.line([(bx - bw + 26, ly - int(bh * .18)), (bx - 24, ly)], fill=(170, 145, 105, 255), width=5)
        draw.line([(bx + 24, ly), (bx + bw - 26, ly - int(bh * .18))], fill=(170, 145, 105, 255), width=5)
    # AI illustrated character panel ke andar (sprite ho to)
    _paste_sprite(img, "robed", int(w * 0.56), h, int(h * 0.82), 1)
    draw = ImageDraw.Draw(img, "RGBA")
    # dove-like bird shapes
    for i, (dx, dy, s) in enumerate([(0.16, 0.18, 1.0), (0.28, 0.12, 0.7), (0.86, 0.14, 0.8)]):
        cx, cy = int(w * dx), int(h * dy)
        draw.arc([cx - 52 * s, cy - 26 * s, cx, cy + 26 * s], 200, 340, fill=(90, 80, 70, 255), width=max(3, int(6 * s)))
        draw.arc([cx, cy - 26 * s, cx + 52 * s, cy + 26 * s], 200, 340, fill=(90, 80, 70, 255), width=max(3, int(6 * s)))
    return img.filter(ImageFilter.GaussianBlur(1.2))

def _stick_figure(draw, cx, cy, s=1.0, pose="sad", color=(58, 48, 40)):
    """Minimalist pencil-sketch stick figure (Pillow lines)."""
    wdt = max(5, int(11 * s))
    head_r = int(58 * s)
    draw.ellipse([cx - head_r, cy - int(240 * s), cx + head_r, cy - int(240 * s) + 2 * head_r],
                 outline=color, width=wdt)
    # eyes / mouth by pose
    ey = cy - int(190 * s)
    for ex in (-22, 22):
        draw.ellipse([cx + int(ex * s) - 6, ey - 6, cx + int(ex * s) + 6, ey + 6], fill=color)
    if pose == "sad":
        draw.arc([cx - int(30 * s), cy - int(150 * s), cx + int(30 * s), cy - int(105 * s)],
                 200, 340, fill=color, width=wdt)
    elif pose == "warn":
        draw.ellipse([cx - int(16 * s), cy - int(150 * s), cx + int(16 * s), cy - int(112 * s)],
                     outline=color, width=wdt)
    else:
        draw.arc([cx - int(30 * s), cy - int(165 * s), cx + int(30 * s), cy - int(115 * s)],
                 20, 160, fill=color, width=wdt)
    neck = cy - int(118 * s); hip = cy + int(90 * s)
    draw.line([(cx, neck), (cx, hip)], fill=color, width=wdt)  # body
    if pose == "point":  # one arm up pointing
        draw.line([(cx, neck + int(30 * s)), (cx + int(150 * s), neck - int(120 * s))], fill=color, width=wdt)
        draw.line([(cx, neck + int(30 * s)), (cx - int(120 * s), neck + int(130 * s))], fill=color, width=wdt)
    elif pose == "pray":  # hands together
        draw.line([(cx, neck + int(30 * s)), (cx - int(55 * s), neck + int(120 * s))], fill=color, width=wdt)
        draw.line([(cx, neck + int(30 * s)), (cx + int(55 * s), neck + int(120 * s))], fill=color, width=wdt)
        draw.line([(cx - int(55 * s), neck + int(120 * s)), (cx, neck + int(60 * s))], fill=color, width=wdt)
        draw.line([(cx + int(55 * s), neck + int(120 * s)), (cx, neck + int(60 * s))], fill=color, width=wdt)
    elif pose == "warn":  # both arms up
        draw.line([(cx, neck + int(30 * s)), (cx - int(140 * s), neck - int(90 * s))], fill=color, width=wdt)
        draw.line([(cx, neck + int(30 * s)), (cx + int(140 * s), neck - int(90 * s))], fill=color, width=wdt)
    else:  # sad: arms down
        draw.line([(cx, neck + int(30 * s)), (cx - int(115 * s), neck + int(170 * s))], fill=color, width=wdt)
        draw.line([(cx, neck + int(30 * s)), (cx + int(115 * s), neck + int(170 * s))], fill=color, width=wdt)
    draw.line([(cx, hip), (cx - int(105 * s), hip + int(220 * s))], fill=color, width=wdt)
    draw.line([(cx, hip), (cx + int(105 * s), hip + int(220 * s))], fill=color, width=wdt)
    # ground sketch line
    gy = hip + int(228 * s)
    draw.line([(cx - int(230 * s), gy), (cx + int(230 * s), gy)], fill=color + (120,), width=max(3, int(5 * s)))

def _caption_line(scene, limit=110):
    text = re.split(r"(?<=[.!?])\s", scene.get("narration", ""))[0].strip()
    return (text[:limit] + "…") if len(text) > limit else text

def _progress(draw, W, H, index, total, color):
    draw.rectangle([0, H - 10, W, H], fill=(0, 0, 0, 40))
    draw.rectangle([0, H - 10, int(W * (index + 1) / max(total, 1)), H], fill=color + (255,))


def _draw_bible_scene(scene, index, total, topic, channel, ref_image=None, progress=1.0, zoom_t=1.0):
    """Full-bleed AI panel + parchment text card + character sprite.
    Har scene panel badalta hai, frame bhara hua, placeholder kuch nahi."""
    W, H = 1920, 1080
    panel = None
    _zoom = 1.0 + 0.11 * _ease(zoom_t)
    _pan = (-0.8 + 1.6 * _ease(zoom_t)) * (1 if index % 2 == 0 else -1)
    if ref_image:
        panel = _cover_zoom(Image.open(ref_image), W, H, _zoom, _pan)
    else:
        raw = _load_panel(scene.get("panel") or
                          _choose_panel(scene, "bible", index))
        if raw is not None:
            panel = _cover_zoom(raw, W, H, _zoom, _pan)
    img = panel if panel is not None else _parchment(W, H)
    # left soft dark wash taake text card saaf parha jaye
    wash = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wash)
    for x in range(0, 1180, 8):
        alpha = int(120 * (1 - x / 1180))
        wd.rectangle([x, 0, x + 8, H], fill=(30, 22, 12, alpha))
    img = Image.alpha_composite(img.convert("RGBA"), wash).convert("RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    navy, red, brown = (24, 42, 92), (196, 30, 42), (110, 82, 48)
    # parchment card left
    card = (64, 84, 1010, 996)
    draw.rounded_rectangle(card, radius=36, fill=(250, 241, 218, 244),
                           outline=(214, 190, 145, 255), width=4)
    x = 124
    draw.text((x, 140), (scene.get("kicker") or "TODAY'S PROMISE")[:40],
              font=font_style(36, "condensed"), fill=red)
    draw.rectangle([x, 196, x + 190, 207], fill=red + (255,))
    headline = _kinetic_words(scene.get("headline") or scene.get("title") or topic, progress, scene.get("_kinetic_mode", index % 5))
    fnt, lines = _fit_font(draw, headline, 800, 430, "hand", 104, min_size=52)
    y = 238
    slide = int((1 - _ease(progress)) * -36)
    for line in lines[:4]:
        _extruded_text(draw, (x + slide, y), line, fnt, navy, depth=6,
                       shadow=(150, 116, 78))
        y += int(fnt.size * 1.16)
    ref = scene.get("reference") or ""
    if ref:
        rf = font_style(48, "serif")
        rw = draw.textlength(ref, font=rf) + 68
        draw.rounded_rectangle([x, y + 22, x + rw, y + 116], radius=47,
                               fill=(255, 252, 240, 255),
                               outline=brown + (255,), width=3)
        draw.text((x + 34, y + 40), ref, font=rf, fill=brown)
        y += 152
    y = max(y + 30, 640)
    points = [b for b in scene.get("bullets", []) if b][:3] or \
        _key_points(scene.get("narration", ""), headline)
    for bi, b in enumerate(points):
        bp = _ease((progress - 0.3 - bi * 0.2) / 0.3)
        if bp <= 0:
            y += 92
            continue
        bx = int((1 - bp) * -60)
        draw.ellipse([x + 4 + bx, y + 16, x + 26 + bx, y + 38], fill=red + (255,))
        bf, blines = _fit_font(draw, str(b), 760, 92, "sans", 46,
                               min_size=34, bold=False)
        for line in blines[:2]:
            draw.text((x + 50 + bx, y), line, font=bf, fill=(52, 44, 34))
            y += int(bf.size * 1.18)
        y += 20
        if y > 800:
            break
    # key-line strip: highlight sweep ke saath animated infographic element
    sentences = _split_sentences(scene.get("narration", ""))
    key_line = _shorten_phrase(sentences[0] if sentences else headline,
                               max_words=12, min_words=4)
    strip_y = 892
    draw.rounded_rectangle([x, strip_y, 950, strip_y + 72], radius=16,
                           fill=(24, 42, 92, 255))
    draw.rounded_rectangle([x, strip_y, x + int(826 * _ease(progress)),
                            strip_y + 72], radius=16, fill=(196, 30, 42, 255))
    kf2, klines = _fit_font(draw, key_line, 780, 56, "sans", 36,
                            min_size=28, bold=True)
    draw.text((x + 28, strip_y + 14), klines[0] if klines else key_line,
              font=kf2, fill=(255, 255, 255))
    # character sprite right side, panel ke upar (har doosray scene mein
    # worried/robed alternate taake monotony na ho)
    sprite = "robed" if index % 2 == 0 else "worried"
    _paste_sprite(img, sprite, 1560, 1040, 760 if sprite == "robed" else 620, 1)
    draw = ImageDraw.Draw(img, "RGBA")
    name = _display_channel(channel)
    if name:
        draw.rounded_rectangle([64, 24, 64 + draw.textlength(
            name.upper(), font=font_style(30, "condensed")) + 44, 76],
            radius=14, fill=(30, 22, 12, 190))
        draw.text((86, 34), name.upper()[:36],
                  font=font_style(30, "condensed"), fill=(255, 246, 224))
    counter = f"{index + 1:02d} / {total:02d}"
    draw.rounded_rectangle([W - 220, 24, W - 64, 76], radius=14,
                           fill=(30, 22, 12, 190))
    draw.text((W - 196, 34), counter, font=font_style(30, "sans"),
              fill=(255, 246, 224))
    _progress(draw, W, H, index, total, red)
    return img


def _draw_warning_scene(scene, index, total, topic, channel, ref_image=None, progress=1.0, zoom_t=1.0):
    """Dark panel background + beige text card + red-robed/worried sprites."""
    W, H = 1920, 1080
    _zoom = 1.0 + 0.11 * _ease(zoom_t)
    _pan = (-0.8 + 1.6 * _ease(zoom_t)) * (1 if index % 2 == 0 else -1)
    if ref_image:
        img = darken(_cover_zoom(Image.open(ref_image), W, H, _zoom, _pan), 70)
    else:
        raw = _load_panel(scene.get("panel") or
                          _choose_panel(scene, "warning", index))
        img = darken(_cover_zoom(raw, W, H, _zoom, _pan), 78) if raw is not None else \
            _parchment(W, H, base=(238, 228, 205), edge=(205, 188, 152))
    draw = ImageDraw.Draw(img, "RGBA")
    ink, red = (52, 42, 34), (196, 30, 42)
    card = (64, 84, 1120, 996)
    draw.rounded_rectangle(card, radius=36, fill=(243, 234, 210, 246),
                           outline=(205, 188, 152, 255), width=4)
    x = 124
    kicker = (scene.get("kicker") or "A BIBLICAL WARNING")[:38]
    kf = font_style(36, "condensed")
    draw.rectangle([x, 140, x + draw.textlength(kicker, font=kf) + 56, 208],
                   fill=red + (255,))
    draw.text((x + 28, 154), kicker, font=kf, fill=(255, 255, 255))
    headline = _kinetic_words(scene.get("headline") or scene.get("title") or topic, progress, scene.get("_kinetic_mode", index % 5))
    fnt, lines = _fit_font(draw, headline.upper(), 920, 420, "condensed",
                           104, min_size=52)
    y = 246
    slide = int((1 - _ease(progress)) * -36)
    for line in lines[:4]:
        _extruded_text(draw, (x + slide, y), line, fnt, ink, depth=6,
                       shadow=(168, 140, 110))
        y += int(fnt.size * 1.13)
    ref = scene.get("reference") or ""
    if ref:
        draw.text((x, y + 14), ref, font=font_style(52, "serif"), fill=red)
        y += 96
    y = max(y + 26, 660)
    points = [b for b in scene.get("bullets", []) if b][:3] or \
        _key_points(scene.get("narration", ""), headline)
    for bi, b in enumerate(points):
        bp = _ease((progress - 0.3 - bi * 0.2) / 0.3)
        if bp <= 0:
            y += 92
            continue
        bx = int((1 - bp) * -60)
        draw.text((x + bx, y), "✕", font=font_style(46, "sans"), fill=red)
        bf, blines = _fit_font(draw, str(b), 850, 92, "sans", 46,
                               min_size=34, bold=False)
        for line in blines[:2]:
            draw.text((x + 62 + bx, y + 2), line, font=bf, fill=ink)
            y += int(bf.size * 1.18)
        y += 20
        if y > 800:
            break
    sentences = _split_sentences(scene.get("narration", ""))
    key_line = _shorten_phrase(sentences[0] if sentences else headline,
                               max_words=12, min_words=4)
    strip_y = 892
    draw.rounded_rectangle([x, strip_y, 1060, strip_y + 72], radius=16,
                           fill=(52, 42, 34, 255))
    draw.rounded_rectangle([x, strip_y, x + int(936 * _ease(progress)),
                            strip_y + 72], radius=16, fill=(196, 30, 42, 255))
    kf2, klines = _fit_font(draw, key_line, 880, 56, "sans", 36,
                            min_size=28, bold=True)
    draw.text((x + 28, strip_y + 14), klines[0] if klines else key_line,
              font=kf2, fill=(255, 255, 255))
    # characters right side
    if not _paste_sprite(img, "red_robed", 1620, 1050, 830, 1):
        _stick_figure(ImageDraw.Draw(img, "RGBA"), 1620, 560, s=1.2,
                      pose="point", color=ink)
    _paste_sprite(img, "worried", 1245, 1050, 540, 1)
    draw = ImageDraw.Draw(img, "RGBA")
    tx, ty = 1180, 190
    draw.polygon([(tx, ty - 78), (tx - 82, ty + 62), (tx + 82, ty + 62)],
                 outline=red, width=14, fill=(243, 234, 210, 220))
    draw.text((tx - 13, ty - 36), "!", font=font_style(84, "condensed"),
              fill=red)
    name = _display_channel(channel)
    if name:
        wf = font_style(38, "serif")
        draw.rounded_rectangle(
            [(W - draw.textlength(name, font=wf)) / 2 - 28, H - 84,
             (W + draw.textlength(name, font=wf)) / 2 + 28, H - 22],
            radius=14, fill=(30, 22, 12, 200))
        draw.text(((W - draw.textlength(name, font=wf)) / 2, H - 74), name,
                  font=wf, fill=(255, 246, 224))
    counter = f"{index + 1:02d} / {total:02d}"
    draw.rounded_rectangle([W - 220, 24, W - 64, 76], radius=14,
                           fill=(30, 22, 12, 190))
    draw.text((W - 196, 34), counter, font=font_style(30, "sans"),
              fill=(255, 246, 224))
    _progress(draw, W, H, index, total, red)
    return img

def _vote_bars(draw, box, topic, scene, progress=1.0):
    x0, y0, x1, y1 = box
    pair = _vote_pair(topic, scene)
    if not pair:
        _quote_card(draw, box, scene)
        return
    yes, no = pair
    total = max(yes + no, 1)
    draw.text((x0, y0), "THE VOTE COUNT", font=font_style(40, "condensed"), fill=(24, 42, 92))
    for i, (label, val, col) in enumerate([("YES", yes, (24, 140, 66)), ("NO", no, (196, 30, 42))]):
        by = y0 + 84 + i * 118
        draw.text((x0, by), label, font=font_style(44, "condensed"), fill=(30, 30, 30))
        bw = int((x1 - x0 - 300) * val / total * progress)
        draw.rounded_rectangle([x0 + 130, by + 2, x0 + 130 + max(bw, 26), by + 62],
                               radius=12, fill=col + (255,))
        draw.text((x0 + 146 + max(bw, 26), by), f"{int(round(val * progress))}",
                  font=font_style(52, "condensed"), fill=col)
    tx = x0 + 130 + int((x1 - x0 - 300) * 2 / 3)
    for yy in range(y0 + 70, y0 + 330, 26):
        draw.line([(tx, yy), (tx, yy + 15)], fill=(18, 18, 20), width=5)
    draw.text((tx - 70, y0 + 336), "2/3 NEEDED", font=font_style(32, "condensed"),
              fill=(18, 18, 20))

def _seat_dots(draw, box, scene):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "100 SEATS — WHO HOLDS THE LINE?", font=font_style(38, "condensed"),
              fill=(24, 42, 92))
    try:
        filled = int(float(str(scene.get("big_number", "67")).replace("$", "").replace(",", "").rstrip("BMKbm")))
    except Exception:
        filled = 67
    filled = max(0, min(100, filled))
    cols, rows, r = 20, 5, 17
    gx = (x1 - x0 - 40) / cols; gy = 62
    for i in range(100):
        cx = x0 + 24 + (i % cols) * gx; cy = y0 + 96 + (i // cols) * gy
        col = (24, 92, 52) if i < filled else (196, 30, 42)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (255,))
    # threshold marker: 67th dot par ring (grid mein seedhi line ghalat jagah aati)
    ti = 66
    tx = x0 + 24 + (ti % cols) * gx; ty = y0 + 96 + (ti // cols) * gy
    draw.ellipse([tx - r - 9, ty - r - 9, tx + r + 9, ty + r + 9],
                 outline=(20, 20, 20), width=6)
    draw.text((x0, y1 - 54), "Ring marks the 67-vote threshold.",
              font=font_style(32, "sans", bold=False), fill=(90, 90, 100))


def _timeline_card(draw, box, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "TIMELINE — REWIND", font=font_style(38, "condensed"),
              fill=(24, 42, 92))
    steps = ["The\nAnnouncement", "The\nReaction", "The\nVote",
             "What\nComes Next"]
    ly = y0 + int((y1 - y0) * 0.52)
    draw.line([(x0 + 30, ly), (x0 + 30 + (x1 - x0 - 60) * progress, ly)], fill=(24, 42, 92), width=7)
    for i, step in enumerate(steps):
        if progress < (i + 0.5) / len(steps):
            continue
        cx = x0 + 80 + i * ((x1 - x0 - 160) / 3)
        draw.ellipse([cx - 28, ly - 28, cx + 28, ly + 28],
                     fill=(196, 30, 42, 255), outline=(255, 255, 255), width=4)
        draw.text((cx - 10, ly - 22), str(i + 1),
                  font=font_style(36, "condensed"), fill=(255, 255, 255))
        fnt = font_style(28, "sans")
        for j, line in enumerate(step.split("\n")):
            tw = draw.textlength(line, font=fnt)
            draw.text((cx - tw / 2, ly + 44 + j * 34), line, font=fnt,
                      fill=(30, 30, 30))

def _vote_pair(topic, scene):
    vote = scene.get("vote") or _extract_vote(
        (scene.get("narration") or "") + " " + (topic or ""))
    if vote:
        return float(vote["yes"]), float(vote["no"])
    return None

def _tracked_text(draw, xy, text, fnt, fill, tracking=6):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill)
        x += draw.textlength(ch, font=fnt) + tracking
    return x

def _tracked_width(draw, text, fnt, tracking=6):
    return sum(draw.textlength(ch, font=fnt) + tracking for ch in text)

def _highlight_headline(draw, headline, x, y, max_w, highlight="", progress=1.0):
    """Serif black headline, key phrase ke peechay pale-yellow highlighter."""
    fnt, lines = _fit_font(draw, headline, max_w, 270, "serif", 96, min_size=48)
    hl = (highlight or "").strip()
    if not hl or hl.lower() not in headline.lower():
        dated = re.search(r"(\d+\s*[-–]\s*\d+|\$[\d,.]+[BMK]?|\d{1,2}\s+"
                          r"(?:January|February|March|April|May|June|July|August|"
                          r"September|October|November|December)|\d[\d,.]*\s*"
                          r"(?:million|billion|pages|votes?|seats?))",
                          headline, re.I)
        hl = dated.group(1) if dated else ""
    for line in lines[:3]:
        idx = line.lower().find(hl.lower()) if hl else -1
        if idx >= 0:
            pre = line[:idx]
            hx = x + draw.textlength(pre, font=fnt)
            hw = draw.textlength(line[idx:idx + len(hl)], font=fnt) * progress
            draw.rectangle([hx - 8, y + fnt.size * 0.16, hx + hw + 8,
                            y + fnt.size * 1.02], fill=(252, 238, 150, 255))
        _extruded_text(draw, (x, y), line, fnt, (18, 18, 20), depth=5,
                       shadow=(172, 166, 154))
        y += int(fnt.size * 1.16)
    return y


def _dot_grid(draw, box, total, yes, no, cols, title, threshold_label, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), title, font=font_style(38, "condensed"),
              fill=(24, 42, 92))
    if total > 200:
        cols = 45
    elif total > 60:
        cols = 25
    rows = math.ceil(total / cols)
    grid_top = y0 + 66
    grid_bottom = y1 - 168
    gx = (x1 - x0 - 16) / cols
    gy = max(12, (grid_bottom - grid_top) / max(rows, 1))
    r = max(4, min(13, gx * 0.36, gy * 0.38))
    yes_i, no_i = int(round(yes * progress)), int(round(no * progress))
    for i in range(total):
        cx = x0 + 10 + (i % cols) * gx
        cy = grid_top + (i // cols) * gy + gy / 2
        col = (28, 140, 66) if i < yes_i else \
            (196, 30, 42) if i < yes_i + no_i else (196, 198, 204)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col + (255,))
    by = grid_bottom + 14
    draw.text((x0, by), f"{int(round(yes * progress))} YES", font=font_style(58, "condensed"),
              fill=(28, 140, 66))
    nw = draw.textlength(f"{int(round(yes * progress))} YES", font=font_style(58, "condensed"))
    draw.text((x0 + nw + 40, by), f"{int(round(no * progress))} NO",
              font=font_style(58, "condensed"), fill=(196, 30, 42))
    draw.text((x0, by + 72), threshold_label,
              font=font_style(32, "sans"), fill=(24, 42, 92))


def _map_card(draw, box, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "WHERE IT LANDS", font=font_style(38, "condensed"),
              fill=(24, 42, 92))
    pts = [(0.04,0.34),(0.10,0.20),(0.22,0.16),(0.34,0.20),(0.44,0.14),
           (0.56,0.18),(0.66,0.12),(0.76,0.20),(0.84,0.16),(0.92,0.26),
           (0.96,0.36),(0.90,0.46),(0.88,0.58),(0.84,0.74),(0.86,0.88),
           (0.80,0.90),(0.76,0.76),(0.66,0.70),(0.58,0.78),(0.50,0.72),
           (0.44,0.82),(0.36,0.78),(0.28,0.66),(0.16,0.62),(0.08,0.50),
           (0.03,0.44)]
    mw, mh = x1 - x0 - 40, y1 - y0 - 150
    poly = [(x0 + 20 + px * mw, y0 + 66 + py * mh) for px, py in pts]
    draw.polygon(poly, fill=(226, 233, 246, 255), outline=(24, 42, 92), width=4)
    pins = [("CALIFORNIA", 0.10, 0.44), ("TEXAS", 0.50, 0.70),
            ("WASHINGTON, D.C.", 0.85, 0.38)]
    # route line pins ke darmiyan progress ke saath banti hai
    route = [(x0 + 20 + px * mw, y0 + 66 + py * mh) for _, px, py in pins]
    if len(route) > 1 and progress > 0.15:
        seg = min(len(route) - 1, max(1, int(progress * len(route))))
        draw.line(route[:seg + 1], fill=(196, 30, 42), width=5)
    for pin_i, (label, px, py) in enumerate(pins):
        if progress < (pin_i + 0.4) / len(pins):
            continue
        drop = int((1 - min(1, progress * 1.6)) * 70)
        cx, cy = x0 + 20 + px * mw, y0 + 66 + py * mh - drop
        draw.ellipse([cx - 11, cy - 11, cx + 11, cy + 11],
                     fill=(196, 30, 42, 255), outline=(255, 255, 255), width=3)
        fnt = font_style(25, "condensed")
        tw = draw.textlength(label, font=fnt)
        lx = min(max(cx - tw / 2, x0), x1 - tw)
        ly = min(cy + 16, y1 - 44)
        draw.rectangle([lx - 7, ly, lx + tw + 7, ly + 36],
                       fill=(255, 255, 255, 235))
        draw.text((lx, ly + 4), label, font=fnt, fill=(18, 18, 20))

def _clock_card(draw, box, scene, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "THE DEADLINE", font=font_style(40, "condensed"),
              fill=(196, 30, 42))
    cx, cy, r = x0 + 190, y0 + int((y1 - y0) * 0.58), min(150, int((y1 - y0) * 0.36))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 255),
                 outline=(18, 18, 20), width=10)
    for i in range(12):
        a = math.radians(i * 30 - 90)
        draw.line([(cx + (r - 34) * math.cos(a), cy + (r - 34) * math.sin(a)),
                   (cx + (r - 12) * math.cos(a), cy + (r - 12) * math.sin(a))],
                  fill=(18, 18, 20), width=7)
    for ang, ln, wd, col in [(-50, 104, 13, (18, 18, 20)),
                             (55, 150, 9, (18, 18, 20)),
                             (160, 166, 5, (196, 30, 42))]:
        a = math.radians(ang - 90)
        draw.line([(cx, cy), (cx + ln * math.cos(a), cy + ln * math.sin(a))],
                  fill=col, width=wd)
    draw.ellipse([cx - 16, cy - 16, cx + 16, cy + 16], fill=(196, 30, 42, 255))
    tx = x0 + 380
    draw.text((tx, y0 + 90), str(scene.get("deadline") or "TIME IS\nRUNNING OUT"),
              font=font_style(60, "condensed"), fill=(18, 18, 20))
    draw.rectangle([tx, y0 + 250, tx + 280, y0 + 262], fill=(252, 238, 150, 255))
    draw.text((tx, y0 + 282), "Every day counts\nfrom here.",
              font=font_style(34, "sans", bold=False), fill=(90, 90, 100))

def _document_card(draw, box, scene, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "THE DOCUMENT", font=font_style(40, "condensed"),
              fill=(24, 42, 92))
    dx0, dy0, dx1, dy1 = x0 + 60, y0 + 70, x0 + 470, y1 - 24
    draw.rectangle([dx0 + 14, dy0 + 14, dx1 + 14, dy1 + 14],
                   fill=(210, 208, 198, 255))
    draw.rectangle([dx0, dy0, dx1, dy1], fill=(255, 255, 252, 255),
                   outline=(120, 120, 128), width=3)
    draw.rectangle([dx0 + 44, dy0 + 40, dx1 - 44, dy0 + 58],
                   fill=(252, 238, 150, 255))
    draw.text((dx0 + 52, dy0 + 34), "OFFICIAL RECORD",
              font=font_style(34, "mono"), fill=(18, 18, 20))
    rng = random.Random(11)
    ly = dy0 + 116
    while ly < dy1 - 60:
        w = rng.randint(int((dx1 - dx0) * 0.55), dx1 - dx0 - 88)
        draw.rectangle([dx0 + 44, ly, dx0 + 44 + w, ly + 13],
                       fill=(178, 180, 188, 255))
        ly += 44
    # red stamp, rotated
    stext = str(scene.get("stamp") or "")[:22]
    if not stext:
        draw.text((x0 + 510, y0 + 110), "The record is\nnow public.",
                  font=font_style(38, "sans", bold=False), fill=(90, 90, 100))
        return
    stamp = Image.new("RGBA", (620, 170), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sd.rounded_rectangle([8, 8, 612, 162], radius=18,
                         outline=(196, 30, 42, 240), width=10)
    sf = font_style(58, "condensed")
    while sd.textlength(stext, font=sf) > 560 and sf.size > 30:
        sf = font_style(sf.size - 6, "condensed")
    sd.text(((620 - sd.textlength(stext, font=sf)) / 2, 48), stext,
            font=sf, fill=(196, 30, 42, 240))
    stamp = stamp.rotate(11, expand=True, resample=Image.BICUBIC)
    stamp = stamp.resize((420, int(420 * stamp.height / stamp.width)),
                         Image.LANCZOS)
    # draw object ke peechay wali image par paste (caller refresh karega)
    draw._image.paste(stamp, (int(x0 + 120), int(y0 + 190)), stamp)
    draw.text((x0 + 510, y0 + 110), "The record is\nnow public.",
              font=font_style(38, "sans", bold=False), fill=(90, 90, 100))


def _big_stat_card(draw, box, scene, progress=1.0):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "THE SCALE OF IT", font=font_style(38, "condensed"),
              fill=(196, 30, 42))
    num = str(scene.get("big_number") or "")
    num_match = re.search(r"[\d,.]+", num)
    if num_match and progress < 1:
        try:
            value = float(num_match.group(0).replace(",", "")) * progress
            shown = f"{value:.1f}" if "." in num_match.group(0) else f"{int(round(value))}"
            num = num[:num_match.start()] + shown + num[num_match.end():]
        except Exception:
            pass
    nf, nlines = _fit_font(draw, num, x1 - x0 - 30, 150, "condensed", 150,
                           min_size=56)
    draw.rectangle([x0, y0 + 78, x0 + draw.textlength(nlines[0], font=nf) + 28,
                    y0 + 78 + nf.size], fill=(252, 238, 150, 255))
    draw.text((x0 + 12, y0 + 68), nlines[0], font=nf, fill=(18, 18, 20))
    sy = y1 - 92
    draw.rectangle([x0, sy, x1, sy + 26], fill=(226, 228, 234, 255))
    draw.rectangle([x0, sy, x0 + (x1 - x0) * 0.78 * progress, sy + 26],
                   fill=(24, 42, 92, 255))
    mx = x0 + (x1 - x0) * 0.78 * progress
    draw.polygon([(mx, sy - 8), (mx - 17, sy - 40), (mx + 17, sy - 40)],
                 fill=(196, 30, 42, 255))
    for frac, lab in [(0, "0"), (0.5, "HALF"), (1.0, "FULL SCALE")]:
        lx = x0 + (x1 - x0) * frac
        fnt = font_style(25, "sans")
        draw.text((min(max(lx - draw.textlength(lab, font=fnt) / 2, x0),
                       x1 - draw.textlength(lab, font=fnt)), sy + 34),
                  lab, font=fnt, fill=(90, 90, 100))


def _donut_card(draw, box, scene, progress=1.0):
    """Percent stat ke liye donut sweep animation."""
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "THE SHARE", font=font_style(38, "condensed"),
              fill=(196, 30, 42))
    match = re.search(r"([\d,.]+)\s*(?:%|percent)", str(scene.get("big_number") or ""), re.I)
    pct = float(match.group(1).replace(",", "")) if match else 50.0
    pct = max(0.0, min(100.0, pct))
    cx, cy = x0 + 210, y0 + int((y1 - y0) * 0.58)
    r = min(150, int((y1 - y0) * 0.36))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(226, 228, 234), width=52)
    sweep = 360 * pct / 100 * progress
    if sweep > 2:
        draw.arc([cx - r, cy - r, cx + r, cy + r], start=-90,
                 end=-90 + sweep, fill=(196, 30, 42), width=52)
    label = f"{pct * progress:g}%"
    lf = font_style(64, "condensed")
    draw.text((cx - draw.textlength(label, font=lf) / 2, cy - 36), label,
              font=lf, fill=(18, 18, 20))
    draw.text((x0 + 410, cy - 60), "of the total\nmeasured here",
              font=font_style(40, "sans", bold=False), fill=(60, 60, 66))

def _quote_card(draw, box, scene, progress=1.0):
    """Number na ho to saaf quote/key-line card — number invent nahi hota."""
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "THE KEY LINE", font=font_style(40, "condensed"),
              fill=(196, 30, 42))
    sentences = _split_sentences(scene.get("narration", ""))
    quote = sentences[0] if sentences else (scene.get("headline") or "")
    quote = _shorten_phrase(quote, max_words=18, min_words=4)
    draw.rectangle([x0, y0 + 76, x0 + 14, y1 - 90], fill=(252, 220, 90, 255))
    fnt, lines = _fit_font(draw, "\u201c" + quote + "\u201d", x1 - x0 - 70,
                           y1 - y0 - 190, "serif", 62, min_size=38)
    y = y0 + 92
    for line in lines[:5]:
        draw.text((x0 + 44, y), line, font=fnt, fill=(18, 18, 20))
        y += int(fnt.size * 1.22)

def _key_points_box(img, box, scene, dark=False, progress=1.0):
    x0, y0, x1, y1 = box
    draw = ImageDraw.Draw(img, "RGBA")
    bg = (24, 30, 48, 235) if dark else (255, 255, 255, 242)
    fg = (255, 255, 255) if dark else (18, 18, 20)
    draw.rounded_rectangle(box, radius=18, fill=bg, outline=(60, 60, 66), width=3)
    draw.text((x0 + 34, y0 + 24), "KEY POINTS", font=font_style(34, "condensed"),
              fill=(252, 220, 90) if dark else (196, 30, 42))
    points = [b for b in scene.get("bullets", []) if b][:3] or \
        _key_points(scene.get("narration", ""), scene.get("headline", ""))
    y = y0 + 84
    for bi, point in enumerate(points):
        bp = _ease((progress - 0.25 - bi * 0.2) / 0.3)
        if bp <= 0:
            y += 104
            continue
        bx = int((1 - bp) * -56)
        draw.ellipse([x0 + 36 + bx, y + 14, x0 + 54 + bx, y + 32],
                     fill=(196, 30, 42, 255))
        fnt, lines = _fit_font(draw, str(point), x1 - x0 - 130, 86, "sans", 40,
                               min_size=30, bold=False)
        for line in lines[:2]:
            draw.text((x0 + 76 + bx, y), line, font=fnt, fill=fg)
            y += int(fnt.size * 1.18)
        y += 18
        if y > y1 - 60:
            break
    return img

def _capitol_panel(w, h):
    panel = Image.new("RGB", (w, h), (214, 226, 242))
    pd = ImageDraw.Draw(panel, "RGBA")
    for yy in range(h):
        pd.line([(0, yy), (w, yy)],
                fill=(int(186 + yy * 60 / h), int(208 + yy * 30 / h), 242))
    cx = w // 2
    pd.pieslice([cx - 104, int(h * .04), cx + 104, int(h * .34)],
                start=180, end=360, fill=(248, 248, 250),
                outline=(170, 178, 196), width=3)
    pd.rectangle([cx - 104, int(h * .185), cx + 104, int(h * .24)],
                 fill=(240, 240, 244))
    pd.rectangle([cx - 14, int(h * .015), cx + 14, int(h * .07)],
                 fill=(248, 248, 250))
    pd.polygon([(cx, int(h * .24)), (int(w * .10), int(h * .42)),
                (int(w * .90), int(h * .42))], fill=(246, 246, 249))
    pd.rectangle([int(w * .08), int(h * .42), int(w * .92), int(h * .48)],
                 fill=(232, 232, 238))
    for i in range(7):
        x = int(w * .13) + i * int(w * .105)
        pd.rectangle([x, int(h * .48), x + int(w * .055), int(h * .86)],
                     fill=(252, 252, 254), outline=(170, 178, 196))
    pd.rectangle([int(w * .06), int(h * .86), int(w * .94), int(h * .92)],
                 fill=(226, 226, 234))
    pd.rectangle([0, int(h * .92), w, h], fill=(96, 128, 84))
    return panel


def _draw_politics_scene(scene, index, total, topic, channel, ref_image=None,
                         reveal=2, progress=1.0, zoom_t=1.0):
    """Editorial slide, frame bhara hua: headline upar, bara AI panel
    left (caption bar ke saath), right column mein infographic card +
    key points. reveal 0 = headline+panel+key points (foran bhara frame),
    reveal 1/2 = + infographic. Placeholder source/channel/portrait
    kabhi nahi — sirf asal script data."""
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (250, 247, 238))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle([30, 30, W - 30, H - 30], outline=(60, 60, 66), width=3)
    navy, red, ink = (18, 38, 92), (196, 30, 42), (18, 18, 20)
    # source line sirf asal source ho to
    source = str(scene.get("source") or "").strip()
    if source and "verified source" not in source:
        sf = font_style(27, "mono", bold=False)
        draw.text((W - 80 - draw.textlength(source[:64], font=sf), 50),
                  source[:64], font=sf, fill=(96, 96, 104))
    counter = f"{index + 1:02d} / {total:02d}"
    draw.text((80, 50), counter, font=font_style(30, "mono"), fill=ink)
    name = _display_channel(channel)
    if name:
        nf = font_style(30, "condensed")
        draw.text((W - 80 - draw.textlength(name.upper(), font=nf), 50)
                  if not source else (250, 50), name.upper()[:36],
                  font=nf, fill=navy)
    kicker = _kinetic_words((scene.get("kicker") or "WASHINGTON, D.C.").upper()[:44], progress) if progress < 1 else (scene.get("kicker") or "WASHINGTON, D.C.").upper()[:44]
    kf = font_style(38, "condensed")
    draw.rectangle([80, 98, 94, 142], fill=red + (255,))
    _tracked_text(draw, (114, 100), kicker, kf, red, tracking=5)
    headline = _kinetic_words(scene.get("headline") or scene.get("title") or topic, progress, scene.get("_kinetic_mode", index % 5))
    y = _highlight_headline(draw, headline,
                            80 + int((1 - _ease(progress)) * -36), 162, 1760,
                            scene.get("highlight", ""), progress)
    draw.rectangle([80, y + 12, W - 80, y + 15], fill=ink + (255,))
    draw.rectangle([80, y + 22, W - 80, y + 24], fill=ink + (160,))
    top = y + 52
    bottom = 1004
    # left: bara panel + caption bar (frame ka sab se bara hissa)
    frame = (80, top, 1010, bottom - 58)
    panel_name = scene.get("panel") or _choose_panel(scene, "politics", index)
    _zoom = 1.0 + 0.12 * _ease(zoom_t)
    _pan = (-0.8 + 1.6 * _ease(zoom_t)) * (1 if index % 2 == 0 else -1)
    if ref_image:
        panel = _cover_zoom(Image.open(ref_image), frame[2] - frame[0],
                            frame[3] - frame[1], _zoom, _pan)
        caption = str(scene.get("photo_caption") or
                      PANEL_CAPTIONS.get(panel_name, "WASHINGTON, D.C.")).upper()
    else:
        raw = _load_panel(panel_name)
        panel = _cover_zoom(raw, frame[2] - frame[0],
                            frame[3] - frame[1], _zoom, _pan) if raw is not None else \
            _capitol_panel(frame[2] - frame[0], frame[3] - frame[1])
        caption = PANEL_CAPTIONS.get(panel_name, "WASHINGTON, D.C.")
    img.paste(panel, (frame[0], frame[1]))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle(frame, outline=ink, width=5)
    draw.rectangle([frame[0], frame[3], frame[2], bottom],
                   fill=(18, 18, 20, 255))
    _tracked_text(draw, (frame[0] + 24, frame[3] + 13), caption[:52],
                  font_style(31, "condensed"), (255, 255, 255), tracking=3)
    # portrait circle sirf asal naam script/title mein ho to
    pname = str(scene.get("portrait_name") or "").strip()
    if pname:
        pcx, pcy, pr = frame[2] - 118, frame[3] - 118, 96
        portrait = Image.new("RGB", (pr * 2, pr * 2), (226, 233, 246))
        sprite = _load_sprite("politician_left")
        if sprite is not None:
            head = sprite.crop((0, 0, sprite.width,
                                int(sprite.height * 0.52)))
            head = head.resize((int(head.width * pr * 2 / head.height),
                                pr * 2), Image.LANCZOS)
            portrait.paste(head, ((pr * 2 - head.width) // 2, 0), head)
        mask = Image.new("L", (pr * 2, pr * 2), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, pr * 2, pr * 2], fill=255)
        img.paste(portrait, (pcx - pr, pcy - pr), mask)
        draw = ImageDraw.Draw(img, "RGBA")
        draw.ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr],
                     outline=(255, 255, 255), width=6)
        label = pname.upper()[:26]
        lf = font_style(30, "condensed")
        lw = draw.textlength(label, font=lf) + 44
        draw.rounded_rectangle([pcx - lw / 2, pcy + pr + 6, pcx + lw / 2,
                                pcy + pr + 58], radius=12,
                               fill=(255, 255, 255, 245),
                               outline=(60, 60, 66), width=2)
        draw.text((pcx - draw.textlength(label, font=lf) / 2, pcy + pr + 14),
                  label, font=lf, fill=ink)
    # right column: infographic card (reveal>=1) + key points hamesha
    right = (1046, top, 1840, bottom)
    card_h = int((bottom - top) * 0.58)
    if reveal >= 1:
        card = (right[0], top, right[2], top + card_h)
        draw.rectangle(card, fill=(255, 255, 255, 255), outline=(60, 60, 66),
                       width=3)
        inner = (card[0] + 40, card[1] + 32, card[2] - 40, card[3] - 24)
        dtype = scene.get("data_type") or "quote"
        pair = _vote_pair(topic, scene)
        if dtype in ("house_dots", "senate_dots", "vote_bars") and not pair:
            dtype = "quote"
        if dtype == "house_dots":
            _dot_grid(draw, inner, 435, pair[0], pair[1], 29,
                      "HOUSE — 435 SEATS", "2/3 NEEDED TO OVERRIDE: 290", progress)
        elif dtype == "senate_dots":
            _dot_grid(draw, inner, 100, pair[0], pair[1], 20,
                      "SENATE — 100 SEATS", "2/3 NEEDED: 67", progress)
        elif dtype == "vote_bars":
            _vote_bars(draw, inner, topic, scene, progress)
        elif dtype == "map":
            _map_card(draw, inner, progress)
        elif dtype == "clock":
            _clock_card(draw, inner, scene, progress)
        elif dtype == "document":
            _document_card(draw, inner, scene, progress)
            draw = ImageDraw.Draw(img, "RGBA")
        elif dtype == "timeline":
            _timeline_card(draw, inner, progress)
        elif dtype == "big_stat" and scene.get("big_number"):
            if re.search(r"%|percent", str(scene["big_number"]), re.I):
                _donut_card(draw, inner, scene, progress)
            else:
                _big_stat_card(draw, inner, scene, progress)
        else:
            _quote_card(draw, inner, scene, progress)
        kp_box = (right[0], top + card_h + 24, right[2], bottom)
    else:
        # pehla sub-frame bhi bhara hua: key points poori right column
        kp_box = (right[0], top, right[2], bottom)
    img = _key_points_box(img, kp_box, scene, progress=progress)
    draw = ImageDraw.Draw(img, "RGBA")
    _progress(draw, W, H, index, total, red)
    return img


# ------------------------------------------- whiteboard + stick figure
def _sketch_line(draw, pts, progress, fill=(40, 40, 48), width=7):
    """Line-art draw-on: polyline progress ke hisaab se banti hai."""
    if len(pts) < 2 or progress <= 0:
        return
    segs = []
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        segs.append(ln); total += ln
    budget = total * min(1.0, progress)
    for (a, b), ln in zip(zip(pts, pts[1:]), segs):
        if budget <= 0:
            break
        frac = min(1.0, budget / ln) if ln else 1.0
        end = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
        draw.line([a, end], fill=fill, width=width, joint="curve")
        budget -= ln


def _sketch_icon(draw, kind, cx, cy, size, progress, color=(40, 40, 48)):
    """Hand-drawn icons: sun/heart/book/house/arrow/check/cross."""
    r = size / 2
    if kind == "sun":
        pts = [(cx + r * 0.55 * math.cos(a), cy + r * 0.55 * math.sin(a))
               for a in [i * math.pi / 10 for i in range(21)]]
        _sketch_line(draw, pts, progress, color, 7)
        for i in range(8):
            a = i * math.pi / 4
            _sketch_line(draw, [(cx + r * 0.72 * math.cos(a), cy + r * 0.72 * math.sin(a)),
                                (cx + r * math.cos(a), cy + r * math.sin(a))],
                         progress, color, 7)
    elif kind == "heart":
        pts = []
        for i in range(41):
            t = i / 40 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append((cx + x * r / 17, cy - y * r / 17))
        _sketch_line(draw, pts, progress, (196, 30, 42), 8)
    elif kind == "book":
        _sketch_line(draw, [(cx - r, cy - r * 0.7), (cx, cy - r * 0.45),
                            (cx + r, cy - r * 0.7), (cx + r, cy + r * 0.7),
                            (cx, cy + r * 0.45), (cx - r, cy + r * 0.7),
                            (cx - r, cy - r * 0.7)], progress, color, 7)
        _sketch_line(draw, [(cx, cy - r * 0.45), (cx, cy + r * 0.45)],
                     progress, color, 6)
    elif kind == "house":
        _sketch_line(draw, [(cx - r, cy), (cx, cy - r), (cx + r, cy),
                            (cx + r * 0.8, cy), (cx + r * 0.8, cy + r * 0.8),
                            (cx - r * 0.8, cy + r * 0.8), (cx - r * 0.8, cy),
                            (cx - r, cy)], progress, color, 7)
        _sketch_line(draw, [(cx - r * 0.25, cy + r * 0.8), (cx - r * 0.25, cy + r * 0.15),
                            (cx + r * 0.25, cy + r * 0.15), (cx + r * 0.25, cy + r * 0.8)],
                     progress, color, 6)
    elif kind == "check":
        _sketch_line(draw, [(cx - r, cy), (cx - r * 0.25, cy + r * 0.7),
                            (cx + r, cy - r * 0.8)], progress, (22, 140, 66), 12)
    elif kind == "cross":
        _sketch_line(draw, [(cx - r * 0.7, cy - r * 0.7), (cx + r * 0.7, cy + r * 0.7)],
                     progress, (196, 30, 42), 11)
        _sketch_line(draw, [(cx + r * 0.7, cy - r * 0.7), (cx - r * 0.7, cy + r * 0.7)],
                     progress, (196, 30, 42), 11)
    else:  # arrow
        _sketch_line(draw, [(cx - r, cy + r * 0.6), (cx - r * 0.2, cy - r * 0.1),
                            (cx + r * 0.45, cy + r * 0.25), (cx + r, cy - r * 0.7)],
                     progress, (196, 30, 42), 9)
        _sketch_line(draw, [(cx + r * 0.45, cy - r * 0.72), (cx + r, cy - r * 0.7),
                            (cx + r * 0.95, cy - r * 0.1)], progress, (196, 30, 42), 9)


def _icon_for(scene, index):
    text = (scene.get("narration", "") + " " + scene.get("headline", "")).lower()
    for kind, pat in [("heart", r"love|heart|mercy|compassion"),
                      ("book", r"bible|scripture|verse|word|book|read"),
                      ("house", r"home|house|family|church|funeral"),
                      ("sun", r"morning|light|hope|new day|sunrise|dawn"),
                      ("cross", r"never|danger|warning|sin|mistake|stop"),
                      ("check", r"right|blessing|promise|answer|yes|success")]:
        if re.search(pat, text):
            return kind
    return ["arrow", "sun", "check", "heart"][index % 4]


def _draw_whiteboard_scene(scene, index, total, topic, channel,
                           ref_image=None, progress=1.0, zoom_t=1.0):
    """Handwritten whiteboard: cream board, text stroke-by-stroke draw-on
    (mask reveal), marker underline sweep, sketch icon draw-in,
    hand-font bullets with check marks. Reference faith look."""
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (252, 250, 242))
    draw = ImageDraw.Draw(img, "RGBA")
    for gx in range(60, W, 60):
        for gy in range(60, H, 60):
            draw.ellipse([gx - 2, gy - 2, gx + 2, gy + 2], fill=(226, 222, 208))
    draw.rectangle([26, 26, W - 26, H - 26], outline=(120, 116, 104), width=4)
    ink, red, navy = (36, 36, 44), (196, 30, 42), (24, 42, 92)
    kicker = (scene.get("kicker") or "LET'S DRAW IT").upper()[:40]
    draw.text((90, 64), kicker, font=font_style(38, "hand"), fill=red)
    counter = f"{index + 1:02d} / {total:02d}"
    draw.text((W - 220, 64), counter, font=font_style(34, "hand"), fill=ink)
    # headline draw-on: overlay par likho, mask width progress se khule
    headline = scene.get("headline") or scene.get("title") or topic
    fnt, lines = _fit_font(draw, headline, 1180, 400, "hand", 118, min_size=58)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    y = 150
    for line in lines[:3]:
        od.text((90, y), line, font=fnt, fill=navy + (255,))
        y += int(fnt.size * 1.18)
    reveal_w = int(90 + 1250 * _ease(progress / 0.85))
    img.paste(overlay.crop((0, 0, max(0, reveal_w), H)), (0, 0),
              overlay.crop((0, 0, max(0, reveal_w), H)))
    draw = ImageDraw.Draw(img, "RGBA")
    # marker underline sweep
    uw = int(760 * _ease((progress - 0.35) / 0.4))
    if uw > 0:
        draw.line([(96, y + 18), (96 + uw, y + 10)], fill=(252, 220, 90), width=22)
        draw.line([(96, y + 16), (96 + uw, y + 8)], fill=red, width=7)
    # sketch icon right, draw-in
    icon_p = _ease((progress - 0.25) / 0.6)
    _sketch_icon(draw, _icon_for(scene, index), 1580, 330, 380, icon_p)
    draw.ellipse([1390, 140, 1770, 520], outline=(200, 196, 182), width=4)
    # reference / big number hand style
    ref = scene.get("reference") or scene.get("big_number") or ""
    if ref:
        rf = font_style(64, "hand")
        draw.text((1420 - draw.textlength(str(ref), font=rf) / 2 + 160, 560),
                  str(ref), font=rf, fill=red)
    # bullets hand font, check draw-in, stagger
    points = [b for b in scene.get("bullets", []) if b][:3] or \
        _key_points(scene.get("narration", ""), headline)
    by = max(y + 90, 620)
    for bi, point in enumerate(points):
        bp = _ease((progress - 0.45 - bi * 0.16) / 0.3)
        if bp <= 0:
            by += 96
            continue
        _sketch_icon(draw, "check", 128, by + 30, 56, bp)
        bf, blines = _fit_font(draw, str(point), 1120, 84, "hand", 56,
                               min_size=38, bold=False)
        draw.text((180, by), blines[0] if blines else str(point),
                  font=bf, fill=ink)
        by += 96
        if by > 930:
            break
    # chhota stick figure neeche right, point karta hua (halki harkat)
    bob = int(math.sin(zoom_t * math.pi * 6) * 6)
    _stick_figure(draw, 1700, 880 + bob, s=0.85, pose="point", color=ink)
    name = _display_channel(channel)
    if name:
        draw.text((90, H - 84), name, font=font_style(36, "hand"), fill=(110, 106, 96))
    _progress(draw, W, H, index, total, red)
    return img


def _stick_action(scene):
    text = (scene.get("narration", "") + " " + scene.get("headline", "")).lower()
    for action, pat in [
            ("pray", r"pray|prayer|kneel|worship|god|lord|church|faith"),
            ("run", r"run|ran|escape|hurry|rush|chase|flee"),
            ("fall", r"fall|fell|collapse|broken|fail|lost|death|funeral"),
            ("celebrate", r"celebrat|victory|won|joy|blessing|success|miracle|rise|risen"),
            ("think", r"think|wonder|question|why|decide|choose|mind|dream"),
            ("point", r"never|warning|danger|listen|look|see|watch|stop"),
            ("walk", r"walk|journey|road|went|travel|step|follow")]:
        if re.search(pat, text):
            return action
    return ["walk", "point", "think", "celebrate"][hash(text) % 4]


def _animated_stick(draw, cx, ground, scale, action, phase, progress,
                    color=(30, 30, 36)):
    """Joint-animated stick figure: walk/run legs swing, pray kneel,
    celebrate jump, fall rotate, think bubble, point arm."""
    s = scale
    jump = abs(math.sin(phase)) * 46 * s if action == "celebrate" else 0
    kneel = 62 * s if action == "pray" else 0
    hip_y = ground - 150 * s + kneel - jump
    shoulder_y = hip_y - 128 * s
    head_r = 44 * s
    lean = {"run": 26, "walk": 10, "pray": 20, "fall": 0}.get(action, 0) * s
    head_cx = cx + lean
    head_cy = shoulder_y - head_r - 8 * s + (16 * s if action == "pray" else 0)
    if action == "fall":
        # progress par zameen par girta hai
        drop = _ease(progress) 
        hip_y = ground - 150 * s + drop * 118 * s
        shoulder_y = hip_y - 128 * s * (1 - drop * 0.82)
        head_cx = cx + drop * 150 * s
        head_cy = shoulder_y - head_r
    wdt = max(6, int(13 * s))
    # legs
    if action in ("walk", "run"):
        amp = 62 * s if action == "run" else 44 * s
        for sign in (1, -1):
            swing = math.sin(phase + (0 if sign > 0 else math.pi))
            knee = (cx + swing * amp * 0.55, (hip_y + ground) / 2)
            foot = (cx + swing * amp, ground - max(0, math.cos(phase + (0 if sign > 0 else math.pi))) * 34 * s)
            draw.line([(cx, hip_y), knee, foot], fill=color, width=wdt, joint="curve")
    elif action == "pray":
        draw.line([(cx, hip_y), (cx + 6 * s, ground - 4 * s), (cx - 104 * s, ground)],
                  fill=color, width=wdt, joint="curve")
        draw.line([(cx, hip_y), (cx + 58 * s, ground - 52 * s), (cx + 58 * s, ground)],
                  fill=color, width=wdt, joint="curve")
    elif action == "fall":
        draw.line([(cx, hip_y), (cx - 130 * s, ground - 6 * s)],
                  fill=color, width=wdt)
        draw.line([(cx, hip_y), (cx - 96 * s, ground - 44 * s)],
                  fill=color, width=wdt)
    else:
        spread = 54 * s if action == "celebrate" else 42 * s
        draw.line([(cx, hip_y), (cx - spread, ground - jump * 0.4)],
                  fill=color, width=wdt)
        draw.line([(cx, hip_y), (cx + spread, ground - jump * 0.4)],
                  fill=color, width=wdt)
    # torso + head
    draw.line([(cx, hip_y), (head_cx, shoulder_y)], fill=color, width=wdt)
    draw.ellipse([head_cx - head_r, head_cy - head_r,
                  head_cx + head_r, head_cy + head_r],
                 outline=color, width=wdt, fill=(255, 255, 255))
    eye_y = head_cy - 6 * s
    draw.ellipse([head_cx + 8 * s, eye_y, head_cx + 18 * s, eye_y + 10 * s], fill=color)
    if action in ("celebrate", "walk", "run"):
        draw.arc([head_cx - 4 * s, head_cy + 2 * s, head_cx + 30 * s, head_cy + 30 * s],
                 start=10, end=130, fill=color, width=max(4, int(6 * s)))
    elif action == "fall":
        draw.line([(head_cx + 2 * s, head_cy + 22 * s),
                   (head_cx + 28 * s, head_cy + 16 * s)], fill=color, width=6)
    # arms
    sh = (head_cx, shoulder_y + 14 * s)
    if action == "point":
        draw.line([sh, (sh[0] + 118 * s, sh[1] - 66 * s)], fill=color, width=wdt)
        draw.line([sh, (sh[0] - 62 * s, sh[1] + 84 * s)], fill=color, width=wdt)
    elif action == "pray":
        hands = (sh[0] + 74 * s, sh[1] + 42 * s)
        draw.line([sh, (sh[0] + 52 * s, sh[1] + 78 * s), hands],
                  fill=color, width=wdt, joint="curve")
        draw.line([sh, (sh[0] + 16 * s, sh[1] + 92 * s), hands],
                  fill=color, width=wdt, joint="curve")
    elif action == "celebrate":
        wave = math.sin(phase * 2) * 22 * s
        draw.line([sh, (sh[0] - 96 * s, sh[1] - 104 * s + wave)], fill=color, width=wdt)
        draw.line([sh, (sh[0] + 96 * s, sh[1] - 104 * s - wave)], fill=color, width=wdt)
    elif action == "think":
        draw.line([sh, (sh[0] + 66 * s, sh[1] + 62 * s),
                   (head_cx + 30 * s, head_cy + 34 * s)], fill=color, width=wdt, joint="curve")
        draw.line([sh, (sh[0] - 58 * s, sh[1] + 88 * s)], fill=color, width=wdt)
        for i in range(3):
            if progress > 0.3 + i * 0.2:
                bx = head_cx + (86 + i * 62) * s
                by = head_cy - (52 + i * 46) * s
                br = (20 + i * 15) * s
                draw.ellipse([bx - br, by - br * 0.72, bx + br, by + br * 0.72],
                             outline=color, width=5, fill=(255, 255, 255))
        if progress > 0.75:
            draw.text((head_cx + 196 * s, head_cy - 196 * s), "?",
                      font=font_style(int(84 * s), "sans"), fill=(196, 30, 42))
    elif action in ("walk", "run"):
        amp = 58 * s if action == "run" else 40 * s
        for sign in (1, -1):
            swing = math.sin(phase + (math.pi if sign > 0 else 0))
            hand = (sh[0] + swing * amp, sh[1] + 104 * s)
            elbow = (sh[0] + swing * amp * 0.5, sh[1] + 56 * s)
            draw.line([sh, elbow, hand], fill=color, width=wdt, joint="curve")
    elif action == "fall":
        draw.line([sh, (sh[0] + 96 * s, ground - 30 * s)], fill=color, width=wdt)
        draw.line([sh, (sh[0] - 70 * s, sh[1] + 70 * s)], fill=color, width=wdt)
    else:
        draw.line([sh, (sh[0] - 64 * s, sh[1] + 92 * s)], fill=color, width=wdt)
        draw.line([sh, (sh[0] + 64 * s, sh[1] + 92 * s)], fill=color, width=wdt)


def _draw_stick_scene(scene, index, total, topic, channel,
                      ref_image=None, progress=1.0, zoom_t=1.0):
    """Stick Figure Story: animated figure acts per scene (walk/point/
    pray/run/fall/celebrate/think), simple drawn background, speech
    bubble headline, key points. Captions bottom karaoke alag se."""
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (196, 226, 248))
    draw = ImageDraw.Draw(img, "RGBA")
    for yy in range(0, 760, 8):
        f = yy / 760
        draw.rectangle([0, yy, W, yy + 8],
                       fill=(int(168 + 60 * f), int(210 + 34 * f), 248))
    # sun + clouds drift (zoom_t se harkat)
    sun_x = 1640 + int(math.sin(zoom_t * math.pi * 2) * 30)
    draw.ellipse([sun_x - 78, 62, sun_x + 78, 218], fill=(252, 220, 90),
                 outline=(240, 180, 40), width=6)
    for ci, (cx0, cy0) in enumerate([(320, 150), (880, 110), (1300, 190)]):
        cx = cx0 + int(((zoom_t * 260 + ci * 180) % 420)) - 210
        for dx, dy, r in [(0, 0, 62), (66, 12, 48), (-66, 14, 46), (10, -30, 50)]:
            draw.ellipse([cx + dx - r, cy0 + dy - r * 0.62,
                          cx + dx + r, cy0 + dy + r * 0.62], fill=(255, 255, 255))
    # hills + ground + road
    draw.ellipse([-420, 560, 760, 1080], fill=(150, 198, 120))
    draw.ellipse([980, 520, 2260, 1080], fill=(128, 186, 104))
    draw.rectangle([0, 880, W, H], fill=(104, 168, 88))
    draw.polygon([(0, 1080), (760, 880), (1160, 880), (1920, 1080)],
                 fill=(226, 210, 170))
    for i in range(6):
        yy = 900 + i * 32
        ww = 26 + i * 16
        draw.rectangle([960 - ww // 2, yy, 960 + ww // 2, yy + 14],
                       fill=(255, 255, 255))
    # background building keyword se: church/house/tree
    text = (scene.get("narration", "") + " " + scene.get("headline", "")).lower()
    if re.search(r"church|pray|god|worship", text):
        bx, by = 210, 880
        draw.rectangle([bx, by - 300, bx + 330, by], fill=(250, 246, 236),
                       outline=(90, 80, 70), width=5)
        draw.polygon([(bx - 30, by - 300), (bx + 165, by - 470), (bx + 360, by - 300)],
                     fill=(150, 70, 60), outline=(90, 80, 70))
        draw.rectangle([bx + 135, by - 560, bx + 195, by - 430],
                       fill=(250, 246, 236), outline=(90, 80, 70), width=5)
        draw.line([(bx + 165, by - 640), (bx + 165, by - 540)], fill=(90, 80, 70), width=10)
        draw.line([(bx + 128, by - 606), (bx + 202, by - 606)], fill=(90, 80, 70), width=10)
        draw.rounded_rectangle([bx + 118, by - 190, bx + 212, by], radius=44,
                               fill=(120, 82, 52))
    elif re.search(r"home|house|family|funeral", text):
        _sketch_icon(draw, "house", 380, 700, 360, 1.0, (90, 80, 70))
    else:
        for tx in (250, 1620):
            draw.rectangle([tx - 16, 700, tx + 16, 880], fill=(120, 82, 52))
            draw.ellipse([tx - 120, 470, tx + 120, 730], fill=(84, 150, 76))
    # headline speech bubble top-left, slide-in
    headline = _kinetic_words(scene.get("headline") or scene.get("title") or topic,
                              progress, scene.get("_kinetic_mode", index % 5))
    fnt, lines = _fit_font(draw, headline, 900, 250, "sans", 72, min_size=44)
    slide = int((1 - _ease(progress)) * -36)
    bubble_h = 70 + len(lines[:3]) * int(fnt.size * 1.16)
    draw.rounded_rectangle([70 + slide, 56, 1060 + slide, 56 + bubble_h],
                           radius=34, fill=(255, 255, 255, 248),
                           outline=(30, 30, 36), width=5)
    draw.polygon([(420 + slide, 56 + bubble_h), (520 + slide, 56 + bubble_h),
                  (470 + slide, 56 + bubble_h + 62)], fill=(255, 255, 255),
                 outline=(30, 30, 36))
    y = 92
    for line in lines[:3]:
        draw.text((116 + slide, y), line, font=fnt, fill=(24, 24, 30))
        y += int(fnt.size * 1.16)
    # animated figure
    action = scene.get("stick_action") or _stick_action(scene)
    phase = zoom_t * math.pi * (14 if action == "run" else 9)
    if action in ("walk", "run"):
        cx = int(560 + _ease(zoom_t) * 760)
    else:
        cx = 960
    _animated_stick(draw, cx, 952, 1.55, action, phase, progress)
    # key points bottom-left card (captions ke liye neeche jagah chhori)
    points = [b for b in scene.get("bullets", []) if b][:2] or \
        _key_points(scene.get("narration", ""), headline)[:2]
    card_y = 700
    for bi, point in enumerate(points):
        bp = _ease((progress - 0.4 - bi * 0.2) / 0.3)
        if bp <= 0:
            card_y += 78
            continue
        bx = int((1 - bp) * -80)
        pf, plines = _fit_font(draw, str(point), 560, 62, "sans", 40,
                               min_size=30, bold=False)
        tw = draw.textlength(plines[0] if plines else str(point), font=pf)
        draw.rounded_rectangle([70 + bx, card_y, 150 + bx + tw, card_y + 66],
                               radius=18, fill=(255, 255, 255, 240),
                               outline=(30, 30, 36), width=3)
        draw.ellipse([94 + bx, card_y + 22, 116 + bx, card_y + 44],
                     fill=(196, 30, 42))
        draw.text((132 + bx, card_y + 12), plines[0] if plines else str(point),
                  font=pf, fill=(24, 24, 30))
        card_y += 78
    counter = f"{index + 1:02d} / {total:02d}"
    draw.rounded_rectangle([W - 228, 56, W - 72, 118], radius=16,
                           fill=(8, 10, 18, 190))
    draw.text((W - 204, 70), counter, font=font_style(32, "sans"),
              fill=(255, 255, 255))
    _progress(draw, W, H, index, total, (196, 30, 42))
    return img


# ------------------------------------------------- thumbnail engine v2.1
# Reference formula: 3-5 words only, HUGE condensed caps, bare characters,
# ek accent rang. Poora lamba title thumbnail par KABHI nahi.
_TS = 2  # supersample factor (clean edges, phir 1280x720 par downscale)

def _pt(points):
    return [(x * _TS, y * _TS) for x, y in points]

def _bx(box):
    return [v * _TS for v in box]

def _tfont(size):
    return font_style(int(size * _TS), "condensed")

def _poly(draw, pts, fill, outline=None, width=4):
    draw.polygon(_pt(pts), fill=fill, outline=outline, width=int(width * _TS))

def _ell(draw, box, fill=None, outline=None, width=4):
    draw.ellipse(_bx(box), fill=fill, outline=outline, width=int(width * _TS))

def _line(draw, pts, fill, width=6):
    draw.line(_pt(pts), fill=fill, width=int(width * _TS), joint="curve")

def _rect(draw, box, fill=None, outline=None, width=4):
    draw.rectangle(_bx(box), fill=fill, outline=outline, width=int(width * _TS))

def _rrect(draw, box, radius=18, fill=None, outline=None, width=4):
    draw.rounded_rectangle(_bx(box), radius=int(radius * _TS), fill=fill,
                           outline=outline, width=int(width * _TS))

# ---------------------------------------------------------- hook text (3-5 words)
_THUMB_STOP = {
    "THE", "A", "AN", "OF", "TO", "IN", "ON", "FOR", "AND", "OR", "IS", "ARE",
    "YOU", "YOUR", "THIS", "THAT", "IT", "ITS", "FROM", "BY", "AS",
    "AT", "BE", "WILL", "CAN", "DO", "DOES", "WHAT", "WHEN", "WHO", "WHY",
    "HOW", "IF", "SO", "JUST", "REALLY", "ACTUALLY", "ABOUT", "INTO", "OVER",
    "AFTER", "BEFORE", "THAN", "THEN", "THERE", "THESE", "THOSE", "EVERY",
    "ONE", "ALL", "ANY", "MOST", "MORE", "VERY", "BIBLICAL", "WISDOM",
    "DAY", "EXPLAINED", "GUIDE", "SIMPLE", "FULL", "VIDEO", "WATCH",
}
_THUMB_POWER = {
    "NEVER": 10, "DANGEROUS": 9, "WARNING": 9, "SECRET": 8, "GOD": 8,
    "JESUS": 8, "SENATE": 8, "TRUMP": 8, "HOUSE": 7, "COURT": 7,
    "VOTE": 7, "VOTES": 7, "BLOCKED": 8, "SHOCKER": 8, "EXPOSED": 8,
    "DEMONS": 8, "SIN": 7, "PRAY": 6, "PRAYER": 6, "FAITH": 6, "SOUL": 7,
    "HEAVEN": 7, "HELL": 8, "MISTAKE": 7, "MISTAKES": 7, "STOP": 8,
    "WALK": 5, "ANGRY": 6, "WORRY": 6, "FEAR": 7, "MONEY": 6, "DEATH": 8,
}

def _clean_words(topic):
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", topic or "")
    text = text.replace("—", " ").replace("–", "-").replace("|", " ")
    words = []
    for w in text.upper().split():
        w = w.strip(".,:;!?\"'“”‘’")
        if w:
            words.append(w)
    return words

def _content_words(words):
    return [w for w in words if w not in _THUMB_STOP or w in ("NEVER", "WHY")]

def _top_content(words, count=4):
    """Score ke hisaab se best alfaaz, asal order mein."""
    content = _content_words(words)
    if len(content) <= count:
        return content
    scored = sorted(range(len(content)),
                    key=lambda i: -(_THUMB_POWER.get(content[i], 3)
                                    + min(len(content[i]), 9) / 3 - i * 0.35))
    keep = sorted(scored[:count])
    return [content[i] for i in keep]

def suggest_thumbnail_text(topic, preset="general"):
    """Title se 3-5 alfaaz ka thumbnail hook. UI suggestion ke liye bhi."""
    hooks = _thumb_hooks(topic, preset)
    return hooks[0]["main"] if hooks else "WATCH THIS!"

def _thumb_hooks(topic, preset="general", override=""):
    """3 variants ke hook dicts: main (3-5 words), accent, big (number)."""
    words = _clean_words(topic)
    numbers = _topic_numbers(topic)
    big = numbers[0].strip() if numbers else ""
    override = " ".join(_clean_words(override)[:5])
    if override:
        main = override
        parts = main.split()
        accent = " ".join(parts[-2:]) if preset == "warning" and len(parts) > 3 else ""
        if accent:
            main = " ".join(parts[:-2])
        return [{"main": main, "accent": accent, "big": big},
                {"main": main + ("!" if not main.endswith(("!", "?")) else ""),
                 "accent": accent, "big": big},
                {"main": main, "accent": accent, "big": big}]
    content = _content_words(words)
    upper = " ".join(words)
    if preset == "politics":
        entities = ["SENATE", "HOUSE", "TRUMP", "SUPREME COURT", "CONGRESS",
                    "PRESIDENT", "DEMOCRATS", "REPUBLICANS", "TEXAS", "COURT"]
        entity = next((e for e in entities if e in upper), "")
        actions = [("BLOCKED", "BLOCKED!"), ("VETO", "VETOED!"),
                   ("SUED", "SUED!"), ("WON", "WINS BIG!"), ("LOST", "LOSES!"),
                   ("SHOCK", "SHOCKER!"), ("EXPOSED", "EXPOSED!"),
                   ("COLLAPSE", "COLLAPSE!"), ("DEFEAT", "DEFEATED!"),
                   ("RUSH", "RUSHED!"), ("SPLIT", "SPLIT!")]
        action = next((a for k, a in actions if k in upper), "SHOCKER!")
        if entity:
            main = f"{entity} {action}"
        else:
            main = " ".join(_top_content(words, 3)) + "!"
        alt_word = "VOTES?!" if big and "-" in big else "BOMBSHELL!"
        return [{"main": main, "accent": "", "big": big or "VOTE?!"},
                {"main": alt_word, "accent": entity or "WASHINGTON",
                 "big": big or "VOTE?!"},
                {"main": main.replace("!", "?!"), "accent": "JUST IN",
                 "big": big or "VOTE?!"}]
    if preset == "warning":
        # red-box phrase: AT/IN/WHEN ke baad wala hissa, warna aakhri 2 alfaaz
        accent = ""
        for marker in (" AT ", " IN ", " WHEN ", " BEFORE "):
            if marker in " " + upper + " ":
                tail = (" " + upper + " ").split(marker, 1)[1].split()
                tail = [w for w in tail if w not in _THUMB_STOP and w not in ("WARNING","BIBLICAL","CHRISTIANS")][:2]
                if tail:
                    accent = (marker.strip() + " " + " ".join(tail))[:22]
                break
        if "PRAY" in upper or "PRAYER" in upper:
            accent = "PRAYER WARNING"
        if not accent and len(content) >= 2:
            accent = " ".join(content[-2:])
        num = big if big and big.isdigit() else ""
        noun = next((w for w in content if w in
                     ("MISTAKES", "THINGS", "SIGNS", "PEOPLE", "HABITS",
                      "GIFTS", "DREAMS", "WORDS")), "MISTAKES")
        danger = "DANGEROUS" if "DANGEROUS" in upper else "DEADLY"
        return [{"main": "NEVER DO THIS!", "accent": accent or "BE CAREFUL", "big": ""},
                {"main": f"{num} {danger} {noun}".strip(), "accent": accent, "big": ""},
                {"main": "NEVER IGNORE THIS!", "accent": accent or "GOD'S WARNING", "big": ""}]
    # bible / general
    if "EVERY DAY" in upper:
        base = [w for w in content if w not in ("EVERY", "DAY")]
        hook = " ".join(base[:3] + ["DAILY"])
    elif words and words[0] == "WHY":
        tail = [w for w in words[1:] if w not in ("FEEL", "DO", "DOES", "I", "ME", "SO", "VERY")]
        hook = "WHY " + " ".join(tail[:4]) + "?"
    elif "NEVER" in upper:
        i = words.index("NEVER")
        tail = words[i:i + 4]
        while tail and tail[-1] in _THUMB_STOP:
            tail.pop()
        hook = " ".join(tail)
        if len(hook.split()) < 3:
            hook = "NEVER DO THIS!"
    elif big and big.isdigit():
        hook = " ".join([big] + [w for w in content if w != big][:3])
    else:
        hook = " ".join(_top_content(words, 4))
    hook = hook.strip(" .") or "WATCH THIS!"
    short = " ".join(_top_content(words, 3)) or hook
    punct = "?" if hook.endswith("?") else "!"
    return [{"main": hook, "accent": "", "big": ""},
            {"main": short + punct, "accent": "", "big": ""},
            {"main": hook if hook.endswith(("!", "?")) else hook + "!",
             "accent": "", "big": ""}]

# ---------------------------------------------------------- characters (vector)
_SKIN = (238, 183, 140)
_SKIN_D = (198, 138, 96)
_HAIR = (62, 42, 30)
_OUT = (74, 52, 36)  # cartoon outline

def _face(draw, cx, cy, r, mood="calm", beard=True, hair=_HAIR, skin=_SKIN, long_hair=True):
    """Bara expressive cartoon chehra. r = head radius (720-space)."""
    if beard:
        # beard pehle (chehray ke peechay, neeche nokdaar)
        _poly(draw, [(cx - r * .92, cy - r * .1), (cx - r * .78, cy + r * .95),
                     (cx, cy + r * 1.55), (cx + r * .78, cy + r * .95),
                     (cx + r * .92, cy - r * .1)], fill=hair, outline=_OUT, width=4)
    _ell(draw, [cx - r, cy - r * 1.12, cx + r, cy + r * .92],
         fill=skin, outline=_OUT, width=4)
    # baal: curved hairline (helmet jaisa flat nahi)
    draw.pieslice(_bx([cx - r * 1.06, cy - r * 1.42, cx + r * 1.06, cy + r * .34]),
                  start=180, end=360, fill=hair)
    for fx in (-.62, -.3, 0, .3, .62):  # fringe scallops
        _ell(draw, [cx + fx * r - r * .24, cy - r * .92,
                    cx + fx * r + r * .24, cy - r * .52], fill=hair)
    if long_hair:
        _poly(draw, [(cx - r * 1.02, cy - r * .55), (cx - r * .72, cy - r * .62),
                     (cx - r * .8, cy + r * .75), (cx - r * 1.05, cy + r * .6)], fill=hair)
        _poly(draw, [(cx + r * 1.02, cy - r * .55), (cx + r * .72, cy - r * .62),
                     (cx + r * .8, cy + r * .75), (cx + r * 1.05, cy + r * .6)], fill=hair)
    else:  # kaan + chhota haircut (modern aadmi)
        for sgn in (-1, 1):
            _ell(draw, [cx + sgn * r - r * .16, cy - r * .12,
                        cx + sgn * r + r * .16, cy + r * .34], fill=skin, outline=_OUT, width=3)
    # aankhein
    for sgn in (-1, 1):
        ex = cx + sgn * r * .38
        _ell(draw, [ex - r * .18, cy - r * .14, ex + r * .18, cy + r * .1],
             fill=(255, 255, 255), outline=_OUT, width=3)
        _ell(draw, [ex - r * .07, cy - r * .08, ex + r * .07, cy + r * .07],
             fill=(38, 28, 22))
        _ell(draw, [ex - r * .03, cy - r * .07, ex + r * .035, cy - r * .005],
             fill=(255, 255, 255))
    # bhavein mood ke hisaab se
    if mood == "worried":
        _line(draw, [(cx - r * .58, cy - r * .34), (cx - r * .16, cy - r * .5)],
              fill=hair, width=max(4, int(r * .11)))
        _line(draw, [(cx + r * .58, cy - r * .34), (cx + r * .16, cy - r * .5)],
              fill=hair, width=max(4, int(r * .11)))
    elif mood == "stern":
        _line(draw, [(cx - r * .58, cy - r * .52), (cx - r * .16, cy - r * .32)],
              fill=hair, width=max(4, int(r * .12)))
        _line(draw, [(cx + r * .58, cy - r * .52), (cx + r * .16, cy - r * .32)],
              fill=hair, width=max(4, int(r * .12)))
    else:
        for sgn in (-1, 1):
            draw.arc(_bx([cx + sgn * r * .38 - r * .24, cy - r * .52,
                          cx + sgn * r * .38 + r * .24, cy - r * .18]),
                     start=200, end=340, fill=hair, width=int(max(4, r * .1) * _TS))
    # naak
    _line(draw, [(cx + r * .04, cy + r * .08), (cx - r * .07, cy + r * .34),
                 (cx + r * .1, cy + r * .38)], fill=_SKIN_D, width=max(3, int(r * .07)))
    # munh / moonchh
    if beard:
        _ell(draw, [cx - r * .3, cy + r * .44, cx + r * .3, cy + r * .86],
             fill=skin)  # munh ki jagah beard se saaf
        _ell(draw, [cx - r * .36, cy + r * .44, cx - r * .02, cy + r * .58], fill=hair)
        _ell(draw, [cx + r * .02, cy + r * .44, cx + r * .36, cy + r * .58], fill=hair)
    if mood == "worried":
        draw.arc(_bx([cx - r * .26, cy + r * .52, cx + r * .26, cy + r * .98]),
                 start=205, end=335, fill=(120, 62, 48), width=int(max(4, r * .09) * _TS))
    elif mood == "stern":
        _line(draw, [(cx - r * .22, cy + r * .66), (cx + r * .22, cy + r * .66)],
              fill=(120, 62, 48), width=max(4, int(r * .09)))
    elif mood == "shout":
        _ell(draw, [cx - r * .2, cy + r * .48, cx + r * .2, cy + r * .92],
             fill=(110, 44, 40), outline=_OUT, width=3)
        _rect(draw, [cx - r * .2, cy + r * .48, cx + r * .2, cy + r * .62],
              fill=(255, 255, 255))
    else:
        draw.arc(_bx([cx - r * .26, cy + r * .42, cx + r * .26, cy + r * .86]),
                 start=25, end=155, fill=(140, 72, 54), width=int(max(4, r * .09) * _TS))

def _hand(draw, x, y, r=22, skin=_SKIN):
    _ell(draw, [x - r, y - r * 1.15, x + r, y + r * 1.15],
         fill=skin, outline=_OUT, width=3)

def _robed_figure(draw, cx, base, h=560, robe=(250, 246, 236),
                  sash=(168, 44, 52), pose="open", mood="calm", halo=True):
    """Bara robed biblical figure — thumbnail ka hero character."""
    u = h / 560.0
    head_cy = base - h + 112 * u
    head_r = 76 * u
    if halo:
        for rr, a in [(150, 40), (122, 62), (98, 90)]:
            _ell(draw, [cx - rr * u, head_cy - rr * u, cx + rr * u, head_cy + rr * u],
                 fill=(255, 205, 92, a))
        _ell(draw, [cx - 92 * u, head_cy - 92 * u, cx + 92 * u, head_cy + 92 * u],
             outline=(232, 176, 64, 220), width=max(3, int(7 * u)))
    neck = head_cy + 92 * u
    # baazu pehle (robe ke peechay se nikaltay hue)
    sleeve = robe
    if pose == "point_up":
        _poly(draw, [(cx + 58 * u, neck + 26 * u), (cx + 196 * u, neck - 168 * u),
                     (cx + 238 * u, neck - 128 * u), (cx + 96 * u, neck + 92 * u)],
              fill=sleeve, outline=_OUT, width=4)
        hx, hy = cx + 222 * u, neck - 158 * u
        _line(draw, [(hx, hy), (hx + 8 * u, hy - 62 * u)], fill=_SKIN,
              width=max(6, int(17 * u)))  # ungli upar
        _hand(draw, hx, hy, r=24 * u)
        _poly(draw, [(cx - 62 * u, neck + 30 * u), (cx - 178 * u, neck + 196 * u),
                     (cx - 128 * u, neck + 238 * u), (cx - 40 * u, neck + 110 * u)],
              fill=sleeve, outline=_OUT, width=4)
        _hand(draw, cx - 158 * u, neck + 222 * u, r=23 * u)
    elif pose == "pray":
        _poly(draw, [(cx - 70 * u, neck + 30 * u), (cx - 30 * u, neck + 168 * u),
                     (cx + 16 * u, neck + 150 * u), (cx - 18 * u, neck + 60 * u)],
              fill=sleeve, outline=_OUT, width=4)
        _poly(draw, [(cx + 70 * u, neck + 30 * u), (cx + 30 * u, neck + 168 * u),
                     (cx - 16 * u, neck + 150 * u), (cx + 18 * u, neck + 60 * u)],
              fill=sleeve, outline=_OUT, width=4)
    else:  # open arms
        for sgn in (-1, 1):
            _poly(draw, [(cx + sgn * 56 * u, neck + 6 * u),
                         (cx + sgn * 228 * u, neck + 74 * u),
                         (cx + sgn * 248 * u, neck + 156 * u),
                         (cx + sgn * 72 * u, neck + 124 * u)],
                  fill=sleeve, outline=_OUT, width=4)
            _hand(draw, cx + sgn * 246 * u, neck + 118 * u, r=24 * u)
    # robe body (gol kandhay, kamar se phailta hua)
    _ell(draw, [cx - 112 * u, neck - 34 * u, cx + 112 * u, neck + 76 * u],
         fill=robe, outline=_OUT, width=5)
    _poly(draw, [(cx - 108 * u, neck + 20 * u), (cx + 108 * u, neck + 20 * u),
                 (cx + 140 * u, base - 190 * u), (cx + 178 * u, base),
                 (cx - 178 * u, base), (cx - 140 * u, base - 190 * u)],
          fill=robe, outline=_OUT, width=5)
    # sash diagonal + folds
    _poly(draw, [(cx - 88 * u, neck + 66 * u), (cx - 58 * u, neck + 30 * u),
                 (cx + 92 * u, base - 196 * u), (cx + 62 * u, base - 160 * u)],
          fill=sash, outline=_OUT, width=3)
    for fx in (-120, -64, 84, 132):
        _line(draw, [(cx + fx * u * .62, neck + 150 * u), (cx + fx * u, base - 14 * u)],
              fill=(196, 178, 150, 170), width=max(3, int(6 * u)))
    _line(draw, [(cx - 168 * u, base - 26 * u), (cx + 168 * u, base - 26 * u)],
          fill=sash, width=max(4, int(10 * u)))
    if pose == "pray":
        # jurray hue haath seenay par
        _poly(draw, [(cx - 20 * u, neck + 196 * u), (cx, neck + 92 * u),
                     (cx + 20 * u, neck + 196 * u), (cx, neck + 222 * u)],
              fill=_SKIN, outline=_OUT, width=3)
        _line(draw, [(cx, neck + 96 * u), (cx, neck + 214 * u)], fill=_SKIN_D, width=3)
    _face(draw, cx, head_cy, head_r, mood=mood, beard=True)

def _worried_man(draw, cx, base, h=430, shirt=(84, 110, 160), pose="shrug"):
    u = h / 430.0
    head_cy = base - h + 92 * u
    head_r = 70 * u
    neck = head_cy + 78 * u
    # baazu
    if pose == "hands_head":
        for sgn in (-1, 1):
            _line(draw, [(cx + sgn * 66 * u, neck + 40 * u),
                         (cx + sgn * 138 * u, neck - 40 * u),
                         (cx + sgn * 66 * u, head_cy - 52 * u)],
                  fill=shirt, width=max(10, int(40 * u)))
            _hand(draw, cx + sgn * 62 * u, head_cy - 56 * u, r=21 * u)
    elif pose == "shrug":
        for sgn in (-1, 1):
            _line(draw, [(cx + sgn * 70 * u, neck + 44 * u),
                         (cx + sgn * 168 * u, neck + 116 * u)],
                  fill=shirt, width=max(10, int(42 * u)))
            _hand(draw, cx + sgn * 178 * u, neck + 108 * u, r=22 * u)
    else:
        for sgn in (-1, 1):
            _line(draw, [(cx + sgn * 70 * u, neck + 44 * u),
                         (cx + sgn * 126 * u, neck + 210 * u)],
                  fill=shirt, width=max(10, int(42 * u)))
            _hand(draw, cx + sgn * 130 * u, neck + 222 * u, r=22 * u)
    # shirt body
    _poly(draw, [(cx - 92 * u, neck), (cx + 92 * u, neck),
                 (cx + 118 * u, base), (cx - 118 * u, base)],
          fill=shirt, outline=_OUT, width=5)
    _poly(draw, [(cx - 34 * u, neck), (cx + 34 * u, neck), (cx, neck + 58 * u)],
          fill=_SKIN, outline=_OUT, width=3)
    for by in (96, 150, 204):
        _ell(draw, [cx - 7 * u, neck + by * u, cx + 7 * u, neck + (by + 14) * u],
             fill=(240, 240, 244))
    _face(draw, cx, head_cy, head_r, mood="worried", beard=False,
          hair=(40, 34, 30), long_hair=False)
    # paseena
    for dx, dy in [(-92, -30), (96, -52), (84, 6)]:
        x, y = cx + dx * u, head_cy + dy * u
        _poly(draw, [(x, y - 20 * u), (x - 13 * u, y + 12 * u), (x + 13 * u, y + 12 * u)],
              fill=(96, 178, 232), outline=(52, 120, 180), width=3)

def _stick_mascot(draw, cx, base, h=210):
    u = h / 210.0
    ink = (52, 44, 38)
    head_cy = base - h + 40 * u
    _ell(draw, [cx - 38 * u, head_cy - 38 * u, cx + 38 * u, head_cy + 38 * u],
         fill=(255, 252, 244), outline=ink, width=max(3, int(6 * u)))
    for sgn in (-1, 1):
        _ell(draw, [cx + sgn * 15 * u - 5 * u, head_cy - 12 * u,
                    cx + sgn * 15 * u + 5 * u, head_cy - 2 * u], fill=ink)
    draw.arc(_bx([cx - 16 * u, head_cy + 2 * u, cx + 16 * u, head_cy + 30 * u]),
             start=20, end=160, fill=ink, width=int(max(3, 5 * u) * _TS))
    neck, hip = head_cy + 42 * u, base - 74 * u
    _line(draw, [(cx, neck), (cx, hip)], fill=ink, width=max(4, int(8 * u)))
    _line(draw, [(cx, hip), (cx - 44 * u, base)], fill=ink, width=max(4, int(8 * u)))
    _line(draw, [(cx, hip), (cx + 44 * u, base)], fill=ink, width=max(4, int(8 * u)))
    # haathon mein kitaab
    _line(draw, [(cx, neck + 16 * u), (cx - 52 * u, neck + 58 * u)],
          fill=ink, width=max(4, int(8 * u)))
    _line(draw, [(cx, neck + 16 * u), (cx + 52 * u, neck + 58 * u)],
          fill=ink, width=max(4, int(8 * u)))
    bx, by = cx, neck + 66 * u
    _poly(draw, [(bx - 56 * u, by - 8 * u), (bx, by - 22 * u), (bx, by + 34 * u),
                 (bx - 56 * u, by + 20 * u)], fill=(255, 250, 235),
          outline=(146, 64, 44), width=3)
    _poly(draw, [(bx + 56 * u, by - 8 * u), (bx, by - 22 * u), (bx, by + 34 * u),
                 (bx + 56 * u, by + 20 * u)], fill=(255, 244, 214),
          outline=(146, 64, 44), width=3)

def _suited_figure(draw, cx, base, h=520, facing=1, suit=(30, 42, 84),
                   tie=(196, 30, 42), hair=(226, 196, 120), skin=_SKIN,
                   prop="point", mood="stern"):
    """Generic suited politician (koi asal shakhs nahi), opponent ki taraf."""
    u = h / 520.0
    head_cy = base - h + 100 * u
    head_r = 74 * u
    neck = head_cy + 84 * u
    # peechay wala baazu + prop
    back_x = cx - facing * 150 * u
    _line(draw, [(cx - facing * 78 * u, neck + 46 * u), (back_x, neck + 210 * u)],
          fill=suit, width=max(12, int(52 * u)))
    _hand(draw, back_x, neck + 222 * u, r=23 * u, skin=skin)
    if prop == "folder":
        fx, fy = back_x - facing * 10 * u, neck + 268 * u
        _poly(draw, [(fx - 84 * u, fy - 58 * u), (fx - 30 * u, fy - 74 * u),
                     (fx + 84 * u, fy - 58 * u), (fx + 84 * u, fy + 66 * u),
                     (fx - 84 * u, fy + 66 * u)],
              fill=(222, 188, 128), outline=_OUT, width=4)
        fnt = _tfont(max(20, int(34 * u)))
        tw = draw.textlength("FILES", font=fnt) / _TS
        draw.text(((fx - tw / 2) * _TS, (fy - 20 * u) * _TS), "FILES",
                  font=fnt, fill=(120, 84, 40))
    elif prop == "gavel":
        gx, gy = back_x, neck + 226 * u
        _line(draw, [(gx, gy), (gx - facing * 96 * u, gy + 92 * u)],
              fill=(122, 78, 44), width=max(7, int(20 * u)))
        _rrect(draw, [gx - 62 * u, gy - 34 * u, gx + 62 * u, gy + 30 * u],
               radius=16, fill=(150, 98, 56), outline=_OUT, width=4)
        _rect(draw, [gx - 16 * u, gy - 34 * u, gx + 16 * u, gy + 30 * u],
              fill=(196, 150, 92))
    # suit body
    _poly(draw, [(cx - 118 * u, neck), (cx + 118 * u, neck),
                 (cx + 148 * u, base), (cx - 148 * u, base)],
          fill=suit, outline=(18, 20, 34), width=5)
    _poly(draw, [(cx - 52 * u, neck), (cx + 52 * u, neck), (cx, neck + 150 * u)],
          fill=(250, 250, 252), outline=(18, 20, 34), width=3)
    _poly(draw, [(cx - 118 * u, neck), (cx - 52 * u, neck), (cx - 6 * u, neck + 150 * u),
                 (cx - 66 * u, neck + 196 * u)], fill=tuple(max(0, c - 14) for c in suit))
    _poly(draw, [(cx + 118 * u, neck), (cx + 52 * u, neck), (cx + 6 * u, neck + 150 * u),
                 (cx + 66 * u, neck + 196 * u)], fill=tuple(max(0, c - 14) for c in suit))
    # tie
    _poly(draw, [(cx - 17 * u, neck + 6 * u), (cx + 17 * u, neck + 6 * u),
                 (cx + 11 * u, neck + 44 * u), (cx - 11 * u, neck + 44 * u)],
          fill=tie, outline=_OUT, width=3)
    _poly(draw, [(cx - 13 * u, neck + 44 * u), (cx + 13 * u, neck + 44 * u),
                 (cx + 20 * u, neck + 168 * u), (cx, neck + 204 * u),
                 (cx - 20 * u, neck + 168 * u)], fill=tie, outline=_OUT, width=3)
    _rect(draw, [cx + facing * 74 * u - 22 * u, neck + 118 * u,
                 cx + facing * 74 * u + 22 * u, neck + 136 * u],
          fill=(255, 255, 255))  # pocket square
    # aagay wala pointing baazu (opponent ki taraf)
    shx, shy = cx + facing * 96 * u, neck + 52 * u
    hx, hy = cx + facing * 226 * u, neck + 2 * u
    _line(draw, [(shx, shy), (hx, hy)], fill=suit, width=max(12, int(54 * u)))
    _ell(draw, [hx - 20 * u, hy - 20 * u, hx + 20 * u, hy + 20 * u],
         fill=(255, 255, 255))  # cuff
    _hand(draw, hx + facing * 26 * u, hy, r=24 * u, skin=skin)
    _poly(draw, [(hx + facing * 34 * u, hy - 13 * u),
                 (hx + facing * 92 * u, hy - 10 * u),
                 (hx + facing * 92 * u, hy + 4 * u),
                 (hx + facing * 34 * u, hy + 13 * u)],
          fill=skin, outline=_OUT, width=3)  # ungli opponent ki taraf
    if prop == "folder":
        fx, fy = back_x - facing * 6 * u, neck + 272 * u
        _poly(draw, [(fx - 80 * u, fy - 56 * u), (fx - 28 * u, fy - 72 * u),
                     (fx + 80 * u, fy - 56 * u), (fx + 80 * u, fy + 64 * u),
                     (fx - 80 * u, fy + 64 * u)],
              fill=(222, 188, 128), outline=_OUT, width=4)
        fnt = _tfont(max(20, int(34 * u)))
        tw = draw.textlength("FILES", font=fnt) / _TS
        draw.text(((fx - tw / 2) * _TS, (fy - 20 * u) * _TS), "FILES",
                  font=fnt, fill=(120, 84, 40))
    elif prop == "gavel":
        gx, gy = back_x, neck + 230 * u
        _line(draw, [(gx, gy), (gx - facing * 92 * u, gy + 88 * u)],
              fill=(122, 78, 44), width=max(7, int(20 * u)))
        _rrect(draw, [gx - 60 * u, gy - 34 * u, gx + 60 * u, gy + 30 * u],
               radius=16, fill=(150, 98, 56), outline=_OUT, width=4)
        _rect(draw, [gx - 15 * u, gy - 34 * u, gx + 15 * u, gy + 30 * u],
              fill=(196, 150, 92))
    # chehra (3/4, naak facing side par)
    _poly(draw, [(cx + facing * head_r * .82, head_cy - 6 * u),
                 (cx + facing * (head_r + 26 * u), head_cy + 16 * u),
                 (cx + facing * head_r * .8, head_cy + 30 * u)],
          fill=skin, outline=_OUT, width=3)
    _face(draw, cx, head_cy, head_r, mood=mood, beard=False, hair=hair, skin=skin, long_hair=False)
    # hair sweep facing side
    _poly(draw, [(cx - head_r, head_cy - head_r * .62),
                 (cx + facing * head_r * 1.06, head_cy - head_r * .86),
                 (cx + facing * head_r * .7, head_cy - head_r * 1.18),
                 (cx - head_r * .4, head_cy - head_r * 1.24)],
          fill=hair)

def _capitol(draw, cx, base, w=620, tone=(238, 240, 248), shade=(178, 188, 214)):
    u = w / 620.0
    # wings
    for sgn in (-1, 1):
        x0 = cx + sgn * 120 * u
        x1 = cx + sgn * 310 * u
        _rect(draw, [min(x0, x1), base - 150 * u, max(x0, x1), base], fill=tone)
        _rect(draw, [min(x0, x1), base - 168 * u, max(x0, x1), base - 148 * u],
              fill=shade)
        for i in range(4):
            wx = cx + sgn * (150 + i * 44) * u
            _rect(draw, [wx - 11 * u, base - 122 * u, wx + 11 * u, base - 52 * u],
                  fill=shade)
    # centre + columns
    _rect(draw, [cx - 150 * u, base - 210 * u, cx + 150 * u, base], fill=tone)
    for i in range(-3, 4):
        x = cx + i * 40 * u
        _rect(draw, [x - 12 * u, base - 196 * u, x + 12 * u, base - 26 * u],
              fill=(252, 252, 254), outline=shade, width=2)
    _poly(draw, [(cx - 176 * u, base - 210 * u), (cx, base - 272 * u),
                 (cx + 176 * u, base - 210 * u)], fill=tone, outline=shade, width=3)
    # dome
    draw.pieslice(_bx([cx - 104 * u, base - 392 * u, cx + 104 * u, base - 196 * u]),
                  start=180, end=360, fill=tone, outline=shade, width=int(3 * _TS))
    for i in range(-2, 3):
        _line(draw, [(cx + i * 38 * u, base - 252 * u),
                     (cx + i * 20 * u, base - 356 * u)], fill=shade, width=3)
    _rect(draw, [cx - 26 * u, base - 420 * u, cx + 26 * u, base - 382 * u], fill=tone)
    _line(draw, [(cx, base - 420 * u), (cx, base - 486 * u)], fill=shade, width=4)
    # flag
    fx = cx
    for i in range(5):
        _rect(draw, [fx, base - 486 * u + i * 9 * u, fx + 74 * u,
                     base - 477 * u + i * 9 * u],
              fill=(196, 30, 42) if i % 2 == 0 else (255, 255, 255))
    _rect(draw, [fx, base - 486 * u, fx + 32 * u, base - 462 * u], fill=(24, 42, 92))
    _rect(draw, [cx - 330 * u, base, cx + 330 * u, base + 22 * u], fill=shade)

def _big_arrow(draw, x0, y0, x1, y1, color=(196, 30, 42), width=34):
    ang = math.atan2(y1 - y0, x1 - x0)
    _line(draw, [(x0, y0), (x1, y1)], fill=color, width=width)
    for da in (2.65, -2.65):
        _poly(draw, [(x1 + 58 * math.cos(ang), y1 + 58 * math.sin(ang)),
                     (x1 + 74 * math.cos(ang + da), y1 + 74 * math.sin(ang + da)),
                     (x1 - 30 * math.cos(ang), y1 - 30 * math.sin(ang))], fill=color)

def _stamp(img, cx, cy, text, color=(196, 30, 42), angle=12, size=54):
    layer = Image.new("RGBA", (560 * _TS, 170 * _TS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    fnt = _tfont(size)
    tw = d.textlength(text, font=fnt)
    bw, bh = tw + 90 * _TS, 118 * _TS
    x0, y0 = (560 * _TS - bw) / 2, (170 * _TS - bh) / 2
    d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=18 * _TS,
                        outline=color + (235,), width=9 * _TS)
    d.text(((560 * _TS - tw) / 2, y0 + 20 * _TS), text, font=fnt,
           fill=color + (235,))
    layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(cx * _TS - layer.width / 2),
                      int(cy * _TS - layer.height / 2)), layer)

# ---------------------------------------------------------- backgrounds
def _thumb_bg_bible(variant=0):
    img = _parchment(1280 * _TS, 720 * _TS)
    draw = ImageDraw.Draw(img, "RGBA")
    # suraj ki roshni ek corner se + zameen ki pahariyan neechay
    sx = 1080 if variant != 1 else 200
    for rr, a in [(420, 34), (300, 48), (200, 66)]:
        _ell(draw, [sx - rr, 40 - rr, sx + rr, 40 + rr], fill=(255, 205, 100, a))
    _poly(draw, [(0, 720), (0, 636), (330, 566), (640, 648), (980, 580),
                 (1280, 640), (1280, 720)], fill=(150, 128, 84, 90))
    _poly(draw, [(0, 720), (0, 676), (420, 616), (860, 684), (1280, 632),
                 (1280, 720)], fill=(122, 102, 66, 110))
    rng = random.Random(42 + variant)
    for _ in range(900):  # parchment speckles
        x, y = rng.randrange(1280), rng.randrange(720)
        r = rng.choice([1, 2, 2, 3])
        _ell(draw, [x - r, y - r, x + r, y + r], fill=(150, 118, 70, 60))
    return img

def _thumb_bg_room(variant=0):
    img = Image.new("RGB", (1280 * _TS, 720 * _TS), (240, 230, 208))
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(720):
        f = y / 720
        c = (int(244 - 26 * f), int(234 - 30 * f), int(210 - 34 * f))
        draw.line([(0, y * _TS), (1280 * _TS, y * _TS)], fill=c, width=_TS)
    # farsh
    _poly(draw, [(0, 720), (0, 596), (1280, 596), (1280, 720)],
          fill=(206, 182, 140, 255))
    _line(draw, [(0, 596), (1280, 596)], fill=(170, 144, 104), width=6)
    for x in range(-200, 1500, 190):
        _line(draw, [(x, 720), (x + 130, 596)], fill=(188, 162, 120, 160), width=4)
    return img

def _thumb_bg_politics(variant=0):
    img = Image.new("RGB", (1280 * _TS, 720 * _TS), (18, 34, 88))
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(720):
        f = y / 720
        c = (int(24 + 30 * f), int(44 + 18 * f), int(108 - 34 * f))
        draw.line([(0, y * _TS), (1280 * _TS, y * _TS)], fill=c, width=_TS)
    # laal diagonal rays peechay
    for i in range(7):
        x = -160 + i * 230
        _poly(draw, [(x, 720), (x + 120, 720), (x + 460, 150), (x + 340, 150)],
              fill=(196, 30, 42, 52))
    rng = random.Random(7 + variant)
    for _ in range(130):  # sitaaray
        x, y = rng.randrange(1280), rng.randrange(430)
        r = rng.choice([2, 3, 3, 4])
        _ell(draw, [x - r, y - r, x + r, y + r], fill=(255, 255, 255, 150))
    _capitol(draw, 640, 688, w=600,
             tone=(226, 232, 246, 235), shade=(150, 164, 200, 235))
    _rect(draw, [0, 690, 1280, 720], fill=(10, 18, 52, 255))
    return img

def _ref_panel(img, ref_image, box, radius=28):
    """Reference image character/background panel ke tor par."""
    x0, y0, x1, y1 = box
    panel = cover_crop(Image.open(ref_image), (x1 - x0) * _TS, (y1 - y0) * _TS)
    mask = Image.new("L", panel.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, panel.width, panel.height], radius=radius * _TS, fill=255)
    img.paste(panel, (x0 * _TS, y0 * _TS), mask)
    ImageDraw.Draw(img, "RGBA").rounded_rectangle(
        _bx(box), radius=radius * _TS, outline=(255, 255, 255, 235),
        width=6 * _TS)

# ---------------------------------------------------------- text blocks
def _balance_lines(words, max_lines=3):
    if len(words) <= 2:
        return [" ".join(words)]
    n = min(max_lines, 2 if len(words) <= 4 else 3)
    per = math.ceil(len(words) / n)
    return [" ".join(words[i:i + per]) for i in range(0, len(words), per)]

def _thumb_text(draw, text, x, y, max_w, max_h, base=(26, 22, 18),
                keyword_color=(196, 30, 42), keyword=None, align="left",
                stroke=(255, 250, 236), start=168):
    """HUGE condensed caps, 3-5 alfaaz, ek keyword accent rang mein."""
    words = text.upper().split()
    if not words:
        return y
    if keyword is None:
        cands = [w for w in words if w.strip("!?") in _THUMB_POWER] or words
        keyword = max(cands, key=lambda w: _THUMB_POWER.get(w.strip("!?"), 0)
                      + len(w) / 4)
    size = start
    while size > 56:
        fnt = _tfont(size)
        lines = _balance_lines(words)
        widths = [draw.textlength(l, font=fnt) / _TS for l in lines]
        if max(widths) <= max_w and len(lines) * size * 1.04 <= max_h:
            break
        size -= 8
    fnt = _tfont(size)
    lines = _balance_lines(words)
    used_keyword = False
    cy = y
    for line in lines:
        lw = draw.textlength(line, font=fnt) / _TS
        cx = x if align == "left" else x + (max_w - lw) / 2
        for w in line.split():
            is_kw = (w == keyword and not used_keyword)
            used_keyword = used_keyword or is_kw
            col = keyword_color if is_kw else base
            kw = {"stroke_width": 7 * _TS, "stroke_fill": stroke} if stroke else {}
            draw.text((cx * _TS, cy * _TS), w, font=fnt, fill=col, **kw)
            cx += draw.textlength(w + " ", font=fnt) / _TS
        cy += size * 1.04
    return cy

def _red_box(draw, phrase, x, y, max_w=760):
    if not phrase:
        return y
    size = 84
    while size > 44:
        fnt = _tfont(size)
        if draw.textlength(phrase, font=fnt) / _TS + 64 <= max_w:
            break
        size -= 6
    fnt = _tfont(size)
    tw = draw.textlength(phrase, font=fnt) / _TS
    _rect(draw, [x, y, x + tw + 64, y + size * 1.28], fill=(196, 30, 42, 255))
    draw.text(((x + 32) * _TS, (y + size * .1) * _TS), phrase, font=fnt,
              fill=(255, 255, 255))
    return y + size * 1.28

# ---------------------------------------------------------- preset thumbnails
def _preset_thumbnails(topic, channel, ref_image, out_dir, preset,
                       watermark=None, thumb_text=""):
    """Har preset ke 3 thumbnail variants (1280x720) — reference formula:
    3-5 alfaaz HUGE text, bare characters, ek accent. Style recreate hai,
    kisi channel ki artwork/text copy nahi."""
    hooks = _thumb_hooks(topic, preset, thumb_text)
    paths = []
    for i in range(3):
        hook = hooks[i]
        if preset == "bible":
            img = _thumb_bg_bible(i)
            draw = ImageDraw.Draw(img, "RGBA")
            if i == 0:
                if ref_image:
                    _ref_panel(img, ref_image, (756, 150, 1244, 700))
                    draw = ImageDraw.Draw(img, "RGBA")
                    if not _paste_sprite(img, "robed", 920, 720, 540, _TS): _robed_figure(draw, 880, 720, h=470, pose="open")
                else:
                    if not _paste_sprite(img, "robed", 1004, 720, 640, _TS): _robed_figure(draw, 1004, 720, h=592, pose="open")
                    if not _paste_sprite(img, "worried", 225, 720, 360, _TS): _worried_man(draw, 226, 720, h=368, pose="shrug")
                _thumb_text(draw, hook["main"], 44, 26, 790, 350, start=186)
            elif i == 1:
                if ref_image:
                    _ref_panel(img, ref_image, (36, 150, 524, 700))
                    draw = ImageDraw.Draw(img, "RGBA")
                    if not _paste_sprite(img, "robed", 380, 720, 540, _TS): _robed_figure(draw, 400, 720, h=470, pose="pray")
                else:
                    if not _paste_sprite(img, "robed", 300, 720, 640, _TS): _robed_figure(draw, 282, 720, h=592, pose="pray")
                _thumb_text(draw, hook["main"], 520, 26, 720, 350, start=186)
                _big_arrow(draw, 560, 470, 430, 400)
            else:
                # split before/after: pareshan aadmi | roshni wala robed figure
                _rect(draw, [0, 0, 640, 720], fill=(70, 62, 84, 120))
                if not _paste_sprite(img, "worried", 310, 720, 500, _TS): _worried_man(draw, 300, 720, h=440, pose="hands_head")
                if ref_image:
                    _ref_panel(img, ref_image, (820, 210, 1244, 700))
                    draw = ImageDraw.Draw(img, "RGBA")
                if not _paste_sprite(img, "robed", 1004, 720, 600, _TS): _robed_figure(draw, 1004, 720, h=530, pose="point_up")
                _thumb_text(draw, hook["main"], 40, 24, 1200, 250, align="center")
        elif preset == "warning":
            img = _thumb_bg_room(i)
            draw = ImageDraw.Draw(img, "RGBA")
            if i == 0:
                if ref_image:
                    _ref_panel(img, ref_image, (852, 120, 1244, 560))
                    draw = ImageDraw.Draw(img, "RGBA")
                if not _paste_sprite(img, "red_robed", 1052, 720, 640, _TS): _robed_figure(draw, 1052, 720, h=600, robe=(178, 34, 44),
                              sash=(250, 244, 230), pose="point_up", mood="stern")
                if not _paste_sprite(img, "worried", 660, 720, 440, _TS): _worried_man(draw, 668, 720, h=384, pose="shrug")
                _stick_mascot(draw, 150, 712, h=200)
                y = _thumb_text(draw, hook["main"], 44, 30, 800, 300)
                _red_box(draw, hook["accent"], 44, y + 18, max_w=700)
                _big_arrow(draw, 430, 520, 560, 470)
            elif i == 1:
                if not _paste_sprite(img, "red_robed", 1086, 720, 660, _TS): _robed_figure(draw, 1086, 720, h=640, robe=(178, 34, 44),
                              sash=(250, 244, 230), pose="point_up", mood="stern")
                if not _paste_sprite(img, "worried", 720, 720, 470, _TS): _worried_man(draw, 728, 720, h=420, pose="hands_head")
                _stick_mascot(draw, 130, 712, h=190)
                y = _thumb_text(draw, hook["main"], 44, 30, 820, 300,
                                keyword="NEVER")
                _red_box(draw, hook["accent"], 44, y + 18, max_w=800)
                _big_arrow(draw, 430, 560, 590, 500)
            else:
                if ref_image:
                    _ref_panel(img, ref_image, (36, 250, 428, 700))
                    draw = ImageDraw.Draw(img, "RGBA")
                if not _paste_sprite(img, "worried", 265, 720, 460, _TS): _worried_man(draw, 330, 720, h=460, pose="shrug")
                if not _paste_sprite(img, "red_robed", 1020, 720, 640, _TS): _robed_figure(draw, 1020, 720, h=600, robe=(178, 34, 44),
                              sash=(250, 244, 230), pose="open", mood="stern")
                _stick_mascot(draw, 640, 712, h=210)
                y = _thumb_text(draw, hook["main"], 44, 24, 1192, 250,
                                align="center")
                # red box centre mein
                phrase = hook["accent"]
                if phrase:
                    fnt = _tfont(72)
                    tw = draw.textlength(phrase, font=fnt) / _TS
                    _red_box(draw, phrase, (1280 - tw - 64) / 2, y + 14,
                             max_w=900)
                _big_arrow(draw, 520, 470, 420, 430)
        else:  # politics
            img = _thumb_bg_politics(i)
            draw = ImageDraw.Draw(img, "RGBA")
            # upar cream banner: kaala + laal HUGE text (tabloid style)
            _rect(draw, [0, 0, 1280, 208], fill=(250, 246, 236, 255))
            _rect(draw, [0, 208, 1280, 224], fill=(196, 30, 42, 255))
            big = hook["big"] or "VOTE?!"
            if i == 1:
                # number banner mein sab se bara, alfaaz neechay stamp style
                _thumb_text(draw, big, 40, 8, 760, 196, base=(196, 30, 42),
                            keyword_color=(20, 20, 24), stroke=None, start=190)
                _thumb_text(draw, hook["main"], 800, 22, 440, 180,
                            base=(20, 20, 24), keyword_color=(196, 30, 42),
                            stroke=None, start=104)
            else:
                _thumb_text(draw, hook["main"], 40, 10, 820, 196,
                            base=(20, 20, 24), keyword_color=(196, 30, 42),
                            stroke=None, start=150)
                # number laal badge mein right par
                nf = _tfont(128)
                while draw.textlength(big, font=nf) / _TS > 330 and nf.size > 60 * _TS:
                    nf = _tfont(int(nf.size / _TS) - 10)
                tw = draw.textlength(big, font=nf) / _TS
                _rrect(draw, [1280 - tw - 110, 26, 1244, 182], radius=22,
                       fill=(196, 30, 42, 255))
                draw.text(((1280 - tw - 76) * _TS, 34 * _TS), big, font=nf,
                          fill=(255, 255, 255))
            if ref_image:
                _ref_panel(img, ref_image, (486, 300, 794, 640))
                draw = ImageDraw.Draw(img, "RGBA")
            # do suited figures aamne saamne
            if not _paste_sprite(img, "politician_left", 240, 720, 500, _TS):
                _suited_figure(draw, 252, 720, h=478, facing=1,
                               suit=(30, 42, 84), tie=(196, 30, 42),
                               hair=(226, 196, 120), prop="point", mood="stern")
            if not _paste_sprite(img, "politician_right", 1040, 720, 500, _TS):
                _suited_figure(draw, 1028, 720, h=478, facing=-1,
                               suit=(52, 54, 64), tie=(36, 84, 180),
                               hair=(150, 150, 156), skin=_SKIN_D,
                               prop=["folder", "gavel", "folder"][i], mood="shout")
            draw = ImageDraw.Draw(img, "RGBA")
            # props: FILES folder (right) + gavel (left)
            _poly(draw, [(1010, 612), (1062, 592), (1186, 612), (1186, 706),
                         (1010, 706)], fill=(222, 188, 128), outline=_OUT, width=4)
            _ff = _tfont(34)
            draw.text(((1098 - draw.textlength("FILES", font=_ff) / _TS / 2) * _TS,
                       640 * _TS), "FILES", font=_ff, fill=(120, 84, 40))
            _line(draw, [(300, 640), (392, 712)], fill=(122, 78, 44), width=20)
            _rrect(draw, [232, 596, 356, 652], radius=14,
                   fill=(150, 98, 56), outline=_OUT, width=4)
            _rect(draw, [282, 596, 308, 652], fill=(196, 150, 92))
            if i == 0:
                # torn document beech mein + laal X
                _poly(draw, [(560, 470), (720, 446), (736, 560), (700, 636),
                             (640, 592), (576, 640), (548, 548)],
                      fill=(252, 250, 242), outline=_OUT, width=4)
                for ly in (496, 528, 560):
                    _line(draw, [(584, ly), (700, ly - 12)], fill=(150, 150, 160),
                          width=6)
                _line(draw, [(596, 478), (692, 596)], fill=(196, 30, 42), width=22)
                _line(draw, [(692, 478), (596, 596)], fill=(196, 30, 42), width=22)
            elif i == 2:
                _stamp(img, 640, 560, hook["accent"] or "JUST IN", angle=10)
                draw = ImageDraw.Draw(img, "RGBA")
        if watermark and Path(watermark).exists():
            try:
                av = Image.open(watermark).convert("RGBA").resize(
                    (132 * _TS, 132 * _TS), Image.LANCZOS)
                mask = Image.new("L", av.size, 0)
                ImageDraw.Draw(mask).ellipse([0, 0, av.width, av.height], fill=255)
                img.paste(av, ((1280 - 162) * _TS, (720 - 162) * _TS), mask)
                ImageDraw.Draw(img, "RGBA").ellipse(
                    _bx([1280 - 162, 720 - 162, 1280 - 30, 720 - 30]),
                    outline=(255, 255, 255, 230), width=5 * _TS)
            except Exception:
                pass
        img = img.resize((1280, 720), Image.LANCZOS)
        path = out_dir / f"thumbnail-{i + 1}.jpg"
        img.save(path, quality=92)
        paths.append(path)
    return paths

def make_thumbnails(topic, channel, color, ref_image, out_dir, watermark=None, preset="general", thumb_text=""):
    """Three 1280x720 thumbnail variants (preset style ke hisaab se)."""
    if preset != "general":
        return _preset_thumbnails(topic, channel, ref_image, out_dir, preset, watermark, thumb_text)
    W, H = 1280, 720
    variants = [
        (color, "left"),
        (tuple(reversed(color)), "center"),
        ((245, 158, 11), "bottom"),
    ]
    paths = []
    big_text = _thumb_hooks(topic, "general", thumb_text)[0]["main"]
    for i, (col, layout) in enumerate(variants):
        if ref_image:
            img = darken(cover_crop(Image.open(ref_image), W, H), 70 + i * 25)
        else:
            img = gradient_image(W, H, col, variant=i)
        draw = ImageDraw.Draw(img, "RGBA")
        draw.rectangle([0, 0, W, 18], fill=col + (255,))
        fnt = font_style(118 if len(big_text) <= 30 else 96, "condensed")
        lines = wrap(draw, big_text, fnt, W - 140)[:4]
        line_h = int(fnt.size * 1.12)
        if layout == "center":
            y = (H - line_h * len(lines)) // 2
            for line in lines:
                tw = draw.textlength(line, font=fnt)
                draw.text(((W - tw) / 2, y), line, font=fnt, fill=(255, 255, 255),
                          stroke_width=5, stroke_fill=(0, 0, 0))
                y += line_h
        elif layout == "bottom":
            draw.rectangle([0, H - 300, W, H], fill=(0, 0, 0, 175))
            y = H - 270
            for line in lines[:2]:
                draw.text((60, y), line, font=font(72), fill=(255, 255, 255),
                          stroke_width=4, stroke_fill=(0, 0, 0))
                y += 84
        else:
            y = 90
            for line in lines:
                draw.text((60, y), line, font=fnt, fill=(255, 255, 0),
                          stroke_width=5, stroke_fill=(0, 0, 0))
                y += line_h
        # Channel badge
        badge = (channel or BRAND)[:34]
        bw = draw.textlength(badge, font=font(36)) + 44
        draw.rounded_rectangle([44, H - 86, 44 + bw, H - 30], radius=14, fill=col + (255,))
        draw.text((66, H - 76), badge, font=font(36), fill=(255, 255, 255))
        if watermark and Path(watermark).exists():
            try:
                av = Image.open(watermark).convert("RGBA").resize((150, 150), Image.LANCZOS)
                mask = Image.new("L", (150, 150), 0)
                ImageDraw.Draw(mask).ellipse([0, 0, 150, 150], fill=255)
                img.paste(av, (W - 180, H - 180), mask)
                ring = ImageDraw.Draw(img, "RGBA")
                ring.ellipse([W - 180, H - 180, W - 30, H - 30],
                             outline=(255, 255, 255, 230), width=5)
            except Exception:
                pass  # watermark fail ho to thumbnail phir bhi bane
        path = out_dir / f"thumbnail-{i + 1}.jpg"
        img.save(path, quality=90)
        paths.append(path)
    return paths


def fetch_pexels_images(query, count, out_dir, log):
    """Optional: free Pexels stock photos with the user's own free key."""
    load_env()
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    try:
        req = urllib.request.Request(
            "https://api.pexels.com/v1/search?per_page=%d&orientation=landscape&query=%s"
            % (count, urllib.parse.quote(query)),
            headers={"Authorization": key})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        paths = []
        for i, photo in enumerate(data.get("photos", [])[:count]):
            url = photo["src"].get("large2x") or photo["src"].get("large")
            dest = out_dir / f"pexels-{i}.jpg"
            urllib.request.urlretrieve(url, dest)
            paths.append(dest)
        if paths:
            log(f"Pexels se {len(paths)} stock photos mil gayin.")
        return paths
    except Exception as exc:
        log(f"Pexels stock nahi mila ({exc}); graphic cards use honge.")
        return []



# ------------------------------------------------- scene pictures (v3)
# Har scene ki asal picture: Pexels (free key) -> Pollinations AI image
# (free, no key) -> bundled illustrated panel. Cache job folder + global
# cache mein, taake dobara download/generate na ho. Fail kabhi render
# crash nahi karta.
def _picture_cache_path(kind, key_text):
    digest = hashlib.sha256((kind + "|" + key_text).encode()).hexdigest()[:24]
    folder = BASE_DIR / "cache" / "pictures"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{kind}-{digest}.jpg"

def _valid_picture(path):
    try:
        if not path.is_file() or path.stat().st_size < 8000:
            return False
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            return im.width >= 640 and im.height >= 360
    except Exception:
        return False

def _download_picture(url, dest, headers=None, timeout=60):
    req = urllib.request.Request(
        url, headers={"User-Agent": "AbidGrowMoreCineForge/3.0",
                      **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if len(data) < 8000:
        raise ValueError("picture bohat chhoti hai")
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(data)
    # JPG mein normalize karo (webp/png jo bhi aaye)
    with Image.open(tmp) as im:
        im = im.convert("RGB")
        im = im.crop((0, 0, im.width, int(im.height * 0.94)))
        im.save(dest, quality=88)
    tmp.unlink(missing_ok=True)
    if not _valid_picture(dest):
        raise ValueError("picture valid nahi hai")
    return dest

def fetch_pexels_scene(query, log):
    load_env()
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key or not query:
        return None
    dest = _picture_cache_path("pexels", query.lower())
    if _valid_picture(dest):
        return dest
    try:
        req = urllib.request.Request(
            "https://api.pexels.com/v1/search?per_page=5&orientation=landscape&query="
            + urllib.parse.quote(query),
            headers={"Authorization": key})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        photos = data.get("photos", [])
        if not photos:
            return None
        # sab se bari landscape photo choose karo
        photo = max(photos, key=lambda x: x.get("width", 0))
        url = photo["src"].get("large2x") or photo["src"].get("large")
        return _download_picture(url, dest, timeout=45)
    except Exception as exc:
        log(f"Pexels picture nahi mili ({exc}); AI picture try ho rahi hai.")
        return None

def fetch_pixabay_scene(query, log):
    """Pixabay stock photo (free key, pixabay.com/api/docs).
    Pexels ne nayi keys rok di hain, is liye ye doosra stock source hai."""
    load_env()
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key or not query or "pixabay" in _PICTURE_SOURCE_DOWN:
        return None
    dest = _picture_cache_path("pixabay", query.lower())
    if _valid_picture(dest):
        return dest
    try:
        url = ("https://pixabay.com/api/?key=" + urllib.parse.quote(key) +
               "&q=" + urllib.parse.quote(_clean_photo_query(query)) +
               "&image_type=photo&orientation=horizontal&per_page=8"
               "&safesearch=true&order=popular")
        req = urllib.request.Request(
            url, headers={"User-Agent": "AbidGrowMoreCineForge/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        hits = [h for h in data.get("hits", [])
                if h.get("imageWidth", 0) >= 1280]
        if not hits:
            return None
        hit = max(hits, key=lambda h: h.get("imageWidth", 0))
        img_url = hit.get("largeImageURL") or hit.get("webformatURL")
        return _download_picture(img_url, dest, timeout=45)
    except Exception as exc:
        if "429" in str(exc) or "403" in str(exc):
            _PICTURE_SOURCE_DOWN.add("pixabay")
            log("Pixabay ki free limit khatam ho gayi hai; baqi scenes "
                "mein doosray sources use honge.")
        else:
            log(f"Pixabay picture nahi mili ({exc}); doosra source try ho raha hai.")
        return None


def fetch_gemini_image_scene(prompt, log):
    """Gemini AI image user ki apni free Gemini key se (Google Flow ka
    API nahi hai, ye usi Google AI ka API wala rasta hai).
    Quota error par is job mein band — video kabhi nahi rukti."""
    load_env()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key or not prompt or "gemini-image" in _PICTURE_SOURCE_DOWN:
        return None
    dest = _picture_cache_path("gemini", prompt.lower())
    if _valid_picture(dest):
        return dest
    model = os.environ.get("GEMINI_IMAGE_MODEL",
                           "gemini-2.5-flash-image")
    try:
        data = _http_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            {"contents": [{"parts": [{"text":
                prompt + " Wide 16:9 cinematic image, no text, no watermark."}]}],
             "generationConfig": {"responseModalities": ["IMAGE"]}},
            {"x-goog-api-key": key}, timeout=90)
        parts = data["candidates"][0]["content"]["parts"]
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data") or {}
            b64 = inline.get("data")
            if b64:
                raw = base64.b64decode(b64)
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(raw)
                with Image.open(tmp) as im:
                    im.convert("RGB").save(dest, quality=90)
                tmp.unlink(missing_ok=True)
                if _valid_picture(dest):
                    return dest
        return None
    except Exception as exc:
        msg = str(exc)
        if any(code in msg for code in ("429", "403", "quota", "RESOURCE_EXHAUSTED")):
            _PICTURE_SOURCE_DOWN.add("gemini-image")
            log("Gemini AI picture ki free quota khatam ho gayi hai; "
                "baqi scenes mein asal photos ya panels use honge. "
                "Video nahi rukegi.")
        else:
            log(f"Gemini AI picture nahi bani ({exc}); doosra source try ho raha hai.")
        return None


def flow_import_images():
    """Google Flow se banayi images: tool ke uploads/flow folder mein
    daal dein, tool scene order mein use kar lega (optional)."""
    folder = BASE_DIR / "uploads" / "flow"
    if not folder.is_dir():
        return []
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    return sorted([f for f in folder.iterdir()
                   if f.is_file() and f.suffix.lower() in exts],
                  key=lambda f: f.name.lower())


# Free no-key asal photos: Wikimedia Commons + Openverse. Pollinations
# anonymous quota khatam ho to 402 deta hai, is liye asal photos pehle.
# Ek source is job mein fail (429/402/busy) ho jaye to baqi scenes ke
# liye use band kar dete hain taake har scene par waqt zaya na ho.
_PICTURE_SOURCE_DOWN = set()

def _strip_html(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text or ""))).strip()

def _attribution_path(dest):
    return dest.with_suffix(".attribution.json")

def _save_attribution(dest, attribution):
    try:
        _attribution_path(dest).write_text(
            json.dumps(attribution, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

def _read_attribution(dest):
    try:
        return json.loads(_attribution_path(dest).read_text(encoding="utf-8"))
    except Exception:
        return {}

def _clean_photo_query(query):
    words = re.findall(r"[A-Za-z0-9']+", str(query or ""))
    stop = {"the", "a", "an", "of", "in", "on", "at", "and", "with",
            "cinematic", "photorealistic", "photo", "image", "wide", "shot"}
    words = [w for w in words if w.lower() not in stop]
    return " ".join(words[:6])

def _title_matches_query(title, query):
    """Irrelevant photo roko: title mein query ka kam az kam ek ahem
    lafz hona chahiye (masalan documents wali query par jet ki photo nahi)."""
    title_words = set(re.findall(r"[a-z]{4,}", str(title or "").lower()))
    query_words = [w for w in re.findall(r"[a-z]{4,}", str(query or "").lower())
                   if w not in ("united", "states", "photo", "image")]
    if not query_words:
        return True
    return any(w in title_words or
               any(tw.startswith(w[:5]) for tw in title_words)
               for w in query_words)

def fetch_wikimedia_scene(query, log, variant=0):
    """Wikimedia Commons free photo (no key). Returns (path, attribution).
    Core search API use hota hai (purana generator=search aksar
    'cirrussearch-too-busy' deta tha), phir imageinfo se asal size/URL."""
    query = _clean_photo_query(query)
    if not query or "wikimedia" in _PICTURE_SOURCE_DOWN:
        return None, {}
    dest = _picture_cache_path("wikimedia", query.lower() + f"|{variant}")
    if _valid_picture(dest):
        cached_attr = _read_attribution(dest)
        if _title_matches_query(cached_attr.get("title", ""), query):
            return dest, cached_attr
        dest.unlink(missing_ok=True)  # purani irrelevant cached photo
    headers = {"User-Agent": "AbidGrowMoreCineForge/3.0.1 "
                             "(https://github.com/craftpro185-coder/"
                             "abid-grow-more-cineforge)"}
    try:
        search_url = ("https://api.wikimedia.org/core/v1/commons/search/page"
                      "?limit=12&q=" + urllib.parse.quote(query))
        req = urllib.request.Request(search_url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            found = json.loads(resp.read().decode("utf-8"))
        titles = [page.get("title", "") for page in found.get("pages", [])
                  if page.get("title", "").lower().endswith(
                      (".jpg", ".jpeg", ".png"))]
        if not titles:
            return None, {}
        info_url = ("https://commons.wikimedia.org/w/api.php?action=query"
                    "&prop=imageinfo&iiprop=url|size|mime|extmetadata"
                    "&iiurlwidth=1600&format=json&titles=" +
                    urllib.parse.quote("|".join(titles[:12])))
        req = urllib.request.Request(info_url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        pages = list(((data.get("query") or {}).get("pages") or {}).values())
        by_title = {page.get("title"): page for page in pages}
        candidates = []
        for title in titles:  # search relevance order mehfooz rakho
            page = by_title.get(title.replace("_", " ")) or by_title.get(title)
            if not page:
                continue
            info = (page.get("imageinfo") or [{}])[0]
            w, h = info.get("width", 0), info.get("height", 0)
            if not (w >= 1000 and h >= 500 and w >= h * 1.15 and
                    info.get("mime") in ("image/jpeg", "image/png")):
                continue
            if not _title_matches_query(page.get("title", ""), query):
                continue
            candidates.append((page, info))
        if candidates:
            start = variant % len(candidates)
            candidates = candidates[start:] + candidates[:start]
        for page, info in candidates[:4]:
            try:
                path = _download_picture(
                    info.get("thumburl") or info.get("url"), dest, timeout=45)
            except Exception:
                continue
            meta = info.get("extmetadata") or {}
            attribution = {
                "source": "Wikimedia Commons",
                "title": page.get("title", ""),
                "creator": _strip_html((meta.get("Artist") or {}).get("value")),
                "license": _strip_html(
                    (meta.get("LicenseShortName") or {}).get("value")),
                "url": info.get("descriptionurl", ""),
            }
            _save_attribution(dest, attribution)
            return path, attribution
        return None, {}
    except Exception as exc:
        _PICTURE_SOURCE_DOWN.add("wikimedia")
        log(f"Wikimedia photo nahi mili ({exc}); doosra free source "
            "try ho raha hai.")
        return None, {}

def fetch_openverse_scene(query, log):
    """Openverse free photo (no key basic). Returns (path, attribution)."""
    query = _clean_photo_query(query)
    if not query or "openverse" in _PICTURE_SOURCE_DOWN:
        return None, {}
    dest = _picture_cache_path("openverse", query.lower())
    if _valid_picture(dest):
        cached_attr = _read_attribution(dest)
        if _title_matches_query(cached_attr.get("title", ""), query):
            return dest, cached_attr
        dest.unlink(missing_ok=True)
    url = ("https://api.openverse.org/v1/images/?page_size=12"
           "&filter_dead=false&license_type=commercial,modification&q=" +
           urllib.parse.quote(query))
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "AbidGrowMoreCineForge/3.0.1 "
                          "(https://github.com/craftpro185-coder/"
                          "abid-grow-more-cineforge)"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = [r for r in data.get("results", [])
                   if (r.get("width") or 0) >= 1000
                   and (r.get("height") or 0) >= 500
                   and (r.get("width") or 0) >= (r.get("height") or 1) * 1.15
                   and r.get("url")]
        results.sort(key=lambda r: -(r.get("width") or 0))
        for result in results[:6]:
            if not _title_matches_query(result.get("title", ""), query):
                continue
            try:
                path = _download_picture(result["url"], dest, timeout=45)
            except Exception:
                continue
            attribution = {
                "source": "Openverse",
                "title": result.get("title", ""),
                "creator": result.get("creator", ""),
                "license": " ".join(str(x) for x in (
                    result.get("license", ""),
                    result.get("license_version", "")) if x).strip(),
                "url": result.get("foreign_landing_url", ""),
            }
            _save_attribution(dest, attribution)
            return path, attribution
        return None, {}
    except Exception as exc:
        _PICTURE_SOURCE_DOWN.add("openverse")
        log(f"Openverse photo nahi mili ({exc}); AI picture try ho rahi hai.")
        return None, {}

def fetch_free_photo_scene(query, log, variant_no=0):
    """Wikimedia pehle (zyada reliable), phir Openverse. Lambi query par
    kuch na mile to chhoti query (3 alfaaz, phir 2) dobara try karo."""
    cleaned = _clean_photo_query(query)
    words = cleaned.split()
    variants = []
    for variant in (cleaned, " ".join(words[:3]), " ".join(words[:2])):
        if variant and variant not in variants:
            variants.append(variant)
    for variant_index, variant in enumerate(variants):
        path, attribution = fetch_wikimedia_scene(
            variant, log, variant=variant_no + variant_index)
        if path:
            return path, attribution, "wikimedia"
    for variant in variants:
        path, attribution = fetch_openverse_scene(variant, log)
        if path:
            return path, attribution, "openverse"
    return None, {}, ""

def fetch_ai_scene(prompt, seed, log):
    """Pollinations free AI image (no key). Timeout + 1 retry.
    402 (anonymous quota khatam) aaye to is job mein dobara try nahi."""
    if not prompt or "pollinations" in _PICTURE_SOURCE_DOWN:
        return None
    dest = _picture_cache_path("ai", prompt.lower())
    if _valid_picture(dest):
        return dest
    url = ("https://image.pollinations.ai/prompt/" +
           urllib.parse.quote(prompt[:500]) +
           f"?width=1280&height=720&nologo=true&seed={seed}")
    last = None
    for attempt in range(2):
        try:
            return _download_picture(url, dest, timeout=75)
        except Exception as exc:
            last = exc
            if getattr(exc, "code", None) == 402:
                _PICTURE_SOURCE_DOWN.add("pollinations")
                log("AI picture ki free limit khatam ho gayi hai (402); "
                    "baqi scenes mein asal free photo ya illustrated "
                    "panel use hoga.")
                return None
            time.sleep(2)
    log(f"AI picture nahi bani ({last}); illustrated panel use hoga.")
    return None

def acquire_scene_pictures(scenes, preset, source, work_dir, log,
                           ref_images=None):
    """Har scene ke liye picture lao. source: auto|pexels|ai|panels.
    Auto order: reference > Flow import folder > Pexels/Pixabay stock
    (jo key ho) > Wikimedia/Openverse free asal photo > Gemini AI
    image (key ho) > Pollinations AI > illustrated panel.
    Progress log Roman Urdu mein. Scene['picture'] set hota hai."""
    source = (source or "auto").strip().lower()
    if source not in ("auto", "pexels", "ai", "panels"):
        source = "auto"
    _PICTURE_SOURCE_DOWN.clear()
    ref_images = ref_images or []
    pic_dir = work_dir / "pictures"
    pic_dir.mkdir(parents=True, exist_ok=True)
    got = {"ref": 0, "flow": 0, "pexels": 0, "pixabay": 0,
           "wikimedia": 0, "openverse": 0, "gemini-ai": 0, "ai": 0,
           "panel": 0}
    flow_images = flow_import_images() if source == "auto" else []
    if flow_images:
        log(f"Flow import folder mein {len(flow_images)} images mili hain; "
            "scene order mein use hongi.")
    query_counts = {}
    for i, scene in enumerate(scenes):
        log(f"Scene {i + 1}/{len(scenes)} picture ban rahi hai…")
        picture = None
        source_name = ""
        attribution = {}
        if ref_images:
            picture = Path(ref_images[i % len(ref_images)])
            source_name = "ref"
        if picture is None and i < len(flow_images):
            picture = flow_images[i]
            source_name = "flow"
        if picture is None and source in ("auto", "pexels"):
            picture = fetch_pexels_scene(scene.get("image_search_query", ""), log)
            if picture:
                source_name = "pexels"
        if picture is None and source in ("auto", "pexels"):
            picture = fetch_pixabay_scene(scene.get("image_search_query", ""), log)
            if picture:
                source_name = "pixabay"
        if picture is None and source == "auto" and \
                scene.get("visual_type") != "title":
            query_key = scene.get("image_search_query", "").lower()
            variant_no = query_counts.get(query_key, 0)
            query_counts[query_key] = variant_no + 1
            picture, attribution, source_name = fetch_free_photo_scene(
                scene.get("image_search_query", ""), log,
                variant_no=variant_no)
        if picture is None and source in ("auto", "ai") and \
                scene.get("visual_type") != "title":
            picture = fetch_gemini_image_scene(
                scene.get("ai_image_prompt", ""), log)
            if picture:
                source_name = "gemini-ai"
        if picture is None and source in ("auto", "ai") and \
                scene.get("visual_type") != "title":
            picture = fetch_ai_scene(scene.get("ai_image_prompt", ""),
                                     seed=1000 + i * 17, log=log)
            if picture:
                source_name = "ai"
        if picture is None:
            got["panel"] += 1
            scene["picture"] = ""
            scene["picture_source"] = "panel"
            scene["picture_attribution"] = {}
            continue
        got[source_name] = got.get(source_name, 0) + 1
        dest = pic_dir / f"scene-{i:03d}.jpg"
        try:
            if Path(picture).resolve() != dest.resolve():
                shutil.copyfile(picture, dest)
            scene["picture"] = str(dest)
        except Exception:
            scene["picture"] = str(picture)
        scene["picture_source"] = source_name
        scene["picture_attribution"] = attribution
        if attribution.get("title"):
            caption = re.sub(r"^File:", "", attribution["title"])
            caption = re.sub(r"\.(jpg|jpeg|png)$", "", caption, flags=re.I)
            scene["photo_caption"] = caption.replace("_", " ")[:52]
    log("Pictures tayyar: " +
        ", ".join(f"{k} {v}" for k, v in got.items() if v) + ".")
    return scenes


# ------------------------------------------- line-by-line visual matching
# MAIN FOCUS editing+visuals: har script line ka visual usi line ke
# nouns/action se match kare. AI key ho to per-line AI plan, warna
# noun/action extraction. Job log mein line -> query -> source table.
_LINE_VISUAL_MAP = [
    # politics / news
    (r"\b(senate|senators?)\b", "united states senate chamber"),
    (r"\b(house|representatives?|congress|capitol|lawmakers?|chamber)\b",
     "united states capitol building"),
    (r"\b(white house|president|oval office)\b", "white house washington dc"),
    (r"\b(governors?|states|across america|nationwide|map)\b",
     "united states map states"),
    (r"\b(court|judge|lawyers?|legal|gavel)\b", "courtroom judge gavel"),
    (r"\b(clock|deadlines?|calendar|hours left|running out|window)\b",
     "clock tower deadline time"),
    (r"\b(camera|on camera|interview)\b", "television camera news studio"),
    (r"\b(math|margin|numbers?|percent|count)\b",
     "calculator numbers chart desk"),
    (r"\b(document|documents|pages|files|clause|bill|amendments?)\b",
     "stack of government documents"),
    (r"\b(microphones?|press|statement|announcement|speech)\b",
     "press microphones podium"),
    (r"\b(money|cost|budget|dollars?|funding|debt)\b",
     "money budget documents calculator"),
    (r"\b(vote|voted|voting|tally|ballot|counted|whip count)\b",
     "voting ballot counting hands"),
    (r"\b(crowd|protest|rally|supporters|opponents)\b",
     "crowd rally flags street"),
    (r"\b(door|closed doors|behind closed)\b", "closed wooden door corridor"),
    (r"\b(night|tonight|evening|overnight)\b", "washington dc night capitol"),
    (r"\b(morning|friday|tomorrow|week)\b", "sunrise city skyline morning"),
    # bible / faith
    (r"\b(brokenhearted|sorrow|crushed|grief|tears|weep)\b",
     "sunrise light through clouds valley"),
    (r"\b(night|midnight|darkness)\b", "starry night sky mountains"),
    (r"\b(mercy|grace|forgiv\w*)\b", "hands raised golden light sky"),
    (r"\b(prayer|pray|praying)\b", "hands praying bible open"),
    (r"\b(mountain|mountains)\b", "mountain peak sunrise clouds"),
    (r"\b(sea|storm|waves|ocean|water)\b", "sea waves storm light"),
    (r"\b(desert|sand|wilderness)\b", "desert dunes sunrise road"),
    (r"\b(temple|church|altar)\b", "ancient stone temple sunlight"),
    (r"\b(scroll|scripture|bible|word|verse|psalm)\b",
     "open bible scroll candlelight"),
    (r"\b(shepherd|sheep|lamb)\b", "shepherd sheep green valley"),
    (r"\b(valley|shadow|darkness)\b", "green valley morning light"),
    (r"\b(stars|heaven|sky|angel)\b", "starry night sky milky way"),
    (r"\b(peace|rest|calm|still)\b", "calm lake reflection sunrise"),
    (r"\b(fear|worry|anxiety|panic|burden)\b",
     "person looking at sunrise mountains"),
    (r"\b(strength|strong|power|mighty)\b", "lion sunrise savanna"),
    (r"\b(path|walk|journey|road|step|steps)\b", "path through green hills sunrise"),
    (r"\b(light|shine|glory)\b", "sunlight rays forest morning"),
    (r"\b(heart|love)\b", "hands holding heart light"),
    # general
    (r"\b(money|stock|market|invest|bank|business)\b", "stock market chart screen"),
    (r"\b(doctor|hospital|health|patient)\b", "doctor hospital patient"),
    (r"\b(school|student|book|learn|library)\b", "library books shelves"),
    (r"\b(food|kitchen|cook|restaurant)\b", "kitchen cooking food"),
    (r"\b(computer|phone|technology|internet|robot)\b",
     "technology computer screen"),
    (r"\b(city|street|traffic)\b", "city street people walking"),
    (r"\b(family|home|house|children)\b", "family home warm light"),
    (r"\b(factory|port|ship|container|supply)\b", "container ship port cranes"),
    (r"\b(ancient|empire|ruins|history|king)\b", "ancient ruins temple stones"),
    (r"\b(forest|river|nature|trees)\b", "forest river sunlight"),
    (r"\b(fire|burn|flame)\b", "fire flames dark background"),
    (r"\b(rain|thunder|lightning)\b", "rain storm lightning sky"),
]
_LINE_STOPWORDS = set(
    "the a an and or but if then else when while of at by for with about "
    "into through after over between out against during without before "
    "under around among this that these those is are was were be been "
    "being have has had do does did will would shall should can could "
    "may might must i you he she it we they them his her its our their "
    "my your me him us not no yes so as to in on from up down off again "
    "further once here there all any both each few more most other some "
    "such only own same than too very just also now what which who whom "
    "how why because until per via one two first next still even ever "
    "never always often really much many made make makes get gets got "
    "go goes going come comes came take takes see sees know think feel "
    "feels look looks way thing things people time day days year years "
    "way".split())


def _line_visual_query(line, preset="general", topic=""):
    """Ek exact script line se visual query: pehle noun/action map,
    warna usi line ke content nouns (proper nouns pehle)."""
    low = (line or "").lower()
    for pattern, query in _LINE_VISUAL_MAP:
        if preset in ("bible", "warning") and re.search(
                r"washington|capitol|senate|voting|courtroom|government|"
                r"city skyline|microphones", query):
            continue
        if re.search(pattern, low):
            return query
    proper = [w for w in re.findall(r"\b[A-Z][a-z]{2,}\b",
                                    " ".join((line or "").split()[1:]))
              if w.lower() not in _LINE_STOPWORDS]
    words = [w for w in re.findall(r"[a-z]{4,}", low)
             if w not in _LINE_STOPWORDS]
    # lambay content words pehle, asal order barqarar
    picked = []
    for w in proper + words:
        if w.lower() not in [p.lower() for p in picked]:
            picked.append(w)
        if len(picked) >= 4:
            break
    context = {"politics": "washington dc", "bible": "biblical landscape",
               "warning": "dramatic sky landscape"}.get(preset, "cinematic")
    base = " ".join(picked) or _shorten_phrase(topic, max_words=4) \
        or "cinematic landscape"
    return f"{base} {context}".strip()


def _llm_line_visuals(lines, preset, topic, log):
    """AI key ho to har line ka visual plan ek hi call mein.
    Key na ho / fail ho to None (rule extraction chalega)."""
    load_env()
    if not (os.environ.get("GEMINI_API_KEY", "").strip() or
            os.environ.get("GROQ_API_KEY", "").strip()):
        return None
    numbered = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines))
    prompt = (
        "You are a video editor planning B-roll. Topic: " + topic +
        ". Style preset: " + preset + ".\nFor EACH numbered script line "
        "below, give a concrete photographic visual that matches that "
        "exact line's nouns and action (not the general topic). "
        "Return ONLY a JSON list, one object per line in order: "
        '[{"query": "3-6 word stock photo search query", '
        '"prompt": "one sentence image generation prompt, no text"}].\n'
        "Lines:\n" + numbered)
    text = _llm_call(prompt, log)
    data = _parse_json_list(text) if text else None
    if not data or len(data) < len(lines):
        return None
    out = []
    for item in data[:len(lines)]:
        if isinstance(item, dict) and item.get("query"):
            out.append({"query": str(item["query"]).strip()[:80],
                        "prompt": str(item.get("prompt") or "").strip()[:300]})
        else:
            out.append(None)
    return out if any(out) else None


def plan_line_visuals(scenes, preset, topic, log):
    """Har scene ki har line ke liye visual query plan karo aur
    scene['line_visuals'] mein rakho (picture baad mein acquire hogi)."""
    all_lines, owners = [], []
    for i, scene in enumerate(scenes):
        lines = _split_sentences(scene.get("narration", "")) or \
            [scene.get("headline") or topic]
        scene["_lines"] = lines
        for line in lines:
            all_lines.append(line)
            owners.append(i)
    ai_plan = _llm_line_visuals(all_lines, preset, topic, log) \
        if all_lines else None
    if ai_plan:
        log(f"AI visual plan: {len(all_lines)} lines ke liye per-line "
            "visual queries tayyar.")
    cursor = 0
    for i, scene in enumerate(scenes):
        visuals = []
        for line in scene.pop("_lines"):
            ai = ai_plan[cursor] if ai_plan else None
            cursor += 1
            query = (ai or {}).get("query") or \
                _line_visual_query(line, preset, topic)
            prompt = (ai or {}).get("prompt") or (
                query + ", bright cinematic wide shot, rich detail, "
                "clear subject, daylight, no text, no words, "
                "no watermark, not dark")
            visuals.append({"line": line, "query": query,
                            "ai_prompt": prompt,
                            "planned_by": "ai" if ai else "rule",
                            "picture": "", "source": "", "panel": "",
                            "attribution": {}})
        scene["line_visuals"] = visuals
    return scenes


def acquire_line_pictures(scenes, preset, source, work_dir, log,
                          ref_images=None):
    """Har line ki apni picture lao (scene ki ek picture nahi) aur
    job log mein line -> query -> source table likho. Source order
    scene wali hi: ref > flow > pexels/pixabay > free photo >
    gemini/pollinations AI > illustrated panel (line keywords se)."""
    source = (source or "auto").strip().lower()
    if source not in ("auto", "pexels", "ai", "panels"):
        source = "auto"
    _PICTURE_SOURCE_DOWN.clear()
    ref_images = ref_images or []
    pic_dir = work_dir / "pictures"
    pic_dir.mkdir(parents=True, exist_ok=True)
    flow_images = flow_import_images() if source == "auto" else []
    if flow_images:
        log(f"Flow import folder mein {len(flow_images)} images mili hain; "
            "line order mein use hongi.")
    got, query_counts, line_no = {}, {}, 0
    prev_panel = ""
    log("Line visuals table (line -> visual query -> picture source):")
    for i, scene in enumerate(scenes):
        for j, visual in enumerate(scene.get("line_visuals", [])):
            line_no += 1
            query = visual["query"]
            # repeat query par modifier badlo taake picture bhi badle
            seen = query_counts.get(query.lower(), 0)
            query_counts[query.lower()] = seen + 1
            fetch_query = query if seen == 0 else query + " " + [
                "evening", "close up", "wide angle", "sunrise",
                "aerial view"][seen % 5]
            picture, source_name, attribution = None, "", {}
            if ref_images:
                picture = Path(ref_images[(line_no - 1) % len(ref_images)])
                source_name = "ref"
            if picture is None and line_no - 1 < len(flow_images):
                picture = flow_images[line_no - 1]
                source_name = "flow"
            if picture is None and source in ("auto", "pexels"):
                picture = fetch_pexels_scene(fetch_query, log)
                if picture:
                    source_name = "pexels"
            if picture is None and source in ("auto", "pexels"):
                picture = fetch_pixabay_scene(fetch_query, log)
                if picture:
                    source_name = "pixabay"
            if picture is None and source == "auto":
                picture, attribution, source_name = \
                    fetch_free_photo_scene(fetch_query, log,
                                           variant_no=seen)
            if picture is None and source in ("auto", "ai"):
                picture = fetch_gemini_image_scene(
                    visual["ai_prompt"], log)
                if picture:
                    source_name = "gemini-ai"
            if picture is None and source in ("auto", "ai"):
                picture = fetch_ai_scene(visual["ai_prompt"],
                                         seed=1000 + line_no * 17, log=log)
                if picture:
                    source_name = "ai"
            if picture is None:
                panel = _choose_panel(
                    {"narration": visual["line"], "headline": query},
                    preset, line_no, prev_panel)
                prev_panel = panel
                visual.update({"picture": "", "panel": panel,
                               "source": f"panel:{panel}",
                               "attribution": {}})
                got["panel"] = got.get("panel", 0) + 1
            else:
                dest = pic_dir / f"line-{i:03d}-{j:02d}.jpg"
                try:
                    if Path(picture).resolve() != dest.resolve():
                        shutil.copyfile(picture, dest)
                    visual["picture"] = str(dest)
                except Exception:
                    visual["picture"] = str(picture)
                visual.update({"source": source_name, "panel": "",
                               "attribution": attribution})
                got[source_name] = got.get(source_name, 0) + 1
            log(f"Line visual {i + 1}.{j + 1}: \"{visual['line'][:90]}\" "
                f"-> query \"{fetch_query}\" "
                f"({visual['planned_by']}) -> source {visual['source']}"
                + (f" picture={Path(visual['picture']).name}"
                   if visual["picture"] else ""))
        # scene picture = pehli line ki picture (thumbnail / fallback)
        first = next((v for v in scene.get("line_visuals", [])
                      if v.get("picture")), None)
        scene["picture"] = first["picture"] if first else ""
        scene["picture_source"] = first["source"] if first else "panel"
        scene["picture_attribution"] = first["attribution"] if first else {}
        if first and (first.get("attribution") or {}).get("title"):
            caption = re.sub(r"^File:", "", first["attribution"]["title"])
            caption = re.sub(r"\.(jpg|jpeg|png)$", "", caption, flags=re.I)
            scene["photo_caption"] = caption.replace("_", " ")[:52]
    log("Line pictures tayyar: " +
        ", ".join(f"{k} {v}" for k, v in got.items() if v) +
        f" ({line_no} lines).")
    return scenes


# -------------------------------------------------------------------- voice
async def _tts_one(text, voice, dest):
    import edge_tts  # installed from requirements.txt
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(dest))


def make_voice(scene_texts, language, gender, work_dir, log):
    """
    Returns (audio_paths, durations, used_tts).
    Falls back to silent audio (correct timing) if edge-tts is unavailable
    or the network fails, so the render never crashes.
    """
    voice = VOICES.get((language, gender), VOICES[("en", "male")])
    paths, durations, used_tts = [], [], True
    for i, text in enumerate(scene_texts):
        dest = work_dir / f"voice-{i:03d}.mp3"
        ok = False
        try:
            asyncio.run(_tts_one(text, voice, dest))
            ok = dest.exists() and dest.stat().st_size > 1000
        except Exception as exc:
            if i == 0:
                log(f"Voiceover (edge-tts) nahi ban saka: {exc}. "
                    "Internet check karein — abhi silent audio ke saath render hoga.")
            used_tts = False
        if not ok:
            used_tts = False
            dest = work_dir / f"voice-{i:03d}.wav"
            est = max(3.0, len(text.split()) / 2.4)  # ~145 wpm
            run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                 "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{est:.2f}", str(dest)])
        paths.append(dest)
        durations.append(probe_duration(dest))
    return paths, durations, used_tts



# ------------------------------------------------- sample style learning
def _style_slug(name):
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "mera-style").lower()).strip("-")
    return slug or "mera-style"


def list_custom_styles():
    folder = BASE_DIR / "styles"
    styles = []
    if folder.is_dir():
        for f in sorted(folder.glob("*.json")):
            try:
                profile = json.loads(f.read_text(encoding="utf-8"))
                styles.append({"slug": profile.get("slug") or f.stem,
                               "name": profile.get("name") or f.stem,
                               "scene_seconds": profile.get("scene_seconds"),
                               "accent": profile.get("accent")})
            except Exception:
                continue
    return styles


def load_custom_style(slug):
    path = BASE_DIR / "styles" / f"{_style_slug(slug)}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def delete_custom_style(slug):
    path = BASE_DIR / "styles" / f"{_style_slug(slug)}.json"
    if path.is_file():
        path.unlink()
        return True
    return False


def _frame_stats(img):
    small = img.convert("RGB").resize((320, 180))
    px = list(small.getdata())
    n = len(px)
    brightness = sum(sum(c) / 3 for c in px) / n / 255
    saturation = 0.0
    for r, g, b in px[::7]:
        mx, mn = max(r, g, b), min(r, g, b)
        saturation += (mx - mn) / mx if mx else 0
    saturation /= max(1, len(px[::7]))
    quantized = small.quantize(colors=6, method=Image.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = sorted(quantized.getcolors() or [], reverse=True)
    colors = []
    for count, idx in counts[:5]:
        rgb = tuple(palette[idx * 3:idx * 3 + 3])
        colors.append("#%02x%02x%02x" % rgb)
    # edge density thirds (text region guess)
    gray = small.convert("L")
    gp = gray.load()
    thirds = [0.0, 0.0, 0.0]
    for y in range(1, 179):
        row_edge = 0
        for x in range(1, 319, 2):
            row_edge += abs(gp[x, y] - gp[x - 1, y]) + abs(gp[x, y] - gp[x, y - 1])
        thirds[min(2, y // 60)] += row_edge
    total_edge = sum(thirds) or 1
    thirds = [round(t / total_edge, 3) for t in thirds]
    return {"brightness": round(brightness, 3),
            "saturation": round(saturation, 3), "colors": colors,
            "edge_thirds": thirds}


def analyze_sample_video(video_path, name, log=print):
    """30s-1min sample video se style seekho: pacing, palette, caption
    position, transition, grade. Gemini key ho to vision description bhi.
    Profile styles/<slug>.json mein save hota hai."""
    video_path = Path(video_path)
    if not video_path.is_file():
        raise ValueError("Sample video file nahi mili. mp4/mov dobara select karein.")
    log("Sample video ka style seekh raha hoon…")
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries",
         "stream=codec_type,width,height,r_frame_rate,duration",
         "-of", "json", str(video_path)],
        capture_output=True, text=True)
    info = json.loads(probe.stdout or "{}")
    streams = info.get("streams", [])
    vstream = next((x for x in streams if x.get("codec_type") == "video"), {})
    duration = float(vstream.get("duration") or probe_duration(video_path) or 0)
    if duration <= 0:
        raise ValueError("Sample video parhi nahi ja saki. mp4/mov file dein.")
    fps = 30.0
    try:
        num, den = str(vstream.get("r_frame_rate", "30/1")).split("/")
        fps = float(num) / max(1.0, float(den))
    except Exception:
        pass
    # scene cuts
    cuts = []
    try:
        proc = subprocess.run(
            [FFMPEG, "-i", str(video_path), "-vf",
             "select='gt(scene,0.22)',metadata=print", "-f", "null", "-"],
            capture_output=True, text=True, timeout=180)
        cuts = [float(x) for x in
                re.findall(r"pts_time:([0-9.]+)", proc.stderr or "")]
        cuts = [c for c in cuts if 0.4 < c < duration - 0.2]
    except Exception:
        cuts = []
    scene_seconds = duration / (len(cuts) + 1)
    scene_seconds = max(2.5, min(20.0, scene_seconds))
    # frames: cuts par + barabar faslay par
    work = BASE_DIR / "cache" / "style-learn"
    work.mkdir(parents=True, exist_ok=True)
    times = sorted(set([round(duration * f, 2) for f in
                        (0.08, 0.25, 0.42, 0.58, 0.75, 0.92)] +
                       [round(c + 0.3, 2) for c in cuts[:4]]))
    frames, stats = [], []
    for i, t in enumerate(times[:10]):
        fpath = work / f"sample-{i:02d}.jpg"
        try:
            run([FFMPEG, "-y", "-v", "error", "-ss", f"{t:.2f}",
                 "-i", str(video_path), "-frames:v", "1",
                 "-vf", "scale=960:-2", str(fpath)])
            with Image.open(fpath) as im:
                stats.append(_frame_stats(im))
            frames.append(fpath)
        except Exception:
            continue
    if not stats:
        raise ValueError("Sample video se frames nahi nikal sakay.")
    brightness = sum(x["brightness"] for x in stats) / len(stats)
    saturation = sum(x["saturation"] for x in stats) / len(stats)
    thirds = [sum(x["edge_thirds"][i] for x in stats) / len(stats)
              for i in range(3)]
    palette = []
    for x in stats:
        for c in x["colors"]:
            if c not in palette:
                palette.append(c)
    # accent: sab se saturated palette color
    def _sat(hexcol):
        r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
        # saturated + na bohat halka na bohat gehra rang accent bane
        return (max(r, g, b) - min(r, g, b)) - abs(max(r, g, b) - 170) * 0.35
    accent = max(palette[:10], key=_sat) if palette else "#7c3aed"
    caption_position = "bottom" if thirds[2] >= thirds[0] else "top"
    headline_position = "top" if thirds[0] > 0.34 else "bottom-left"
    # audio loudness
    loudness = None
    try:
        proc = subprocess.run(
            [FFMPEG, "-i", str(video_path), "-af", "volumedetect",
             "-f", "null", "-"], capture_output=True, text=True, timeout=120)
        m = re.search(r"mean_volume:\s*(-?[0-9.]+) dB", proc.stderr or "")
        if m:
            loudness = float(m.group(1))
    except Exception:
        pass
    transition = "fade" if scene_seconds > 7 else "smoothleft"
    profile = {
        "name": str(name or "Mera Style").strip()[:60] or "Mera Style",
        "slug": _style_slug(name),
        "scene_seconds": round(scene_seconds, 1),
        "cuts": len(cuts), "duration": round(duration, 1),
        "width": vstream.get("width"), "height": vstream.get("height"),
        "fps": round(fps, 1),
        "palette": palette[:6], "accent": accent,
        "brightness": round(brightness, 3),
        "saturation": round(saturation, 3),
        "edge_thirds": [round(t, 3) for t in thirds],
        "caption": {"position": caption_position,
                    "margin_v": 54 if caption_position == "bottom" else 880,
                    "font_size": 58, "color": "#FFD700"},
        "headline_position": headline_position,
        "transition": transition,
        "grade": (f"eq=contrast={1.0 + min(0.14, saturation * 0.18):.2f}:"
                  f"saturation={0.9 + saturation * 0.5:.2f}:"
                  f"brightness={max(-0.06, min(0.06, (brightness - 0.5) * 0.12)):.2f}"),
        "loudness_db": loudness,
        "layout": "", "typography": "", "character_style": "",
        "caption_style": "", "mood": "",
    }
    # Gemini vision (key ho to) — style description JSON
    load_env()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini_key and frames:
        try:
            parts = [{"text":
                      "Analyze these video frames as an editing style. "
                      "Reply ONLY JSON with keys layout, typography, colors, "
                      "character_style, caption_style, mood, transition. "
                      "Short values."}]
            for fpath in frames[:5]:
                parts.append({"inlineData": {
                    "mimeType": "image/jpeg",
                    "data": base64.b64encode(fpath.read_bytes()).decode()}})
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            data = _http_json(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents": [{"parts": parts}],
                 "generationConfig": {"responseMimeType": "application/json"}},
                {"x-goog-api-key": gemini_key}, timeout=90)
            vision = json.loads(
                data["candidates"][0]["content"]["parts"][0]["text"])
            for key in ("layout", "typography", "character_style",
                        "caption_style", "mood"):
                if vision.get(key):
                    profile[key] = str(vision[key])[:240]
            log("Gemini vision ne sample ka style samajh liya hai.")
        except Exception as exc:
            log(f"Gemini vision nahi chala ({exc}); local analysis use hoga.")
    folder = BASE_DIR / "styles"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{profile['slug']}.json"
    dest.write_text(json.dumps(profile, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    log(f"Style seekh liya: '{profile['name']}' — scene takreeban "
        f"{profile['scene_seconds']}s, accent {accent}, captions "
        f"{caption_position}, transition {transition}.")
    return profile


# ----------------------------------------------------------------- captions
def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(scenes, durations, dest, offsets=None):
    lines, idx, clock = [], 1, 0.0
    for si, (scene, dur) in enumerate(zip(scenes, durations)):
        if offsets and si < len(offsets):
            clock = offsets[si]
        words = scene["narration"].split()
        chunks = [" ".join(words[i:i + 6]) for i in range(0, len(words), 6)] or [""]
        step = dur / len(chunks)
        for j, chunk in enumerate(chunks):
            start, end = clock + j * step, clock + (j + 1) * step
            lines.append(f"{idx}\n{srt_time(start)} --> {srt_time(end)}\n{chunk}\n")
            idx += 1
        clock += dur
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest



def _ass_color(hexcol):
    try:
        r, g, b = (int(str(hexcol).lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        return "&H00%02X%02X%02X" % (b, g, r)
    except Exception:
        return "&H0000D7FF"


def _ass_time(seconds):
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    sec, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{sec:02d}.{cs:02d}"


def write_ass(scenes, durations, dest, offsets=None, caption_style=None):
    """Professional karaoke captions (ASS): bottom third, bold white,
    black outline, current word yellow highlight (karaoke sweep), max 5
    alfaaz per line. PlayRes 1920x1080 hai is liye MarginV asal
    pixels mein hai — caption kabhi center mein nahi aayega.
    (Purana SRT force_style MarginV 92-118 chhoti script resolution
    par lagta tha, is liye caption center mein uth jata tha.)"""
    style_line = (
        "Style: Karaoke,Arial,%d,%s,&H00FFFFFF,&H00000000,"
        "&H96000000,-1,0,0,0,100,100,0,0,1,4,2,2,120,120,%d,1\n\n"
        % (int((caption_style or {}).get("font_size") or 58),
           _ass_color((caption_style or {}).get("color") or "#FFD700"),
           int((caption_style or {}).get("margin_v") or 54)))
    header = (
        "[Script Info]\nTitle: CineForge Captions\nScriptType: v4.00+\n"
        "PlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        + style_line +
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n")
    lines = [header]
    clock = 0.0
    for si, (scene, dur) in enumerate(zip(scenes, durations)):
        if offsets and si < len(offsets):
            clock = offsets[si]
        words = scene["narration"].split()
        if not words or dur <= 0:
            clock += dur
            continue
        per_word = dur / len(words)
        for i in range(0, len(words), 5):
            chunk = words[i:i + 5]
            start = clock + i * per_word
            end = clock + (i + len(chunk)) * per_word
            text = ""
            for w in chunk:
                clean = w.replace("{", "(").replace("}", ")")
                text += "{\\k%d}%s " % (max(8, int(round(per_word * 100))), clean)
            lines.append(
                f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},"
                f"Karaoke,,0,0,0,,{text.strip()}\n")
        clock += dur
    dest.write_text("".join(lines), encoding="utf-8")
    return dest


def _asset_file(folder, name):
    """Bundled asset (sfx/music): binary na ho to .b64 se bana do."""
    folder_path = BASE_DIR / "assets" / folder
    dest = folder_path / name
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    encoded = folder_path / (name + ".b64")
    if encoded.is_file():
        try:
            folder_path.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(base64.b64decode(
                "".join(encoded.read_text(encoding="ascii").split())))
            return dest
        except Exception:
            return None
    return None

# ------------------------------------------------------------------- render

def render_video(scene_images, audio_paths, durations, work_dir, out_path,
                 burn_captions, srt_path, use_nvenc, log, caption_style=None,
                 audio_offsets=None, background_music=False, zoom=False,
                 transitions=None, sfx_events=None, sfx_volume=0.35,
                 vfx=True, preset="general", grade_override=None):
    """Clips render + smooth xfade transitions (black dip kabhi nahi) +
    SFX mix + background music + captions burn.
    transitions: har boundary ke liye (name, duration) list.
    sfx_events: [(time_seconds, sfx_name)] final timeline par."""
    clips = []
    offsets = audio_offsets or [0.0] * len(scene_images)
    transitions = transitions or []
    # har clip ko transition duration jitna lamba render karo (aakhri ke
    # ilawa) taake xfade ke baad total duration wohi rahe
    ext_durations = []
    for i, dur in enumerate(durations):
        extra = transitions[i][1] if i < len(transitions) else 0.0
        ext_durations.append(dur + extra)
    grade = {
        "politics": "eq=contrast=1.06:saturation=1.08",
        "bible": "eq=contrast=1.02:saturation=1.12:gamma_r=1.04:gamma_b=0.96",
        "warning": "eq=contrast=1.05:saturation=1.05:gamma_r=1.03",
        "documentary": "eq=contrast=1.08:saturation=0.92:gamma=0.98",
        "finance": "eq=contrast=1.05:saturation=1.10",
        "health": "eq=contrast=1.03:saturation=1.14:brightness=0.02",
        "story": "eq=contrast=1.04:saturation=1.15:gamma_r=1.05:gamma_b=0.95",
    }.get(preset, "eq=contrast=1.04:saturation=1.08")
    if grade_override:
        grade = grade_override
    for i, (img, audio) in enumerate(zip(scene_images, audio_paths)):
        offset = offsets[i] if i < len(offsets) else 0.0
        dur = ext_durations[i]
        clip = work_dir / f"clip-{i:03d}.mp4"
        filters = ["scale=1920:1080"]
        if zoom:
            frames = max(30, int(dur * 30))
            # slow zoom punch picture ke andar; text inset hai, crop nahi
            # tez slow-pan: bara scale + crop harkat (zoompan slow tha)
            # halka pan (2.5%) taake kinare ka text kabhi crop na ho:
            # crop window zyada se zyada 48px idhar/udhar jata hai,
            # layout ka text inset is se zyada hai
            filters = ["scale=1968:1107",
                       f"crop=1920:1080:x='24+24*sin(n/{frames}*3.14159)':y=13"]
        if vfx:
            filters.append(grade)
            filters.append("vignette=angle=PI/5")
            if preset in ("documentary", "story", "bible"):
                filters.append("noise=alls=5:allf=t+u")
        filters.append("format=yuv420p")
        vf = ",".join(filters)
        encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if use_nvenc \
            else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
        if str(img).endswith(".mp4"):
            # prebuilt animated scene clip (audio andar hai)
            cmd = [FFMPEG, "-y", "-v", "error", "-i", str(img),
                   "-vf", vf, *encoder, "-c:a", "aac", "-b:a", "160k",
                   "-ar", "44100", "-ac", "2",
                   "-t", f"{dur:.2f}", "-r", "30", str(clip)]
        else:
            cmd = [FFMPEG, "-y", "-v", "error", "-loop", "1", "-i", str(img),
                   "-ss", f"{offset:.2f}", "-i", str(audio),
                   "-vf", vf, *encoder, "-c:a", "aac", "-b:a", "160k",
                   "-ar", "44100", "-ac", "2",
                   "-t", f"{dur:.2f}", "-r", "30", str(clip)]
        try:
            run(cmd)
        except RuntimeError:
            if not use_nvenc:
                raise
            log("NVENC fail hua, CPU (libx264) par switch kar raha hoon…")
            use_nvenc = False
            cmd[cmd.index("h264_nvenc")] = "libx264"
            if "p4" in cmd:
                cmd[cmd.index("p4")] = "veryfast"
            if "-cq" in cmd:
                cmd[cmd.index("-cq")] = "-crf"
            run(cmd)
        clips.append(clip)
        log(f"Scene {i + 1}/{len(scene_images)} render ho gaya.")

    joined = work_dir / "joined.mp4"
    joined_ok = False
    if len(clips) > 1 and transitions:
        try:
            inputs = []
            for clip in clips:
                inputs += ["-i", clip.name]
            fc, alabel, clock = [], "0:a", 0.0
            # xfade ke liye har input ka timebase normalize karna lazmi hai,
            # warna chained xfade frames gira deta hai (video chhoti ho jati)
            for i in range(len(clips)):
                fc.append(f"[{i}:v]fps=30,settb=AVTB,format=yuv420p[vv{i}]")
            vlabel = "vv0"
            for i in range(len(clips) - 1):
                name, tdur = transitions[i] if i < len(transitions) else ("fade", 0.4)
                clock += durations[i]
                # clip tdur lamba render hua hai; transition usi extra tail
                # mein hoti hai taake total duration aur audio sync barqarar rahe
                offset = clock
                fc.append(f"[{vlabel}][vv{i + 1}]xfade=transition={name}:"
                          f"duration={tdur:.2f}:offset={offset:.2f}[v{i + 1}]")
                fc.append(f"[{alabel}][{i + 1}:a]acrossfade=d={tdur:.2f}[a{i + 1}]")
                vlabel, alabel = f"v{i + 1}", f"a{i + 1}"
            encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if use_nvenc \
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
            run([FFMPEG, "-y", "-v", "error", *inputs,
                 "-filter_complex", ";".join(fc),
                 "-map", f"[{vlabel}]", "-map", f"[{alabel}]",
                 *encoder, "-c:a", "aac", "-b:a", "160k",
                 "-r", "30", joined.name], cwd=work_dir)
            # sanity: video stream ki lambai expected ke qareeb honi chahiye,
            # warna xfade ne frames giraye hain — concat fallback use karo
            expected = sum(durations)
            got = probe_video_duration(joined)
            if abs(got - expected) > max(2.0, expected * 0.08):
                raise RuntimeError(
                    f"xfade duration mismatch: video {got:.1f}s, expected {expected:.1f}s")
            joined_ok = True
            log("Smooth transitions lag gaye (xfade, black dip nahi).")
        except Exception as exc:
            log(f"Transitions fail ({exc}); seedha join use hoga.")
    if not joined_ok:
        concat_file = work_dir / "concat.txt"
        concat_file.write_text(
            "".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
        run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", concat_file.name, "-c", "copy", joined.name], cwd=work_dir)

    # SFX + background music mix (voice ke neeche, duck volume)
    mixed = joined
    sfx_events = [(t, n) for t, n in (sfx_events or []) if t >= 0]
    music_path = _asset_file("music", "ambient.mp3") if background_music else None
    if sfx_events or music_path:
        try:
            inputs = ["-i", joined.name]
            filters = ["[0:a]volume=1.0[voice]"]
            labels = ["[voice]"]
            idx = 1
            if music_path:
                inputs += ["-stream_loop", "-1", "-i", str(music_path)]
                filters.append(f"[{idx}:a]volume=0.07[music]")
                labels.append("[music]")
                idx += 1
            for j, (when, sfx_name) in enumerate(sfx_events[:80]):
                sfx_path = _asset_file("sfx", f"{sfx_name}.wav")
                if not sfx_path:
                    continue
                inputs += ["-i", str(sfx_path)]
                delay = int(when * 1000)
                filters.append(
                    f"[{idx}:a]volume={max(0.0, min(1.0, sfx_volume)):.2f},"
                    f"adelay={delay}|{delay}[sfx{j}]")
                labels.append(f"[sfx{j}]")
                idx += 1
            if len(labels) > 1:
                filters.append(
                    "".join(labels) +
                    f"amix=inputs={len(labels)}:duration=first:"
                    "dropout_transition=0:normalize=0[aout]")
                mixed = work_dir / "mixed.mp4"
                run([FFMPEG, "-y", "-v", "error", *inputs,
                     "-filter_complex", ";".join(filters),
                     "-map", "0:v", "-map", "[aout]",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                     mixed.name], cwd=work_dir)
                log("SFX" + (" + background music" if music_path else "") +
                    " mix ho gaya.")
        except Exception as exc:
            log(f"SFX/music mix fail ({exc}); asal audio use hogi.")
            mixed = joined

    if burn_captions and srt_path and Path(srt_path).exists():
        try:
            encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if use_nvenc \
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
            cap_name = Path(srt_path).name
            cap_filter = (f"ass={cap_name}" if cap_name.endswith(".ass")
                          else f"subtitles={cap_name}")
            run([FFMPEG, "-y", "-v", "error", "-i", mixed.name,
                 "-vf", cap_filter,
                 *encoder, "-c:a", "copy", str(out_path)], cwd=work_dir)
            log("Captions video mein burn kar diye gaye.")
            return out_path
        except RuntimeError as exc:
            log(f"Caption burn fail ({exc}); bina burn ki hui video save ho rahi hai. "
                "SRT file alag se mojood hai.")
    shutil.copyfile(mixed, out_path)
    return out_path

# ------------------------------------------------------------- preset extras
CAPTION_STYLES = {
    "general": ("FontName=Arial,FontSize=20,Bold=1,PrimaryColour=&HFFFFFF,"
                "OutlineColour=&H000000,Outline=2,Alignment=2,MarginV=54"),
    "bible": ("FontName=Georgia,FontSize=17,Bold=1,PrimaryColour=&H00E0F6FF,"
              "OutlineColour=&H00182C3C,Outline=2,Alignment=2,MarginV=54"),
    "warning": ("FontName=Arial,FontSize=19,Bold=1,PrimaryColour=&H00FFFFFF,"
                "OutlineColour=&H002A1EC4,Outline=2,Alignment=2,MarginV=54"),
    "politics": ("FontName=Arial,FontSize=18,Bold=1,PrimaryColour=&H005C2618,"
                 "OutlineColour=&H00FFFFFF,Outline=2,Alignment=2,MarginV=54"),
    "documentary": ("FontName=Georgia,FontSize=19,Bold=1,PrimaryColour=&H00E8F4FF,"
                    "OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=54"),
    "finance": ("FontName=Arial,FontSize=19,Bold=1,PrimaryColour=&H00FFFFFF,"
                "OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=54"),
    "health": ("FontName=Arial,FontSize=19,Bold=1,PrimaryColour=&H00FFFFFF,"
               "OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=54"),
    "story": ("FontName=Georgia,FontSize=19,Bold=1,PrimaryColour=&H00FFF2E0,"
              "OutlineColour=&H00000000,Outline=2,Alignment=2,MarginV=54"),
}

def _chapter_time(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}" \
        if seconds >= 3600 else f"{seconds // 60}:{seconds % 60:02d}"

def write_preset_extras(out_dir, preset, topic, channel, scenes, durations):
    """Preset ke hisaab se extra files: chapters / description / sources."""
    extras = {}
    if preset != "politics":
        lines, clock = [], 0.0
        for scene, dur in zip(scenes, durations):
            title = (scene.get("headline") or scene.get("title") or "Part").strip()
            ref = scene.get("reference")
            lines.append(f"{_chapter_time(clock)} {title}" + (f" ({ref})" if ref else ""))
            clock += dur
        path = out_dir / "chapters.txt"
        note = ("\n\nNote: scripture references publish se pehle apni Bible "
                "se verify karein.\n" if preset in ("bible", "warning") else "\n")
        path.write_text("\n".join(lines) + note, encoding="utf-8")
        extras["chapters"] = str(path)
    if preset == "politics":
        tags = "#USPolitics #Congress #Senate #PoliticsExplained #BreakingNews"
        desc = out_dir / "description.txt"
        desc.write_text(
            f"{topic}\n\n"
            f"In this video we break down {topic} with the numbers on the table: "
            "what happened, the timeline, the vote math, and what could happen next.\n\n"
            "What do you think happens next? Share your forecast in the comments.\n\n"
            "SOURCES\n"
            "[Yahan apne verified sources ke links likhein — sources.txt dekhein]\n\n"
            "⚠️ FACT-CHECK: Publish karne se pehle har number, date aur daawa apne "
            "verified source se lazmi check karein.\n\n"
            f"{tags}\n\n— {channel or BRAND}\n", encoding="utf-8")
        extras["description"] = str(desc)
        src = out_dir / "sources.txt"
        src.write_text(
            "SOURCES CHECKLIST — US Politics Explainer\n"
            "==========================================\n"
            "Har daaway ke saamne verified source ka link likhein. Bina source ke\n"
            "koi number ya khabar publish na karein.\n\n"
            "[ ] Headline number/vote count — source link: \n"
            "[ ] Dates aur timeline — source link: \n"
            "[ ] Quotes — source link: \n"
            "[ ] Seat/threshold math — source link: \n"
            "[ ] Thumbnail ka daawa — source link: \n\n"
            "⚠️ Ghalat khabar channel ko nuqsan de sakti hai. Ek banda facts\n"
            "check karke tick kare, phir hi upload karein.\n", encoding="utf-8")
        extras["sources"] = str(src)
    credits = []
    for i, scene in enumerate(scenes):
        attr = scene.get("picture_attribution") or {}
        if attr:
            credits.append(
                f"Scene {i + 1}: {attr.get('title') or 'Photo'} — "
                f"{attr.get('creator') or 'Unknown'} "
                f"({attr.get('license') or 'license dekhein'}) "
                f"via {attr.get('source') or ''} {attr.get('url') or ''}".strip())
    if credits:
        credit_text = ("PICTURE CREDITS\n"
                       "Ye asal photos free license par li gayi hain. "
                       "Publish karte waqt ye credits video description "
                       "mein shamil karein.\n\n" + "\n".join(credits) + "\n")
        credit_path = out_dir / "picture-credits.txt"
        credit_path.write_text(credit_text, encoding="utf-8")
        extras["picture_credits"] = str(credit_path)
        desc_path = out_dir / "description.txt"
        if desc_path.exists():
            with desc_path.open("a", encoding="utf-8") as fh:
                fh.write("\n" + credit_text)
    return extras


# --------------------------------------------------------------- orchestrator

# ------------------------------------------------- pacing + heavy editing
# Har visual zyada se zyada ~5.5s: har jumla/line par visual change, lamba
# jumla sub-visuals mein (picture crop/panel + headline/keypoint badal kar).
# B-roll cut aam tor par har 3-5s. Voiceover timing aur captions bilkul
# nahi badaltay — sirf scene clip ke andar ke frames badaltay hain.
MAX_VISUAL_SECONDS = 5.5
_TRANSITION_KINDS = ["whip", "morph", "zoomblur", "glitch", "filmburn",
                     "highlight"]
_TRANSITION_KINDS_GENTLE = ["morph", "filmburn", "highlight", "zoomblur",
                            "morph", "whip"]
_ZOOM_PATHS = [(0.0, 0.55), (1.0, 0.45), (0.15, 0.85), (0.85, 0.2),
               (0.3, 0.95), (0.7, 0.05)]


def _visual_segments(scene, duration, preset, index):
    """Scene ko visual segments mein todo: har jumla = naya visual,
    5s se lamba jumla barabar sub-visuals mein (har ek <=5.5s, aam
    tor par 3-5s). Har segment ka apna headline/keypoints/panel/crop."""
    duration = max(0.4, float(duration))
    sentences = _split_sentences(scene.get("narration", "")) or \
        [scene.get("headline") or scene.get("title") or ""]
    weights = [max(1, len(s.split())) for s in sentences]
    total_w = sum(weights)
    allowed = PANEL_SETS.get(preset, PANEL_SETS["general"])
    panel_start = allowed.index(scene["panel"]) \
        if scene.get("panel") in allowed else index % len(allowed)
    kinds = _TRANSITION_KINDS_GENTLE if preset in ("bible", "story") \
        else _TRANSITION_KINDS
    generic_cards = ["quote", "timeline", "document", "clock", "map"]
    real_card = scene.get("data_type") in (
        "house_dots", "senate_dots", "vote_bars", "big_stat")
    # headline/keypoint pool: chhota chunk ho to bhi har visual ka
    # headline asal scene text se badalta rahe, repeat na ho
    pool = []
    for cand in [scene.get("headline") or scene.get("title") or ""] + \
            [b for b in scene.get("bullets", []) if b] + \
            _key_points(scene.get("narration", ""),
                        scene.get("headline", ""), count=3) + \
            [_shorten_phrase(s, max_words=8) for s in sentences]:
        cand = re.sub(r"\s+", " ", str(cand)).strip().rstrip(".!?")
        if len(cand.split()) >= 3 and \
                cand.lower() not in [p.lower() for p in pool]:
            pool.append(cand[0].upper() + cand[1:])
    segments, clock, prev_headline, prev_panel = [], 0.0, "", ""
    for si, sentence in enumerate(sentences):
        sent_dur = duration * weights[si] / total_w
        parts = 1
        if sent_dur > 5.0:
            parts = max(2, math.ceil(sent_dur / 4.2))
        words = sentence.split()
        for part in range(parts):
            seg_dur = sent_dur / parts
            lo = int(len(words) * part / parts)
            hi = int(len(words) * (part + 1) / parts) if part < parts - 1 \
                else len(words)
            text = " ".join(words[lo:hi]) or sentence
            n = len(segments)
            if n == 0 and (scene.get("headline") or scene.get("title")):
                headline = scene.get("headline") or scene.get("title")
            elif part == 0 and len(text.split()) >= 4:
                # jumlay ki shuruaat = saaf headline; beech ka tukra
                # headline nahi banta, wahan pool se headline badalta hai
                headline = _clean_headline(text, "", "")
                if headline == "The Full Story" and pool:
                    headline = pool[n % len(pool)]
            elif pool:
                headline = pool[n % len(pool)]
            else:
                headline = _clean_headline(text, "", "")
            if headline.lower() == prev_headline.lower():
                for step in range(1, len(pool) + 1):
                    cand = pool[(n + step) % len(pool)] if pool else ""
                    if cand and cand.lower() != prev_headline.lower():
                        headline = cand
                        break
                else:
                    alt = _shorten_phrase(text, max_words=7, min_words=3)
                    headline = alt[0].upper() + alt[1:] \
                        if len(alt.split()) >= 3 \
                        else headline + " — Continued"
            panel = allowed[(panel_start + n) % len(allowed)]
            if panel == prev_panel:
                panel = allowed[(panel_start + n + 1) % len(allowed)]
            bullets = _key_points(text, headline)
            if len(bullets) < 3 and pool:
                rotated = pool[n % len(pool):] + pool[:n % len(pool)]
                for b in rotated:
                    if b not in bullets and \
                            b.lower() != headline.lower():
                        bullets.append(b)
                    if len(bullets) >= 3:
                        break
            sub = dict(scene)
            sub.update({
                "narration": text, "headline": headline, "title": headline,
                "bullets": bullets[:3], "panel": panel,
                "_kinetic_mode": (index + n) % 5,
            })
            if not (real_card and n == 0):
                sub["data_type"] = generic_cards[
                    (index + n) % len(generic_cards)] \
                    if preset == "politics" or not real_card else \
                    scene.get("data_type")
                if sub["data_type"] != "big_stat":
                    sub.pop("vote", None)
            if preset == "politics":
                sub["kicker"] = ["WASHINGTON, D.C.", "WHAT HAPPENED",
                                 "THE DETAILS", "THE TIMELINE",
                                 "WHAT COMES NEXT", "ACROSS AMERICA"][
                                     (index + n) % 6]
                if sub.get("highlight") and sub["highlight"].lower() \
                        not in (headline + " " + text).lower():
                    sub["highlight"] = ""
            if n > 0 and sub.get("reference") and \
                    sub["reference"].lower() not in text.lower():
                sub.pop("reference", None)
            zoom_from, zoom_to = _ZOOM_PATHS[n % len(_ZOOM_PATHS)]
            line_visuals = scene.get("line_visuals") or []
            lv = line_visuals[si] if si < len(line_visuals) else {}
            if lv.get("picture"):
                sub["picture"] = lv["picture"]
            elif lv:
                sub["picture"] = ""
                if lv.get("panel"):
                    # line ke keywords wala panel; sub-visuals mein
                    # panel rotation phir bhi chalti hai
                    panel = lv["panel"] if part == 0 else panel
                    sub["panel"] = panel
            segments.append({
                "start": clock, "end": clock + seg_dur, "text": text,
                "scene": sub, "headline": headline, "panel": panel,
                "picture": lv.get("picture", ""),
                "visual_query": lv.get("query", ""),
                "picture_source": (f"panel:{panel}"
                                   if str(lv.get("source", ""))
                                   .startswith("panel:")
                                   else lv.get("source", "")),
                "zoom_from": zoom_from, "zoom_to": zoom_to,
                "transition": kinds[(index + n) % len(kinds)] if n else None,
            })
            clock += seg_dur
            prev_headline, prev_panel = headline, panel
    if segments:
        segments[-1]["end"] = duration
    return segments


def _speed_ramp(t):
    """Speed-ramp easing: shuru tez, phir slow settle (fast-slow)."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 2.6


def _overshoot(t):
    """Scale-pop overshoot: 0.975 se pop, halka overshoot, phir 1.0.
    Crop kabhi 1% se zyada nahi — kinare ka text mehfooz."""
    if t >= 1:
        return 1.0
    return 1 - 0.025 * math.exp(-4.5 * t) * math.cos(t * math.pi * 2.2)


def _center_scale(img, scale):
    if abs(scale - 1.0) < 0.002:
        return img
    w, h = img.size
    nw, nh = max(2, int(w * scale)), max(2, int(h * scale))
    resized = img.resize((nw, nh), Image.BILINEAR)
    if scale >= 1:
        x, y = (nw - w) // 2, (nh - h) // 2
        return resized.crop((x, y, x + w, y + h))
    canvas = img.filter(ImageFilter.GaussianBlur(18))
    canvas.paste(resized, ((w - nw) // 2, (h - nh) // 2))
    return canvas


def _h_streak(img, amount=14):
    """Horizontal motion-blur streaks (whip pan / tez harkat)."""
    w, h = img.size
    small = img.resize((max(8, w // max(2, amount)), h), Image.BILINEAR)
    return small.resize((w, h), Image.BILINEAR)


def _zoom_blur(img, strength=0.5):
    """Zoom blur: baray scale wali dhundli copies ka blend
    (half-res par bana kar upscale — tez, look wohi)."""
    w, h = img.size
    small = img.resize((w // 3, h // 3), Image.BILINEAR) \
        .filter(ImageFilter.GaussianBlur(2))
    out = img
    for scale, alpha in ((1.04, 0.38), (1.10, 0.28)):
        layer = _center_scale(small, scale).resize((w, h), Image.BILINEAR)
        out = Image.blend(out, layer, alpha * strength)
    return out


def _rgb_split(img, dx=10):
    from PIL import ImageChops
    r, g, b = img.split()
    return Image.merge("RGB", (ImageChops.offset(r, dx, 0), g,
                               ImageChops.offset(b, -dx, 0)))


def _glitch(img, seed=0, strength=1.0):
    """Subtle glitch: RGB split + horizontal slice offsets."""
    rng = random.Random(seed)
    out = _rgb_split(img, int(12 * strength))
    w, h = out.size
    for _ in range(int(7 * strength) + 2):
        y = rng.randint(0, h - 60)
        band_h = rng.randint(8, 46)
        dx = rng.randint(-70, 70)
        band = out.crop((0, y, w, y + band_h))
        out.paste(band, (dx, y))
    return out


_LEAK_MASK = None


def _light_leak(img, amount, corner=0, warm=(255, 176, 92)):
    """Corner se garam light leak (screen-style overlay)."""
    global _LEAK_MASK
    if amount <= 0.01:
        return img
    if _LEAK_MASK is None:
        mask = Image.new("L", (480, 270), 0)
        md = ImageDraw.Draw(mask)
        md.ellipse([-220, -160, 300, 220], fill=255)
        _LEAK_MASK = mask.filter(ImageFilter.GaussianBlur(60))
    mask = _LEAK_MASK.resize(img.size, Image.BILINEAR)
    if corner % 4 == 1:
        mask = mask.transpose(Image.FLIP_LEFT_RIGHT)
    elif corner % 4 == 2:
        mask = mask.transpose(Image.FLIP_TOP_BOTTOM)
    elif corner % 4 == 3:
        mask = mask.transpose(Image.ROTATE_180)
    mask = mask.point(lambda v: int(v * min(1.0, amount)))
    overlay = Image.new("RGB", img.size, warm)
    return Image.composite(overlay, img, mask)


def _film_burn(img, amount):
    """Film burn flash: narangi-safed chamak jo jaldi bujhti hai."""
    if amount <= 0.01:
        return img
    burned = _light_leak(img, amount, corner=1, warm=(255, 214, 150))
    flash = Image.new("RGB", img.size, (255, 240, 214))
    return Image.blend(burned, flash, min(0.75, amount * 0.8))


def _highlight_sweep(img, progress, strength=0.35):
    """Diagonal highlight sweep band frame ke paar guzarta hai."""
    if progress <= 0 or progress >= 1:
        return img
    w, h = img.size
    overlay = Image.new("RGBA", (w // 4, h // 4), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    cx = int((-300 + (w + 600) * progress) / 4)
    alpha = int(255 * strength * math.sin(math.pi * progress))
    od.polygon([(cx - 48, h // 4), (cx - 10, 0), (cx + 33, 0),
                (cx - 5, h // 4)], fill=(255, 246, 200, alpha))
    overlay = overlay.filter(ImageFilter.GaussianBlur(6)) \
        .resize((w, h), Image.BILINEAR)
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


_CALLOUT_ANCHORS = {
    "politics": [(545, 640), (720, 520), (420, 700), (640, 610)],
    "bible": [(1300, 300), (1720, 760), (1260, 830), (1740, 320)],
    "warning": [(1300, 300), (420, 760), (1720, 760), (700, 420)],
}


def _callout(img, progress, preset, seg_no, color):
    """Callout circle + arrow draw-on (segment ke pehle second mein)."""
    if progress <= 0:
        return img
    anchors = _CALLOUT_ANCHORS.get(
        preset, [(1490, 480), (480, 430), (1490, 640), (620, 760)])
    cx, cy = anchors[seg_no % len(anchors)]
    r = 150
    draw = ImageDraw.Draw(img, "RGBA")
    accent = (196, 30, 42) if preset in ("politics", "bible", "warning") \
        else tuple(color)
    sweep = 360 * _ease(min(1.0, progress))
    # paint-bucket fill circle ke andar left se right bharta hai
    fill_w = int(2 * r * _ease(min(1.0, progress)))
    if fill_w > 4:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.pieslice([cx - r, cy - r, cx + r, cy + r], start=-90,
                    end=-90 + sweep, fill=accent + (64,))
        layer = layer.crop((cx - r, cy - r, cx - r + fill_w, cy + r))
        img.paste(Image.alpha_composite(
            img.crop((cx - r, cy - r, cx - r + fill_w, cy + r))
            .convert("RGBA"), layer).convert("RGB"), (cx - r, cy - r))
        draw = ImageDraw.Draw(img, "RGBA")
    for width, col in ((16, (255, 255, 255, 210)), (9, accent + (255,))):
        draw.arc([cx - r, cy - r, cx + r, cy + r], start=-90,
                 end=-90 + sweep, fill=col, width=width)
    if progress > 0.45:
        ap = _ease((progress - 0.45) / 0.55)
        # arrow upar-daaein se circle ki taraf draw hota hai
        x0, y0 = cx + int(r * 1.9), cy - int(r * 1.55)
        x1 = int(x0 + (cx + r * 0.72 - x0) * ap)
        y1 = int(y0 + (cy - r * 0.72 - y0) * ap)
        draw.line([(x0, y0), (x1, y1)], fill=(255, 255, 255, 220), width=17)
        draw.line([(x0, y0), (x1, y1)], fill=accent + (255,), width=10)
        if ap > 0.85:
            ang = math.atan2(y1 - y0, x1 - x0)
            for da in (2.65, -2.65):
                draw.line([(x1, y1),
                           (x1 + 52 * math.cos(ang + da),
                            y1 + 52 * math.sin(ang + da))],
                          fill=accent + (255,), width=10)
    return img


def _transition_frame(prev_img, next_img, kind, p, seed=0):
    """Do visuals ke darmiyan heavy transition frame (p 0..1).
    Whip pan / morph dissolve / zoom blur / glitch / film burn /
    highlight — sab motion-blur trails ke saath."""
    w, h = prev_img.size
    if kind == "whip":
        canvas = Image.new("RGB", (w, h), (12, 12, 16))
        blur = 6 + int(26 * math.sin(math.pi * p))
        nxt = _h_streak(next_img, blur)
        prv = _h_streak(prev_img, blur)
        canvas.paste(nxt, (int((1 - p) * w * 0.92), 0))
        canvas.paste(prv, (int(-p * w * 0.92), 0))
        # motion-blur opacity trail: streaked copy ka halka blend
        canvas = Image.blend(canvas, _h_streak(canvas, 22),
                             0.45 * math.sin(math.pi * p))
        return _light_leak(canvas, 0.35 * math.sin(math.pi * p), corner=1)
    if kind == "zoomblur":
        prv = _zoom_blur(_center_scale(prev_img, 1 + 0.10 * p), p)
        nxt = _zoom_blur(_center_scale(next_img, 1.08 - 0.08 * p), 1 - p)
        return Image.blend(prv, nxt, _ease(p))
    if kind == "glitch":
        base = Image.blend(prev_img, next_img, 0.5 if 0.35 < p < 0.65
                           else _ease(p))
        return _glitch(base, seed=seed, strength=math.sin(math.pi * p))
    if kind == "filmburn":
        base = Image.blend(prev_img, next_img, _ease(p))
        return _film_burn(base, math.sin(math.pi * p) * 0.68)
    if kind == "highlight":
        base = Image.blend(_center_scale(prev_img, 1 + 0.02 * p),
                           _center_scale(next_img, 1.02 - 0.02 * p),
                           _ease(p))
        return _highlight_sweep(_light_leak(
            base, 0.4 * math.sin(math.pi * p), corner=seed), p, 0.5)
    # morph dissolve: crossfade + halki scale warp + blur darmiyan mein
    prv = _center_scale(prev_img, 1 + 0.045 * p)
    nxt = _center_scale(next_img, 1.045 - 0.045 * p)
    base = Image.blend(prv, nxt, _ease(p))
    if 0.25 < p < 0.75:
        base = Image.blend(base, base.filter(ImageFilter.GaussianBlur(4)),
                           0.55 * math.sin(math.pi * p))
    return base


def _paint_bucket(img, progress, accent):
    """Paint-bucket fill: rang bhara hua (saturated + accent tint)
    version lehriya kinare ke saath left se right bhar jata hai —
    shapes/text/map/chart sab par color fill reveal sweep."""
    if progress <= 0:
        return img
    from PIL import ImageEnhance
    t = min(1.0, progress)
    p = t * t * (3 - 2 * t)
    w, h = img.size
    enhanced = ImageEnhance.Color(img).enhance(1.55)
    if p >= 1:
        settle = max(0.0, 1 - (progress - 1) / 0.9)
        return Image.blend(img, enhanced, 0.88 * settle)
    enhanced = Image.blend(enhanced, Image.new("RGB", (w, h), accent), 0.14)
    edge = -140 + (w + 280) * p
    mask = Image.new("L", (w // 2, h // 2), 0)
    md = ImageDraw.Draw(mask)
    wave = [((edge + 46 * math.sin(y / 130.0)) / 2, y / 2)
            for y in range(0, h + 60, 60)]
    md.polygon([(0, 0)] + wave + [(0, h // 2)], fill=225)
    mask = mask.filter(ImageFilter.GaussianBlur(4)) \
        .resize((w, h), Image.BILINEAR)
    out = Image.composite(enhanced, img, mask)
    if p < 1:  # bharte kinare par paint drips
        draw = ImageDraw.Draw(out, "RGBA")
        rng = random.Random(7)
        for y in range(30, h - 30, 64):
            x = edge + 46 * math.sin(y / 130.0) + rng.randint(-14, 14)
            r = rng.randint(5, 11)
            draw.ellipse([x - r, y - r, x + r, y + r],
                         fill=tuple(accent) + (150,))
            draw.line([(x, y), (x, y + rng.randint(18, 42))],
                      fill=tuple(accent) + (120,), width=5)
    return out


def _perspective_coeffs(target, source):
    """PIL PERSPECTIVE coefficients: output corners -> source corners."""
    rows = []
    for (x, y), (X, Y) in zip(target, source):
        rows.append([x, y, 1, 0, 0, 0, -x * X, -y * X, X])
        rows.append([0, 0, 0, x, y, 1, -x * Y, -y * Y, Y])
    # Gaussian elimination (8 unknowns)
    n = 8
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[piv] = rows[piv], rows[col]
        div = rows[col][col] or 1e-9
        rows[col] = [v / div for v in rows[col]]
        for r in range(n):
            if r != col and rows[r][col]:
                factor = rows[r][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    return [rows[i][8] for i in range(n)]


def _parallax_3d(img, local, seg_len, seg_no, cache=None):
    """3D animation feel: background layer (dhundli, bari) aur
    foreground card (perspective tilt + shadow) alag raftaar se
    hiltay hain — parallax depth. Tilt segment mein in-out sway."""
    w, h = img.size
    p = max(0.0, min(1.0, local / max(0.1, seg_len)))
    sway = math.sin(math.pi * p)
    direction = 1 if seg_no % 2 == 0 else -1
    # background: zoomed + blurred + dark, ulta direction slow move
    # (half-res par — dhundla hi hai, farq nazar nahi aata)
    if cache is not None and "bg" in cache:
        bg = cache["bg"]
    else:
        bg = _center_scale(
            img.resize((w // 2, h // 2), Image.BILINEAR)
            .filter(ImageFilter.GaussianBlur(6)), 1.16) \
            .resize((w, h), Image.BILINEAR)
        bg = darken(bg, 70)
        if cache is not None:
            cache["bg"] = bg
    bg_canvas = Image.new("RGB", (w, h), (10, 10, 14))
    bg_canvas.paste(bg, (int(-26 * sway * direction), int(-10 * sway)))
    # foreground card: halka chhota, perspective tilt, drop shadow
    fg = img.convert("RGBA")
    inset = int(52 * sway) * direction
    lift = int(26 * sway)
    target = [(inset, lift), (inset // 3, h - lift),
              (w - inset // 3, h - lift), (w - inset, lift)]
    # card ko frame se halka andar rakho taake depth kinara nazar aaye
    margin = int(34 * sway)
    target = [(x + (margin if i in (0, 1) else -margin),
               y + (margin if i in (0, 3) else -margin))
              for i, (x, y) in enumerate(target)]
    source = [(0, 0), (0, h), (w, h), (w, 0)]
    coeffs = _perspective_coeffs(target, source)
    tilted = fg.transform((w, h), Image.PERSPECTIVE, coeffs,
                          Image.BILINEAR, fillcolor=(0, 0, 0, 0))
    shadow_key = f"shadow-{round(sway, 1)}"
    if cache is not None and shadow_key in cache:
        shadow = cache[shadow_key]
    else:
        alpha = tilted.split()[3].resize((w // 2, h // 2), Image.BILINEAR) \
            .point(lambda v: int(v * 0.55))
        shadow = Image.new("RGBA", (w // 2, h // 2), (0, 0, 0, 0))
        shadow.paste(Image.new("RGBA", (w // 2, h // 2), (0, 0, 0, 255)),
                     (11, 15), alpha)
        shadow = shadow.filter(ImageFilter.GaussianBlur(9)) \
            .resize((w, h), Image.BILINEAR)
        if cache is not None:
            cache[shadow_key] = shadow
    out = Image.alpha_composite(bg_canvas.convert("RGBA"), shadow)
    out = Image.alpha_composite(out, tilted)
    return out.convert("RGB")


def _segment_frame_times(segments, duration, transitions_on):
    """Frame timestamps: har segment ke pehle ~1s 10fps (kinetic
    build-in), baad mein 5fps (zoom/callout harkat), aur har cut ke
    gird transition window mein ghane frames."""
    times = set()
    for seg in segments:
        t = seg["start"]
        while t < seg["end"] - 0.02:
            times.add(round(t, 3))
            t += 1 / 10 if (t - seg["start"]) < 1.0 else 1 / 5
    if transitions_on:
        for seg in segments[1:]:
            b = seg["start"]
            times = {t for t in times if not (b - 0.21 < t < b + 0.21)}
            for dt in (-0.20, -0.133, -0.066, 0.0, 0.066, 0.133, 0.20):
                if 0 <= b + dt < duration:
                    times.add(round(b + dt, 3))
    times.add(round(max(0.0, duration - 0.05), 3))
    ordered = sorted(t for t in times if 0 <= t < duration)
    deduped = []
    for t in ordered:
        if not deduped or t - deduped[-1] >= 0.03:
            deduped.append(t)
    return deduped or [0.0]


def render_animated_scene(scene, index, total, topic, channel, color,
                          ref_image, preset, duration, audio, offset,
                          work_dir, motion=True, infographics=True,
                          use_nvenc=False, vfx=True, transitions=True,
                          log=None, global_start=0.0):
    """Ek scene ka animated clip — PACING: har jumla/line par visual
    change, koi visual 5.5s se lamba nahi (B-roll cut har 3-5s).
    HEAVY EDITING: whip pan / morph dissolve / zoom blur / glitch-RGB
    split / film burn / light leak / highlight sweep transitions,
    motion-blur opacity trails, speed-ramp zoom, kinetic text
    (word stagger / pop overshoot / tracking / blur-in / scale pop),
    callout circle+arrow draw-on. Toggles: motion/vfx/transitions
    band hon to wohi effects band, pacing phir bhi rehti hai.
    Voiceover slice aur total duration bilkul nahi badaltay."""
    frames_dir = work_dir / f"frames-{index:03d}"
    frames_dir.mkdir(parents=True, exist_ok=True)
    segments = _visual_segments(scene, duration, preset, index)
    heavy = bool(motion and vfx)
    if log:
        for n, seg in enumerate(segments):
            log(f"Visual segment scene {index + 1}.{n + 1}: "
                f"{global_start + seg['start']:.2f}-"
                f"{global_start + seg['end']:.2f}s "
                f"({seg['end'] - seg['start']:.2f}s) panel={seg['panel']} "
                f"query=\"{seg.get('visual_query', '')}\" "
                f"source={seg.get('picture_source', '') or 'scene'} "
                f"transition={seg['transition'] or 'scene-start'} "
                f"headline=\"{seg['headline'][:60]}\"")
        log(f"Scene {index + 1} pacing: {len(segments)} visuals, "
            f"max visual {max(s['end'] - s['start'] for s in segments):.2f}s "
            f"(limit {MAX_VISUAL_SECONDS}s).")

    def card(seg, progress, zoom_t):
        if scene.get("line_visuals"):
            seg_ref = seg.get("picture") or None
        else:
            seg_ref = ref_image
        return draw_scene_card(seg["scene"], index, total, topic, channel,
                               color, seg_ref, preset, reveal=1,
                               progress=progress, zoom_t=zoom_t)

    # transition ke liye har boundary ki dono taraf ki cards cache karo
    boundary_cards = {}
    if transitions and heavy and len(segments) > 1:
        for n in range(1, len(segments)):
            prev_seg, next_seg = segments[n - 1], segments[n]
            boundary_cards[n] = (
                card(prev_seg, 1.0, prev_seg["zoom_to"]),
                card(next_seg, _ease(0.18 / 1.35), next_seg["zoom_from"]))

    times = _segment_frame_times(segments, duration,
                                 bool(transitions and heavy))
    parallax_caches = {}
    concat_lines = []
    prev_raw = None
    for fi, t in enumerate(times):
        seg_no = max(i for i, s in enumerate(segments)
                     if s["start"] <= t + 1e-6)
        seg = segments[seg_no]
        local = t - seg["start"]
        seg_len = max(0.1, seg["end"] - seg["start"])
        # cut ke gird transition window?
        trans = None
        if transitions and heavy:
            for n in range(1, len(segments)):
                b = segments[n]["start"]
                if b - 0.21 < t < b + 0.21:
                    trans = (n, (t - (b - 0.20)) / 0.40)
                    break
        if trans:
            n, p = trans
            prev_card, next_card = boundary_cards[n]
            img = _transition_frame(prev_card, next_card,
                                    segments[n]["transition"],
                                    max(0.0, min(1.0, p)),
                                    seed=index * 31 + n)
            raw = next_card if p > 0.5 else prev_card
        else:
            progress = _ease(local / 1.35) if motion else (
                1.0 if not infographics else _ease(local / 1.8))
            # speed-ramp zoom: tez shuru, slow settle; har segment
            # naya crop (zoom/pan jump = picture change)
            ramp = _speed_ramp(local / seg_len) if motion else 1.0
            zoom_t = seg["zoom_from"] + \
                (seg["zoom_to"] - seg["zoom_from"]) * ramp
            img = card(seg, progress, zoom_t)
            raw = img
            if heavy:
                accent = STYLE_THEMES.get(
                    preset, STYLE_THEMES["general"])["accent"]
                # paint-bucket color fill reveal (build-in sweep),
                # phir rang halka settle ho jata hai
                if local < 2.1:
                    img = _paint_bucket(img, (local - 0.1) / 1.1, accent)
                # 3D parallax tilt card har teesray visual par
                if seg_no % 3 == 1 and preset not in ("whiteboard",):
                    img = _parallax_3d(
                        img, local, seg_len, seg_no,
                        cache=parallax_caches.setdefault(seg_no, {}))
                # scale-pop overshoot + blur-in + zoom blur (build-in)
                if local < 0.55:
                    img = _center_scale(img, _overshoot(local / 0.55))
                if local < 0.35:
                    img = Image.blend(
                        img, img.filter(ImageFilter.GaussianBlur(7)),
                        (1 - local / 0.35) * 0.75)
                    img = _zoom_blur(img, (1 - local / 0.35) * 0.6)
                # callout circle/arrow draw-on
                img = _callout(img, (local - 0.25) / 0.9, preset,
                               seg_no, color)
                # highlight sweep: build-in par + segment ke darmiyan
                img = _highlight_sweep(img, (local - 0.15) / 0.8, 0.30)
                mid = seg_len * 0.55
                img = _highlight_sweep(img, (local - mid) / 0.8, 0.22)
                # light leak: cut ke baad chamak, aglay cut se pehle glow
                leak = 0.45 * max(0.0, 1 - local / 0.7)
                remain = seg["end"] - t
                if seg_no < len(segments) - 1 and remain < 0.5:
                    leak = max(leak, 0.35 * (1 - remain / 0.5))
                img = _light_leak(img, leak, corner=seg_no + index)
                # impact headline par halki glitch/RGB split
                if local < 0.3 and re.search(
                        r"!|never|breaking|warning|shocker",
                        seg["headline"], re.I):
                    img = _glitch(img, seed=index * 17 + seg_no,
                                  strength=0.7 * (1 - local / 0.3))
                # motion-blur opacity trail (pichli frame ki ghost copy)
                if prev_raw is not None and local < 0.8:
                    from PIL import ImageChops
                    ghost = ImageChops.offset(prev_raw, -16, 0)
                    img = Image.blend(img, ghost,
                                      0.20 * (1 - local / 0.8))
        prev_raw = raw
        fpath = frames_dir / f"f{fi:04d}.jpg"
        img.save(fpath, quality=86)
        frame_dur = (times[fi + 1] - t) if fi + 1 < len(times) \
            else max(0.1, duration - t)
        concat_lines.append(f"file '{fpath.name}'\nduration {frame_dur:.3f}\n")
    concat_lines.append(f"file 'f{len(times) - 1:04d}.jpg'\n")
    list_path = frames_dir / "frames.txt"
    list_path.write_text("".join(concat_lines), encoding="utf-8")
    clip = work_dir / f"sceneclip-{index:03d}.mp4"
    encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19"] if use_nvenc \
        else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "19"]
    cmd = [FFMPEG, "-y", "-v", "error",
           "-f", "concat", "-safe", "0", "-i", list_path.name,
           "-ss", f"{offset:.2f}", "-i", str(audio),
           "-vf", "fps=30,format=yuv420p", *encoder,
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
           "-t", f"{duration:.2f}", "-r", "30", str(clip)]
    try:
        run(cmd, cwd=frames_dir)
    except RuntimeError:
        if not use_nvenc:
            raise
        cmd[cmd.index("h264_nvenc")] = "libx264"
        cmd[cmd.index("p4")] = "ultrafast"
        cmd[cmd.index("-cq")] = "-crf"
        run(cmd, cwd=frames_dir)
    return clip


def _draw_sting(topic, channel, preset, kind="intro"):
    """Logo/avatar sting intro, subscribe end card, chapter title card."""
    W, H = 1920, 1080
    theme = STYLE_THEMES.get(preset, STYLE_THEMES["general"])
    accent = theme["accent"]
    raw = _load_panel(_choose_panel({"narration": topic}, preset, 0))
    img = darken(cover_crop(raw, W, H), 120) if raw is not None else \
        gradient_image(W, H, accent, variant=1)
    draw = ImageDraw.Draw(img, "RGBA")
    avatar = BASE_DIR / "assets" / "avatar.png"
    if avatar.exists() and kind in ("intro", "end"):
        try:
            av = Image.open(avatar).convert("RGBA").resize((300, 300), Image.LANCZOS)
            mask = Image.new("L", (300, 300), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, 300, 300], fill=255)
            img.paste(av, ((W - 300) // 2, 150), mask)
            draw = ImageDraw.Draw(img, "RGBA")
            draw.ellipse([(W - 300) // 2, 150, (W + 300) // 2, 450],
                         outline=accent + (255,), width=8)
        except Exception:
            pass
    if kind == "intro":
        title = _display_channel(channel) or BRAND
        sub = _shorten_phrase(topic, max_words=10)
    elif kind == "end":
        title = "Subscribe for More"
        sub = "Like  ·  Share  ·  Comment your thoughts below"
    else:
        title = _shorten_phrase(topic, max_words=9)
        sub = theme["kicker"]
    tf, tlines = _fit_font(draw, title, 1500, 260, theme["font"], 96, min_size=54)
    y = 520 if kind in ("intro", "end") else 430
    for line in tlines[:2]:
        draw.text(((W - draw.textlength(line, font=tf)) / 2, y), line,
                  font=tf, fill=(255, 255, 255), stroke_width=2,
                  stroke_fill=(0, 0, 0))
        y += int(tf.size * 1.16)
    draw.rectangle([W // 2 - 90, y + 14, W // 2 + 90, y + 26],
                   fill=accent + (255,))
    sf = font_style(46, "sans", bold=False)
    draw.text(((W - draw.textlength(sub, font=sf)) / 2, y + 52), sub,
              font=sf, fill=(240, 242, 248))
    if kind == "end":
        # subscribe button graphic
        bw, bh = 520, 110
        bx, by = (W - bw) // 2, y + 150
        draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=55,
                               fill=(220, 30, 40, 255))
        bf = font_style(54, "condensed")
        draw.text(((W - draw.textlength("SUBSCRIBE", font=bf)) / 2, by + 26),
                  "SUBSCRIBE", font=bf, fill=(255, 255, 255))
    return img

def _generate_inner(config, log=print):
    """
    config keys: topic, niche, preset(general/bible/warning/politics),
    language(en/es/de), voice(male/female),
    minutes, script(optional), channel, color(hex), burn_captions(bool),
    use_nvenc(bool), ref_images(list of paths), demo(bool),
    thumb_text(optional 3-5 words thumbnail hook)
    Returns dict with output paths.
    """
    load_env()
    if not ffmpeg_available():
        raise RuntimeError(FFMPEG_MISSING_MSG)
    topic = (config.get("topic") or config.get("title") or "").strip()
    if not topic:
        script_text = (config.get("script") or "").strip()
        if script_text:
            first = re.split(r"(?<=[.!?\n])\s", script_text)[0].strip()
            topic = first[:80] or "Untitled Video"
        elif config.get("voiceover_file"):
            topic = Path(config["voiceover_file"]).stem.replace("-", " ")\
                .replace("_", " ").title() or "Untitled Video"
        else:
            raise ValueError("Script ya voiceover dein, ya video ka title likhein.")
    if len(topic) > 200:
        raise ValueError("Topic bohat lamba hai (max 200 characters).")
    niche = (config.get("niche") or "").strip()
    language = str(config.get("language", "en")).lower()
    if language not in ("en", "es", "de"):
        raise ValueError("Language sirf en (English), es (Spanish) ya de (German) ho sakti hai.")
    gender = str(config.get("voice", "male")).lower()
    if gender not in ("male", "female"):
        raise ValueError("Voice sirf male ya female ho sakti hai.")
    preset = normalize_preset(config.get("preset", "auto"))
    custom_profile = None
    if preset.startswith("custom:"):
        custom_profile = load_custom_style(preset[7:])
        if not custom_profile:
            raise ValueError("Ye custom style nahi mila. Advanced mein "
                             "sample video se style dobara seekhein.")
        preset = "general"
    try:
        minutes = float(config.get("minutes", 10))
    except (TypeError, ValueError):
        raise ValueError("Length number honi chahiye (masalan 8, 10, 15, 20 ya 25).")
    if not 1 <= minutes <= 60:
        raise ValueError("Length 1 se 60 minute ke darmiyan rakhein.")
    if len(config.get("script") or "") > 200000:
        raise ValueError("Script bohat lambi hai (max 200,000 characters).")
    channel = _display_channel(config.get("channel"))
    color = hex_to_rgb(config.get("color", "#7c3aed"))
    if custom_profile and custom_profile.get("accent"):
        color = hex_to_rgb(custom_profile["accent"])
    demo = bool(config.get("demo"))

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = BASE_DIR / "outputs" / slugify(channel or "videos", "videos") / f"{slugify(topic)}-{stamp}"
    work_dir = out_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Per-job log file: har job ki poori detail output folder mein save hoti hai
    _log_file = open(out_dir / "job.log", "a", encoding="utf-8")
    _outer_log = log

    def log(msg):  # noqa: F811 - tee to UI + job.log
        _outer_log(msg)
        _log_file.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
        _log_file.flush()

    log(f"{BRAND} — naya job start")
    preset_label = (f"Mera Style: {custom_profile['name']}"
                    if custom_profile else PRESETS[preset]['label'])
    log(f"Topic: {topic} | Channel: {channel} | Language: {language} | "
        f"Voice: {gender} | Target: {minutes} min | Preset: {preset_label}")
    if custom_profile:
        log(f"Sample style apply ho raha hai: scene "
            f"{custom_profile.get('scene_seconds')}s, accent "
            f"{custom_profile.get('accent')}, captions "
            f"{(custom_profile.get('caption') or {}).get('position')}, "
            f"transition {custom_profile.get('transition')}.")
    if preset == "politics":
        log("⚠️ FACT-CHECK: Politics video publish karne se pehle har number/date verified source se check karein.")
    log(f"Project folder: {out_dir}")

    # 1) Script / scenes
    user_script = (config.get("script") or "").strip()
    if preset == "auto":
        preset = suggest_style(user_script, topic)
        log(f"Auto style: script samajh kar '{PRESETS[preset]['label']}' "
            "style choose kiya gaya.")
        if preset == "politics":
            log("⚠️ FACT-CHECK: Politics video publish karne se pehle har "
                "number/date verified source se check karein.")
    if demo:
        scenes = builtin_scenes(topic, niche, language, 3, preset)[:5]
        for s in scenes:  # keep demo short (~35-45s total)
            s["narration"] = " ".join(s["narration"].split()[:18])
        scenes = enrich_scenes(scenes, preset, topic)
        log(f"Demo mode: 5 short scenes ({PRESETS[preset]['label']} preset).")
    elif config.get("voiceover_file") and not user_script:
        scenes = enrich_scenes(
            builtin_scenes(topic, niche, language, minutes, preset), preset, topic)
        log("Script nahi mili — title se scene structure bana liya hai, "
            "voiceover aap ki audio chalegi.")
    elif user_script:
        scenes = llm_scene_plan(user_script, topic, niche, language,
                                minutes, log, preset)
        if scenes:
            scenes = enrich_scenes(scenes, preset, topic)
            log(f"AI brain ne aap ki script ka scene plan banaya — "
                f"{len(scenes)} scenes.")
        else:
            scenes = enrich_scenes(
                scenes_from_user_script(user_script, topic, preset),
                preset, topic)
            log(f"Aap ki apni script use ho rahi hai — {len(scenes)} scenes.")
    else:
        scenes = llm_scenes(topic, niche, language, minutes, log, preset)
        if scenes:
            scenes = enrich_scenes(scenes, preset, topic)
            log(f"AI script tayyar — {len(scenes)} scenes.")
        else:
            scenes = enrich_scenes(
                builtin_scenes(topic, niche, language, minutes, preset), preset, topic)
            log(f"Built-in basic script mode — {len(scenes)} scenes. "
                "(Behtar script ke liye README dekhein: free Gemini/Groq key ya apni script paste karein.)")

    (out_dir / "script.txt").write_text(
        f"{topic}\n{'=' * len(topic)}\n\n" +
        "\n\n".join(f"[{i + 1}] {s['title']}\n{s['narration']}" for i, s in enumerate(scenes)),
        encoding="utf-8")
    (out_dir / "scenes.json").write_text(
        json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    if custom_profile and scenes:
        # sample wali pacing: narration ko scene_seconds ke hisaab se
        # dobara chunk karo (~145 alfaaz/minute)
        target_words = max(12, int(float(
            custom_profile.get("scene_seconds") or 8) * 2.4))
        sentences = []
        for sc in scenes:
            sentences.extend(_split_sentences(sc.get("narration", "")))
        chunks, current = [], []
        for sent in sentences:
            if current and len(" ".join(current).split()) + \
                    len(sent.split()) > target_words:
                chunks.append(" ".join(current)); current = []
            current.append(sent)
        if current:
            chunks.append(" ".join(current))
        if chunks:
            scenes = enrich_scenes(
                [{"title": "", "headline": "", "narration": c}
                 for c in chunks], preset, topic)
            log(f"Sample pacing: {len(scenes)} scenes, har scene takreeban "
                f"{custom_profile.get('scene_seconds')} second.")

    # 2) Har scene ki asal picture: reference > Pexels > AI > panel
    ref_images = [Path(p) for p in config.get("ref_images", []) if Path(p).exists()]
    picture_source = str(config.get("picture_source") or "auto").lower()
    if demo and picture_source == "auto":
        picture_source = "panels"  # demo tez rakho, network par na ruko
    scenes = plan_line_visuals(scenes, preset, topic, log)
    scenes = acquire_line_pictures(scenes, preset, picture_source,
                                   work_dir, log, ref_images)
    # scenes.json picture paths ke saath refresh
    (out_dir / "scenes.json").write_text(
        json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3) Voiceover: team ki apni audio ho to wohi, warna TTS
    voiceover_file = config.get("voiceover_file")
    scene_offsets = [0.0] * len(scenes)
    if voiceover_file and Path(voiceover_file).exists() and not demo:
        log("Aap ki voiceover audio use ho rahi hai…")
        normalized = work_dir / "voiceover-normalized.wav"
        try:
            run([FFMPEG, "-y", "-v", "error", "-i", str(voiceover_file),
                 "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100",
                 "-ac", "2", str(normalized)])
            audio_file = normalized
        except Exception as exc:
            log(f"Loudness normalize nahi hua ({exc}); asal audio use hogi.")
            audio_file = Path(voiceover_file)
        total_audio = probe_duration(audio_file)
        if total_audio <= 0:
            raise ValueError("Voiceover audio parhi nahi ja saki. "
                             "mp3/wav/m4a file dobara select karein.")
        # scene timings: audio duration script ke alfaaz ke tanasub se
        weights = [max(1, len(s["narration"].split())) for s in scenes]
        durations, clock = [], 0.0
        for w in weights:
            dur = total_audio * w / sum(weights)
            durations.append(dur); scene_offsets[len(durations) - 1] = clock
            clock += dur
        audio_paths = [audio_file] * len(scenes)
        used_tts = False
        log(f"Voiceover duration {total_audio / 60:.1f} minute — "
            f"{len(scenes)} scenes usi hisaab se set ho gaye.")
    else:
        log("Voiceover ban raha hai…")
        audio_paths, durations, used_tts = make_voice(
            [s["narration"] for s in scenes], language, gender, work_dir, log)
    total = sum(durations)
    vo_label = "uploaded" if (voiceover_file and not demo) else \
        ("tayyar" if used_tts else "silent fallback")
    log(f"Voiceover {vo_label} — total duration {total / 60:.1f} minutes.")

    # 4) Scene cards. Politics: har scene 3 reveal sub-frames mein
    # (headline -> photo -> infographic), reference wali build-in pacing.
    # 4) Animated scene frames: kinetic headline + infographic animation
    # frame sequences, transitions aur SFX events ke saath.
    motion = bool(config.get("motion_graphics", True))
    infographics = bool(config.get("infographics", True))
    sfx_on = bool(config.get("sfx", True))
    vfx_on = bool(config.get("vfx", True))
    transitions_on = bool(config.get("transitions", True))
    for scene in scenes:
        scene["vfx"] = vfx_on
    transition_styles = {
        "politics": ["slideleft", "zoomin", "fadewhite", "dissolve",
                     "smoothleft", "wipeleft"],
        "bible": ["dissolve", "fadewhite", "circleopen", "fade",
                  "zoomin", "dissolve"],
        "warning": ["fadewhite", "slideleft", "dissolve", "zoomin",
                    "wipeleft", "fade"],
        "documentary": ["dissolve", "zoomin", "smoothright", "circleopen",
                        "fadewhite", "slideleft"],
        "finance": ["slideleft", "wipeleft", "zoomin", "slideright",
                    "fadewhite", "dissolve"],
        "health": ["fade", "dissolve", "zoomin", "smoothleft",
                   "fadewhite", "circleopen"],
        "story": ["dissolve", "circleopen", "fadewhite", "smoothright",
                  "zoomin", "fade"],
    }.get(preset, ["slideleft", "zoomin", "dissolve", "fadewhite",
                   "smoothleft", "wipeleft"])
    if custom_profile and custom_profile.get("transition"):
        transition_styles = [custom_profile["transition"], "fade",
                             custom_profile["transition"], "dissolve"]
    items = []  # dict(image, audio, duration, offset, transition, sfx)
    silence = work_dir / "silence.wav"
    run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
         "-i", "anullsrc=r=44100:cl=stereo", "-t", "4", str(silence)])
    caption_offsets = []
    timeline = 0.0
    if config.get("intro_sting", True) and not demo:
        path = work_dir / "sting-intro.jpg"
        _draw_sting(topic, channel, preset, "intro").save(path, quality=88)
        items.append({"image": path, "audio": silence, "duration": 1.5,
                      "offset": 0.0, "transition": ("fade", 0.45),
                      "sfx": "riser"})
        log(f"Visual segment intro-sting: {timeline:.2f}-"
            f"{timeline + 1.5:.2f}s (1.50s)")
        timeline += 1.5
    for i, scene in enumerate(scenes):
        if (config.get("chapter_cards", True) and len(scenes) >= 12
                and i > 0 and i % 8 == 0):
            path = work_dir / f"chapter-{i:03d}.jpg"
            _draw_sting(scene["headline"], channel, preset,
                        "chapter").save(path, quality=88)
            items.append({"image": path, "audio": silence, "duration": 1.2,
                          "offset": 0.0, "transition": ("fade", 0.4),
                          "sfx": "pop"})
            log(f"Visual segment chapter-card: {timeline:.2f}-"
                f"{timeline + 1.2:.2f}s (1.20s)")
            timeline += 1.2
        caption_offsets.append(timeline)
        ref = scene.get("picture") or None
        transition = (transition_styles[i % len(transition_styles)], 0.5) \
            if (i < len(scenes) - 1 or config.get("end_card", True)) else None
        extra = transition[1] if transition else 0.0
        clip = render_animated_scene(
            scene, i, len(scenes), topic, channel, color, ref, preset,
            durations[i] + extra, audio_paths[i], scene_offsets[i],
            work_dir, motion=motion, infographics=infographics,
            use_nvenc=bool(config.get("use_nvenc")), vfx=vfx_on,
            transitions=transitions_on, log=log, global_start=timeline)
        sfx_name = None
        if sfx_on and i > 0:
            impact = bool(re.search(r"!|never|breaking|shocker|warning",
                                    scene["headline"], re.I))
            sfx_name = "boom" if impact else "whoosh"
        items.append({"image": clip, "audio": audio_paths[i],
                      "duration": durations[i],
                      "offset": scene_offsets[i],
                      "transition": transition, "sfx": sfx_name,
                      "at": timeline})
        timeline += durations[i]
        log(f"Scene {i + 1}/{len(scenes)} animated clip tayyar "
            f"(motion + infographic).")
    if config.get("end_card", True) and not demo:
        path = work_dir / "sting-end.jpg"
        _draw_sting(topic, channel, preset, "end").save(path, quality=88)
        items.append({"image": path, "audio": silence, "duration": 2.5,
                      "offset": 0.0, "transition": None, "sfx": "ding",
                      "at": timeline})
        log(f"Visual segment end-card: {timeline:.2f}-"
            f"{timeline + 2.5:.2f}s (2.50s)")
        timeline += 2.5
    scene_images = [it["image"] for it in items]
    render_audio = [it["audio"] for it in items]
    render_durations = [it["duration"] for it in items]
    render_offsets = [it["offset"] for it in items]
    render_transitions = [it["transition"] for it in items[:-1]] \
        if transitions_on else []
    if not transitions_on:
        render_transitions = []
    else:
        render_transitions = [t or ("fade", 0.3) for t in render_transitions]
    sfx_events = [(it.get("at", 0.0), it["sfx"]) for it in items
                  if it.get("sfx")] if sfx_on else []
    log(f"{len(scene_images)} animated scene frames (motion graphics / infographics) tayyar.")

    # 5) Captions + thumbnails
    srt_path = write_srt(scenes, durations, out_dir / "captions.srt", offsets=caption_offsets)
    # karaoke ASS burn ke liye; SRT alag file hamesha milti hai
    ass_path = write_ass(scenes, durations, work_dir / "captions.ass",
                         offsets=caption_offsets,
                         caption_style=(custom_profile or {}).get("caption"))
    shutil.copyfile(srt_path, work_dir / "captions.srt")
    watermark = (BASE_DIR / "assets" / "avatar.png") \
        if config.get("avatar_watermark") else None
    thumb_text = " ".join(str(config.get("thumb_text") or "").split())[:60]
    best_picture = next((sc.get("picture") for sc in scenes
                         if sc.get("picture")), None)
    thumbs = make_thumbnails(topic, channel, color, best_picture, out_dir,
                             watermark=watermark, preset=preset,
                             thumb_text=thumb_text)
    extras = write_preset_extras(out_dir, preset, topic, channel, scenes, durations)
    if extras:
        log("Preset extra files tayyar: " + ", ".join(Path(v).name for v in extras.values()))
    log("Captions (SRT) aur 3 thumbnails tayyar.")

    # 6) Render
    log("HD video render ho rahi hai (1920x1080)… lambi video mein waqt lagega.")
    video_path = out_dir / "video.mp4"
    # Politics preset mein burned captions default OFF (reference style:
    # sirf headlines/labels); SRT phir bhi banti hai. Toggle se on ho sakta hai.
    burn = config.get("burn_captions", preset != "politics")
    render_video(scene_images, render_audio, render_durations, work_dir,
                 video_path, bool(burn), ass_path,
                 bool(config.get("use_nvenc")), log,
                 caption_style=CAPTION_STYLES.get(preset, CAPTION_STYLES['general']),
                 audio_offsets=render_offsets,
                 background_music=bool(config.get("background_music")),
                 zoom=False,
                 transitions=render_transitions,
                 sfx_events=sfx_events,
                 sfx_volume=float(config.get("sfx_volume", 0.35)),
                 vfx=vfx_on, preset=preset,
                 grade_override=(custom_profile or {}).get("grade"))

    result = {
        "out_dir": str(out_dir),
        "video": str(video_path),
        "thumbnails": [str(p) for p in thumbs],
        "srt": str(srt_path),
        "script": str(out_dir / "script.txt"),
        "duration_seconds": round(probe_duration(video_path), 1),
        "scenes": len(scenes),
        "voiceover": "uploaded" if (voiceover_file and not demo) else
                     ("edge-tts" if used_tts else "silent-fallback"),
        "preset": preset,
        "extras": extras,
    }
    (out_dir / "project.json").write_text(json.dumps({
        "brand": BRAND, "topic": topic, "niche": niche, "channel": channel,
        "language": language, "voice": gender, "target_minutes": minutes, "preset": preset,
        "burn_captions": bool(config.get("burn_captions", preset != "politics")),
        "use_nvenc": bool(config.get("use_nvenc")),
        "reference_images": len(ref_images), "result": result,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"Done! Video: {video_path} ({result['duration_seconds']}s)")
    _log_file.close()
    return result


FRIENDLY_ERROR_MSG = ("Video banane mein masla aa gaya hai. Ek dafa dobara "
                      "try karein. Agar phir bhi na bane to output folder "
                      "ki job.log file Muse ko bhej dein, wahin se fix "
                      "bata dunga.")

def generate(config, log=print):
    """User ko raw Python error kabhi na dikhao: detail job.log mein,
    screen par saaf Roman Urdu message. Roman Urdu wale ValueError /
    FFmpeg message jaisay hain waisay hi jate hain."""
    outputs = BASE_DIR / "outputs"
    before = set(outputs.glob("*/*/job.log")) if outputs.exists() else set()
    try:
        return _generate_inner(config, log)
    except (ValueError, RuntimeError) as exc:
        if str(exc) == FFMPEG_MISSING_MSG or isinstance(exc, ValueError):
            raise
        _log_error_detail(before, exc)
        raise RuntimeError(FRIENDLY_ERROR_MSG) from exc
    except Exception as exc:
        _log_error_detail(before, exc)
        raise RuntimeError(FRIENDLY_ERROR_MSG) from exc

def _log_error_detail(before, exc):
    try:
        outputs = BASE_DIR / "outputs"
        logs = sorted(outputs.glob("*/*/job.log"),
                      key=lambda p: p.stat().st_mtime) if outputs.exists() else []
        new_logs = [p for p in logs if p not in before]
        target = new_logs[-1] if new_logs else None
        detail = traceback.format_exc()
        if target:
            with target.open("a", encoding="utf-8") as fh:
                fh.write(f"\nERROR DETAIL (developer ke liye):\n{detail}\n")
        else:
            (BASE_DIR / "job-errors.log").write_text(detail, encoding="utf-8")
    except Exception:
        pass
