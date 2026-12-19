#!/usr/bin/env python3
"""
Abid Grow More CineForge — HD Video Maker (v2.0)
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
import json
import math
import os
import re
import shutil
import subprocess
import textwrap
import time
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE_DIR = Path(__file__).resolve().parent
BRAND = "Abid Grow More CineForge"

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
                  ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                   "/usr/share/fonts/truetype/noto/NotoSans-CondensedBold.ttf"]),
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
    if preset != "general":
        return preset_scenes(topic, niche, language, target_minutes, preset)
    t = TEMPLATES.get(language, TEMPLATES["en"])
    niche = niche or "this field"
    total_words = int(target_minutes * WORDS_PER_MINUTE.get(language, 145))
    scene_words = 75  # ~30 seconds of narration per scene
    count = max(4, min(60, round(total_words / scene_words)))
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
    "general": {"label": "General (v1 style)"},
    "bible": {"label": "Bible / Faith Teaching"},
    "warning": {"label": "Warning Listicle"},
    "politics": {"label": "US Politics Explainer"},
}
PRESET_ALIASES = {"faith": "bible", "bible-faith": "bible", "listicle": "warning",
                  "us-politics": "politics", "news": "politics", "": "general"}

def normalize_preset(value):
    v = str(value or "general").strip().lower().replace("_", "-").replace(" ", "-")
    v = PRESET_ALIASES.get(v, v)
    if v not in PRESETS:
        raise ValueError("Preset sirf general, bible, warning ya politics ho sakta hai.")
    return v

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
    topic = topic or ""
    votes = re.findall(r"\d+\s*[-–]\s*\d+", topic)
    rest = re.findall(r"\$?\d[\d,]*\.?\d*\s*(?:[BMK]|billion|million)?", topic, re.I)
    return votes + [r for r in rest if r.strip() not in
                    {v.replace(" ", "") for v in votes} and
                    all(r.strip() not in v.replace(" ", "").split("-") for v in votes)]

def _topic_count(topic, default=7):
    m = re.match(r"\s*(\d{1,2})\b", topic or "")
    return int(m.group(1)) if m else default

def preset_scenes(topic, niche, language, target_minutes, preset):
    tpl = PRESET_TEMPLATES[preset].get(language, PRESET_TEMPLATES[preset]["en"])
    total_words = int(target_minutes * WORDS_PER_MINUTE.get(language, 145))
    count = max(5, min(60, round(total_words / 75)))
    numbers = _topic_numbers(topic)
    number = numbers[0].strip() if numbers else "[NUMBER — FACT CHECK KAREIN]"
    fmt = {"topic": topic, "niche": niche or "", "number": number,
           "count": _topic_count(topic)}
    scenes = []
    for i in range(count):
        n = max(1, i)  # scene 2 = Principle/Warning 1, scene 3 = 2, ...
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
        scene = {"title": title.format(**f), "headline": title.format(**f),
                 "narration": text.format(**f), "bullets": list(tpl["bullets"]),
                 "preset": preset}
        if preset in ("bible", "warning"):
            scene["reference"] = SCRIPTURE_PLACEHOLDERS[i % len(SCRIPTURE_PLACEHOLDERS)]
            scene["kicker"] = "BIBLICAL WARNING — VERSE CHECK" if preset == "warning" else "TODAY'S PROMISE"
        if preset == "politics":
            scene["kicker"] = "US POLITICS EXPLAINED"
            scene["big_number"] = number
            scene["data_type"] = ["big_number", "vote_bars", "timeline", "seat_dots"][i % 4]
            scene["source"] = "Source: [apna verified source yahan likhein]"
        scenes.append(scene)
    return scenes

def enrich_scenes(scenes, preset, topic):
    """User/LLM script ko bhi preset ki shakal dein (headline/reference/data)."""
    if preset == "general":
        return scenes
    numbers = _topic_numbers(topic)
    number = numbers[0].strip() if numbers else "[NUMBER — FACT CHECK KAREIN]"
    for i, s in enumerate(scenes):
        s.setdefault("headline", s.get("title", topic))
        s["preset"] = preset
        if preset in ("bible", "warning"):
            s.setdefault("reference", SCRIPTURE_PLACEHOLDERS[i % len(SCRIPTURE_PLACEHOLDERS)])
            s.setdefault("kicker", "BIBLICAL WARNING — VERSE CHECK" if preset == "warning" else "TODAY'S PROMISE")
        if preset == "politics":
            s.setdefault("kicker", "US POLITICS EXPLAINED")
            s.setdefault("big_number", number)
            s.setdefault("data_type", ["big_number", "vote_bars", "timeline", "seat_dots"][i % 4])
            s.setdefault("source", "Source: [apna verified source yahan likhein]")
    return scenes

def preset_llm_instruction(preset):
    return {
        "bible": "Style: calm Bible/faith teaching. Hook question, numbered principles/habits, include a scripture reference placeholder in each scene title area, closing encouragement + subscribe CTA. Chapters-friendly scene titles.",
        "warning": "Style: solemn numbered-warning listicle. 'N DANGEROUS things' hook, scripture anchor, numbered warnings, closing prayer/share CTA.",
        "politics": "Style: US politics numbers explainer. Number-led hook, timeline rewind, vote/seat math, what-next paths, open question comment prompt. ONLY use facts/numbers given in the topic; mark anything uncertain as [FACT CHECK].",
    }.get(preset, "")


def scenes_from_user_script(script, topic):
    paras = [p.strip() for p in re.split(r"\n\s*\n", script) if p.strip()]
    if len(paras) == 1 and len(script.split()) > 90:  # split into ~75-word scenes
        words = script.split()
        paras = [" ".join(words[i:i + 75]) for i in range(0, len(words), 75)]
    scenes = []
    for i, p in enumerate(paras):
        first = re.split(r"[.!?]", p)[0].strip()
        title = (first[:60] + "…") if len(first) > 60 else (first or f"Part {i + 1}")
        scenes.append({"title": title, "narration": p, "bullets": []})
    return scenes or builtin_scenes(topic, "", "en", 8)


def _http_json(url, payload, headers, timeout=90):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def llm_scenes(topic, niche, language, target_minutes, log, preset="general"):
    """Optional free-tier LLM script using the user's OWN key from .env."""
    load_env()
    lang_name = {"en": "English", "es": "Spanish", "de": "German"}.get(language, "English")
    count = max(4, min(50, round(target_minutes * 2)))
    prompt = (
        f"Write a YouTube video script in {lang_name} about: {topic}. "
        f"Niche: {niche or 'general'}. Target length {target_minutes} minutes. "
        f"Return ONLY valid JSON: a list of exactly {count} scenes, each "
        '{"title": "short scene title", "narration": "70-85 words spoken text", '
        '"bullets": ["3 short on-screen bullets"]}. '
        "First scene is a strong hook, last scene is a call to action. No markdown. "
        + preset_llm_instruction(preset)
    )
    text = None
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    try:
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
            log(f"Script: Gemini free tier ({model}) use ho raha hai…")
            data = _http_json(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"contents": [{"parts": [{"text": prompt}]}]},
                {"x-goog-api-key": gemini_key})
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        elif groq_key:
            model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
            log(f"Script: Groq free tier ({model}) use ho raha hai…")
            data = _http_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": model, "messages": [{"role": "user", "content": prompt}],
                 "temperature": 0.7},
                {"Authorization": f"Bearer {groq_key}"})
            text = data["choices"][0]["message"]["content"]
    except Exception as exc:  # quota / network / bad key -> honest fallback
        log(f"LLM script fail ({exc}). Built-in basic mode use ho raha hai.")
        return None
    if not text:
        return None
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        log("LLM response parse nahi hua. Built-in basic mode use ho raha hai.")
        return None
    try:
        scenes = json.loads(match.group(0))
        scenes = [s for s in scenes if s.get("narration")]
        for s in scenes:
            s.setdefault("title", topic)
            s.setdefault("bullets", [])
        return scenes or None
    except Exception:
        return None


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
    img = img.convert("RGB")
    scale = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * scale), math.ceil(img.height * scale)),
                     Image.LANCZOS)
    x = (img.width - w) // 2
    y = (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def darken(img, alpha=120):
    overlay = Image.new("RGB", img.size, (0, 0, 0))
    return Image.blend(img, overlay, alpha / 255)


def draw_scene_card(scene, index, total, topic, channel, color, ref_image=None, preset="general"):
    """1920x1080 scene card. Preset ke hisaab se layout badalta hai."""
    if preset == "bible":
        return _draw_bible_scene(scene, index, total, topic, channel, ref_image)
    if preset == "warning":
        return _draw_warning_scene(scene, index, total, topic, channel, ref_image)
    if preset == "politics":
        return _draw_politics_scene(scene, index, total, topic, channel, ref_image)
    W, H = 1920, 1080
    if ref_image:
        img = darken(cover_crop(Image.open(ref_image), W, H), 105)
    else:
        img = gradient_image(W, H, color, variant=index)
    draw = ImageDraw.Draw(img, "RGBA")

    # Top bar: channel + scene counter
    draw.rectangle([0, 0, W, 86], fill=(0, 0, 0, 120))
    draw.rectangle([0, 86, W, 92], fill=color + (255,))
    draw.text((56, 24), (channel or BRAND).upper()[:48], font=font(34), fill=(255, 255, 255))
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

def _draw_bible_scene(scene, index, total, topic, channel, ref_image=None):
    W, H = 1920, 1080
    img = _parchment(W, H)
    draw = ImageDraw.Draw(img, "RGBA")
    navy, red, brown = (24, 42, 92), (196, 30, 42), (110, 82, 48)
    # left: illustrated panel
    panel = _illustrated_panel(820, 820, variant=index, ref_image=ref_image)
    _paste_rounded(img, panel, (64, 96, 884, 916), radius=40)
    draw = ImageDraw.Draw(img, "RGBA")
    # right: kicker + huge handwritten headline
    x = 960
    draw.text((x, 110), (scene.get("kicker") or "TODAY'S PROMISE")[:44],
              font=font_style(34, "sans"), fill=red)
    draw.rectangle([x, 162, x + 180, 172], fill=red + (255,))
    headline = scene.get("headline") or scene.get("title") or topic
    fnt, lines = _fit_font(draw, headline, 880, 470, "hand", 118)
    y = 205
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=navy)
        y += int(fnt.size * 1.18)
    # scripture reference pill
    ref = scene.get("reference") or ""
    if ref:
        rf = font_style(46, "serif")
        rw = draw.textlength(ref, font=rf) + 64
        draw.rounded_rectangle([x, y + 26, x + rw, y + 118], radius=46,
                               fill=(255, 252, 240, 235), outline=brown + (255,), width=3)
        draw.text((x + 32, y + 42), ref, font=rf, fill=brown)
        y += 150
    bullets = [b for b in scene.get("bullets", []) if b][:3]
    y += 18
    for b in bullets:
        draw.ellipse([x + 4, y + 14, x + 24, y + 34], fill=red + (255,))
        draw.text((x + 44, y), str(b)[:52], font=font_style(42, "sans", bold=False), fill=(52, 44, 34))
        y += 60
    # channel + counter top-right, small caption line bottom
    meta = f"{(channel or BRAND)[:30]}   {index + 1:02d}/{total:02d}"
    draw.text((W - 64 - draw.textlength(meta, font=font_style(30, "sans")), 36),
              meta, font=font_style(30, "sans"), fill=brown)
    cap = _caption_line(scene)
    draw.rectangle([0, H - 92, W, H], fill=(60, 44, 24, 215))
    cf, clines = _fit_font(draw, cap, 1760, 64, "hand", 40, min_size=28)
    if clines:
        draw.text((72, H - 74), clines[0], font=cf, fill=(255, 246, 224))
    _progress(draw, W, H, index, total, red)
    return img

def _draw_warning_scene(scene, index, total, topic, channel, ref_image=None):
    W, H = 1920, 1080
    img = _parchment(W, H, base=(238, 228, 205), edge=(205, 188, 152))
    draw = ImageDraw.Draw(img, "RGBA")
    ink, red = (52, 42, 34), (196, 30, 42)
    # left: kicker, big text, bullets
    x = 92
    kicker = (scene.get("kicker") or "BIBLICAL WARNING")[:38]
    kf = font_style(34, "condensed")
    draw.rectangle([x, 92, x + draw.textlength(kicker, font=kf) + 52, 158], fill=red + (255,))
    draw.text((x + 26, 106), kicker, font=kf, fill=(255, 255, 255))
    headline = scene.get("headline") or scene.get("title") or topic
    fnt, lines = _fit_font(draw, headline.upper(), 1020, 430, "condensed", 116)
    y = 196
    for line in lines:
        draw.text((x, y), line, font=fnt, fill=ink)
        y += int(fnt.size * 1.14)
    ref = scene.get("reference") or ""
    if ref:
        draw.text((x, y + 16), ref, font=font_style(50, "serif"), fill=red)
        y += 92
    y += 22
    for b in [b for b in scene.get("bullets", []) if b][:3]:
        draw.text((x, y), "✕", font=font_style(44, "sans"), fill=red)
        draw.text((x + 58, y + 2), str(b)[:50], font=font_style(44, "sans", bold=False), fill=ink)
        y += 66
    # right: sketch scene (reference image faint panel ya stick figures)
    if ref_image:
        panel = darken(cover_crop(Image.open(ref_image), 620, 700), 30)
        _paste_rounded(img, panel, (1230, 150, 1850, 850), radius=28)
        draw = ImageDraw.Draw(img, "RGBA")
    else:
        poses = ["sad", "warn", "point", "pray"]
        _stick_figure(draw, 1540, 540, s=1.18, pose=poses[index % 4], color=ink)
        if index % 3 == 1:  # second smaller figure (group feel)
            _stick_figure(draw, 1320, 620, s=0.72, pose="sad", color=(96, 82, 66))
        # red warning triangle
        tx, ty = 1720, 210
        draw.polygon([(tx, ty - 78), (tx - 82, ty + 62), (tx + 82, ty + 62)],
                     outline=red, width=14)
        draw.text((tx - 13, ty - 34), "!", font=font_style(84, "condensed"), fill=red)
    # watermark bottom-centre + logo bottom-left (har scene mein)
    wm = (channel or BRAND)[:40]
    wf = font_style(40, "serif")
    draw.text(((W - draw.textlength(wm, font=wf)) / 2, H - 78), wm, font=wf,
              fill=(110, 92, 66, 200))
    avatar = BASE_DIR / "assets" / "avatar.png"
    if avatar.exists():
        try:
            av = Image.open(avatar).convert("RGBA").resize((104, 104), Image.LANCZOS)
            mask = Image.new("L", (104, 104), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, 104, 104], fill=255)
            img.paste(av, (56, H - 150), mask)
            ImageDraw.Draw(img, "RGBA").ellipse([56, H - 150, 160, H - 46],
                                                outline=red + (255,), width=5)
        except Exception:
            pass
    draw = ImageDraw.Draw(img, "RGBA")
    counter = f"{index + 1:02d} / {total:02d}"
    draw.text((W - 70 - draw.textlength(counter, font=font_style(34, "sans")), 44),
              counter, font=font_style(34, "sans"), fill=ink)
    _progress(draw, W, H, index, total, red)
    return img

def _vote_bars(draw, box, topic, scene):
    x0, y0, x1, y1 = box
    nums = []
    vote = re.search(r"(\d+)\s*[-–]\s*(\d+)", topic or "")
    if vote:
        nums = [float(vote.group(1)), float(vote.group(2))]
    for raw in ([] if nums else _topic_numbers(topic)[:2]):
        try:
            nums.append(float(raw.replace("$", "").replace(",", "").rstrip("BMKbm")))
        except Exception:
            pass
    yes, no = (nums + [67, 33])[:2] if len(nums) >= 2 else (nums[0] if nums else 67, 33)
    total = max(yes + no, 1)
    draw.text((x0, y0), "THE VOTE COUNT", font=font_style(40, "condensed"), fill=(24, 42, 92))
    for i, (label, val, col) in enumerate([("YES", yes, (24, 92, 52)), ("NO", no, (196, 30, 42))]):
        by = y0 + 84 + i * 118
        draw.text((x0, by), label, font=font_style(44, "condensed"), fill=(30, 30, 30))
        bw = int((x1 - x0 - 300) * val / total)
        draw.rounded_rectangle([x0 + 130, by + 2, x0 + 130 + max(bw, 26), by + 62],
                               radius=12, fill=col + (255,))
        draw.text((x0 + 146 + max(bw, 26), by), f"{val:g}",
                  font=font_style(52, "condensed"), fill=col)
    draw.text((x0, y1 - 52), "Numbers publish se pehle verify karein.",
              font=font_style(32, "sans", bold=False), fill=(150, 40, 40))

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
    draw.text((x0, y1 - 54), "○ = 67 threshold — apne vote ke hisaab se verify karein",
              font=font_style(32, "sans", bold=False), fill=(150, 40, 40))

def _timeline_card(draw, box):
    x0, y0, x1, y1 = box
    draw.text((x0, y0), "TIMELINE — REWIND", font=font_style(40, "condensed"), fill=(24, 42, 92))
    steps = ["Announcement", "Reaction", "The Vote", "What Next"]
    ly = y0 + 190
    draw.line([(x0 + 40, ly), (x1 - 40, ly)], fill=(24, 42, 92), width=8)
    for i, step in enumerate(steps):
        cx = x0 + 90 + i * ((x1 - x0 - 180) / 3)
        draw.ellipse([cx - 30, ly - 30, cx + 30, ly + 30], fill=(196, 30, 42, 255),
                     outline=(255, 255, 255), width=5)
        draw.text((cx - 12, ly - 24), str(i + 1), font=font_style(40, "condensed"),
                  fill=(255, 255, 255))
        tw = draw.textlength(step, font=font_style(36, "sans"))
        draw.text((cx - tw / 2, ly + 52), step, font=font_style(36, "sans"), fill=(30, 30, 30))

def _draw_politics_scene(scene, index, total, topic, channel, ref_image=None):
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), (248, 243, 228))  # cream paper
    draw = ImageDraw.Draw(img, "RGBA")
    for y in range(120, H, 54):  # ruled lines
        draw.line([(0, y), (W, y)], fill=(176, 190, 214, 110), width=2)
    draw.rectangle([84, 0, 90, H], fill=(226, 120, 120, 150))  # margin line
    navy, red, ink = (18, 38, 92), (196, 30, 42), (26, 26, 30)
    # source line top
    draw.text((128, 34), (scene.get("source") or "Source: [verified source]")[:86],
              font=font_style(30, "sans", bold=False), fill=(90, 90, 100))
    counter = f"{index + 1:02d} / {total:02d}"
    draw.text((W - 70 - draw.textlength(counter, font=font_style(32, "sans")), 34),
              counter, font=font_style(32, "sans"), fill=ink)
    # red kicker + serif headline
    draw.rectangle([128, 92, 128 + 560, 148], fill=red + (255,))
    draw.text((152, 102), (scene.get("kicker") or "US POLITICS EXPLAINED")[:40],
              font=font_style(34, "condensed"), fill=(255, 255, 255))
    headline = scene.get("headline") or scene.get("title") or topic
    fnt, lines = _fit_font(draw, headline, 1640, 250, "serif", 92)
    y = 176
    for line in lines:
        draw.text((128, y), line, font=fnt, fill=navy)
        y += int(fnt.size * 1.14)
    draw.rectangle([128, y + 10, W - 128, y + 18], fill=ink + (255,))
    top = y + 48
    # left: framed image / capitol columns + caption
    frame = (128, top, 828, top + 470)
    if ref_image:
        panel = cover_crop(Image.open(ref_image), 700, 470)
    else:
        panel = Image.new("RGB", (700, 470), (214, 226, 242))
        pd = ImageDraw.Draw(panel, "RGBA")
        for yy in range(470):
            pd.line([(0, yy), (700, yy)], fill=(int(190 + yy * .1), int(212 + yy * .05), 240))
        pd.polygon([(350, 60), (120, 190), (580, 190)], fill=(245, 245, 248))  # pediment
        pd.ellipse([322, 22, 378, 78], fill=(245, 245, 248))  # dome
        pd.rectangle([110, 190, 590, 214], fill=(232, 232, 238))
        for cx in range(150, 580, 62):  # columns
            pd.rectangle([cx, 214, cx + 34, 400], fill=(250, 250, 252), outline=(170, 178, 196))
        pd.rectangle([96, 400, 604, 434], fill=(226, 226, 234))
        pd.rectangle([0, 434, 700, 470], fill=(96, 128, 84))
    img.paste(panel, (frame[0], frame[1]))
    draw = ImageDraw.Draw(img, "RGBA")
    draw.rectangle(frame, outline=ink, width=6)
    cap = _caption_line(scene, 92)
    cf, clines = _fit_font(draw, cap, 680, 76, "serif", 34, min_size=26, bold=False)
    cy = frame[3] + 16
    for line in clines[:2]:
        draw.text((128, cy), line, font=cf, fill=(70, 70, 80))
        cy += 42
    # right: data infographic card
    card = (880, top, 1792, top + 560)
    draw.rounded_rectangle(card, radius=22, fill=(255, 255, 255, 235), outline=navy, width=4)
    inner = (card[0] + 44, card[1] + 36, card[2] - 44, card[3] - 30)
    dtype = scene.get("data_type") or "big_number"
    if dtype == "vote_bars":
        _vote_bars(draw, inner, topic, scene)
    elif dtype == "seat_dots":
        _seat_dots(draw, inner, scene)
    elif dtype == "timeline":
        _timeline_card(draw, inner)
    else:
        draw.text((inner[0], inner[1]), "THE HEADLINE NUMBER",
                  font=font_style(40, "condensed"), fill=red)
        num = str(scene.get("big_number") or "—")
        nf, nlines = _fit_font(draw, num, inner[2] - inner[0], 300, "condensed", 240, min_size=80)
        draw.text((inner[0], inner[1] + 80), nlines[0] if nlines else num, font=nf, fill=navy)
        bullets = [b for b in scene.get("bullets", []) if b][:3]
        by = inner[3] - 150
        for b in bullets:
            draw.text((inner[0], by), "▸ " + str(b)[:44],
                      font=font_style(38, "sans", bold=False), fill=ink)
            by += 50
    # footer strip
    draw.rectangle([0, H - 76, W, H], fill=navy + (255,))
    foot = f"{(channel or BRAND)[:36]}  •  Facts publish se pehle verify karein"
    draw.text((128, H - 58), foot, font=font_style(34, "sans"), fill=(255, 255, 255))
    _progress(draw, W, H, index, total, red)
    return img



def _caps_lines(draw, text, max_w, max_h, start=118):
    return _fit_font(draw, text.upper(), max_w, max_h, "condensed", start, min_size=54)

def _draw_keyword_line(draw, x, y, line, fnt, base, keyword_color, stroke=None):
    """Line draw karo, sab se lamba lafz keyword rang mein."""
    words = line.split()
    if not words:
        return
    keyword = max(words, key=len)
    cx = x
    for w in words:
        col = keyword_color if w == keyword else base
        kw = {"stroke_width": 5, "stroke_fill": stroke} if stroke else {}
        draw.text((cx, y), w, font=fnt, fill=col, **kw)
        cx += draw.textlength(w + " ", font=fnt)

def _thumb_badge(draw, W, H, channel, bg, fg=(255, 255, 255)):
    badge = (channel or BRAND)[:34]
    bw = draw.textlength(badge, font=font_style(36, "sans")) + 44
    draw.rounded_rectangle([44, H - 86, 44 + bw, H - 30], radius=14, fill=bg + (255,))
    draw.text((66, H - 76), badge, font=font_style(36, "sans"), fill=fg)

def _preset_thumbnails(topic, channel, ref_image, out_dir, preset, watermark=None):
    """Har preset ke 3 thumbnail variants (1280x720). Style recreate hai,
    kisi channel ki artwork/text copy nahi."""
    W, H = 1280, 720
    paths = []
    words = topic.split()
    short = " ".join(words[:6])
    navy, red, ink = (24, 42, 92), (196, 30, 42), (30, 26, 22)
    for i in range(3):
        if preset == "bible":
            img = _parchment(W, H)
            panel = _illustrated_panel(520, 560, variant=i, ref_image=ref_image)
            _paste_rounded(img, panel, (700, 70, 1220, 630), radius=34)
            draw = ImageDraw.Draw(img, "RGBA")
            text = " ".join(words[:6 - i])  # har variant mein alfaaz kam, design alag
            fnt, lines = _caps_lines(draw, text, 620, 430, start=112)
            keyword = max(text.upper().split(), key=len) if text.split() else ""
            y = 84
            for line in lines[:4]:
                cx = 52
                for w in line.split():
                    draw.text((cx, y), w, font=fnt, fill=red if w == keyword else ink)
                    cx += draw.textlength(w + " ", font=fnt)
                y += int(fnt.size * 1.12)
            draw.rectangle([52, y + 14, 252, y + 26], fill=red + (255,))
            draw.text((52, y + 44), "BIBLICAL WISDOM", font=font_style(38, "condensed"), fill=navy)
            _thumb_badge(draw, W, H, channel, navy)
        elif preset == "warning":
            img = _parchment(W, H, base=(238, 228, 205), edge=(205, 188, 152))
            draw = ImageDraw.Draw(img, "RGBA")
            never = "NEVER " if i == 1 else ""
            text = (never + " ".join(words[:5])).strip()
            fnt, lines = _caps_lines(draw, text, 760, 330, start=108)
            y = 56
            for line in lines[:3]:
                draw.text((52, y), line, font=fnt, fill=ink)
                y += int(fnt.size * 1.12)
            # key phrase white-on-red box
            phrase = " ".join(words[-3:]).upper() or "BE CAREFUL"
            pf = font_style(56, "condensed")
            pw = min(draw.textlength(phrase, font=pf) + 56, 820)
            draw.rectangle([52, y + 18, 52 + pw, y + 112], fill=red + (255,))
            draw.text((80, y + 34), phrase[:30], font=pf, fill=(255, 255, 255))
            # sketch figure + big red arrow
            _stick_figure(draw, 1040, 430, s=0.92, pose=["sad", "warn", "point"][i], color=ink)
            ax0, ay0, ax1, ay1 = 760, 560, 940, 470
            draw.line([(ax0, ay0), (ax1, ay1)], fill=red, width=26)
            draw.polygon([(ax1 + 66, ay1 - 34), (ax1 - 34, ay1 - 52), (ax1 - 8, ay1 + 56)],
                         fill=red + (255,))
            _thumb_badge(draw, W, H, channel, red)
        else:  # politics
            img = Image.new("RGB", (W, H), (16, 34, 84))
            draw = ImageDraw.Draw(img, "RGBA")
            draw.polygon([(640, 0), (W, 0), (W, H), (880, H)], fill=(150, 22, 34, 255))
            if ref_image:
                panel = darken(cover_crop(Image.open(ref_image), 560, 720), 36)
                img.paste(panel, (720, 0))
                draw = ImageDraw.Draw(img, "RGBA")
                draw.polygon([(640, 0), (760, 0), (980, H), (880, H)], fill=(150, 22, 34, 200))
            numbers = _topic_numbers(topic)
            big = numbers[0].strip() if numbers else "VOTE?!"
            text = " ".join([w for w in words if not re.fullmatch(r"[\d,\.\-–—$BMK]+", w)][:4]) or short
            fnt, lines = _caps_lines(draw, text, 700, 320, start=104)
            y = 52
            for line in lines[:3]:
                _draw_keyword_line(draw, 48, y, line, fnt, (255, 255, 255), (255, 214, 64),
                                   stroke=(0, 0, 0))
                y += int(fnt.size * 1.12)
            # big number
            nf, nlines = _fit_font(draw, big, 640, 210, "condensed", 190, min_size=84)
            draw.text((48, y + 26), nlines[0] if nlines else big, font=nf,
                      fill=(255, 214, 64), stroke_width=6, stroke_fill=(0, 0, 0))
            # red stamp / X element
            sx, sy = 1010, 150
            draw.ellipse([sx - 118, sy - 118, sx + 118, sy + 118], outline=(255, 255, 255), width=10)
            draw.line([(sx - 76, sy - 76), (sx + 76, sy + 76)], fill=(255, 255, 255), width=22)
            draw.line([(sx + 76, sy - 76), (sx - 76, sy + 76)], fill=(255, 255, 255), width=22)
            stamp = ["BREAKING", "BLOCKED?", "JUST IN"][i]
            sf, _sl = _fit_font(draw, stamp, 280, 70, "condensed", 54, min_size=34)
            draw.rectangle([W - 360, H - 150, W - 44, H - 64], outline=(255, 255, 255), width=6)
            draw.text((W - 360 + (316 - draw.textlength(stamp, font=sf)) / 2, H - 134),
                      stamp, font=sf, fill=(255, 255, 255))
            _thumb_badge(draw, W, H, channel, red)
        if watermark and Path(watermark).exists():
            try:
                av = Image.open(watermark).convert("RGBA").resize((132, 132), Image.LANCZOS)
                mask = Image.new("L", (132, 132), 0)
                ImageDraw.Draw(mask).ellipse([0, 0, 132, 132], fill=255)
                img.paste(av, (W - 162, H - 162), mask)
                ImageDraw.Draw(img, "RGBA").ellipse(
                    [W - 162, H - 162, W - 30, H - 30], outline=(255, 255, 255, 230), width=5)
            except Exception:
                pass
        path = out_dir / f"thumbnail-{i + 1}.jpg"
        img.save(path, quality=90)
        paths.append(path)
    return paths


def make_thumbnails(topic, channel, color, ref_image, out_dir, watermark=None, preset="general"):
    """Three 1280x720 thumbnail variants (preset style ke hisaab se)."""
    if preset != "general":
        return _preset_thumbnails(topic, channel, ref_image, out_dir, preset, watermark)
    W, H = 1280, 720
    variants = [
        (color, "left"),
        (tuple(reversed(color)), "center"),
        ((245, 158, 11), "bottom"),
    ]
    paths = []
    words = topic.upper().split()
    big_text = " ".join(words[:7]) + ("…" if len(words) > 7 else "")
    for i, (col, layout) in enumerate(variants):
        if ref_image:
            img = darken(cover_crop(Image.open(ref_image), W, H), 70 + i * 25)
        else:
            img = gradient_image(W, H, col, variant=i)
        draw = ImageDraw.Draw(img, "RGBA")
        draw.rectangle([0, 0, W, 18], fill=col + (255,))
        fnt = font(96 if len(big_text) <= 42 else 76)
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


# ----------------------------------------------------------------- captions
def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(scenes, durations, dest):
    lines, idx, clock = [], 1, 0.0
    for scene, dur in zip(scenes, durations):
        words = scene["narration"].split()
        chunks = [" ".join(words[i:i + 8]) for i in range(0, len(words), 8)] or [""]
        step = dur / len(chunks)
        for j, chunk in enumerate(chunks):
            start, end = clock + j * step, clock + (j + 1) * step
            lines.append(f"{idx}\n{srt_time(start)} --> {srt_time(end)}\n{chunk}\n")
            idx += 1
        clock += dur
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


# ------------------------------------------------------------------- render
def render_video(scene_images, audio_paths, durations, work_dir, out_path,
                 burn_captions, srt_path, use_nvenc, log, caption_style=None):
    clips = []
    for i, (img, audio, dur) in enumerate(zip(scene_images, audio_paths, durations)):
        clip = work_dir / f"clip-{i:03d}.mp4"
        frames = max(30, int(dur * 30))
        zoom = 0.00045 if i % 2 == 0 else 0.0003
        vf = (
            "scale=1920:1080,"
            f"zoompan=z='min(zoom+{zoom},1.09)':x='iw/2-(iw/zoom/2)':"
            f"y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30,"
            f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0, dur - 0.35):.2f}:d=0.35,"
            "format=yuv420p"
        )
        encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if use_nvenc \
            else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
        cmd = [FFMPEG, "-y", "-v", "error", "-i", str(img), "-i", str(audio),
               "-vf", vf, *encoder, "-c:a", "aac", "-b:a", "160k",
               "-t", f"{dur:.2f}", "-r", "30", str(clip)]
        try:
            run(cmd)
        except RuntimeError:
            if not use_nvenc:
                raise
            log("NVENC fail hua, CPU (libx264) par switch kar raha hoon…")
            use_nvenc = False
            cmd = [FFMPEG, "-y", "-v", "error", "-i", str(img), "-i", str(audio),
                   "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                   "-c:a", "aac", "-b:a", "160k", "-t", f"{dur:.2f}", "-r", "30", str(clip)]
            run(cmd)
        clips.append(clip)
        log(f"Scene {i + 1}/{len(scene_images)} render ho gaya.")

    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    joined = work_dir / "joined.mp4"
    run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", concat_file.name, "-c", "copy", joined.name], cwd=work_dir)

    if burn_captions and srt_path and Path(srt_path).exists():
        try:
            style = caption_style or CAPTION_STYLES["general"]
            encoder = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"] if use_nvenc \
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]
            run([FFMPEG, "-y", "-v", "error", "-i", joined.name,
                 "-vf", f"subtitles={Path(srt_path).name}:force_style='{style}'",
                 *encoder, "-c:a", "copy", str(out_path)], cwd=work_dir)
            log("Captions video mein burn kar diye gaye.")
            return out_path
        except RuntimeError as exc:
            log(f"Caption burn fail ({exc}); bina burn ki hui video save ho rahi hai. "
                "SRT file alag se mojood hai.")
    shutil.copyfile(joined, out_path)
    return out_path



# ------------------------------------------------------------- preset extras
CAPTION_STYLES = {
    "general": ("FontName=Arial,FontSize=20,Bold=1,PrimaryColour=&HFFFFFF,"
                "OutlineColour=&H000000,Outline=2,Alignment=2,MarginV=42"),
    "bible": ("FontName=Georgia,FontSize=17,Bold=1,PrimaryColour=&H00E0F6FF,"
              "OutlineColour=&H00182C3C,Outline=2,Alignment=2,MarginV=118"),
    "warning": ("FontName=Arial,FontSize=19,Bold=1,PrimaryColour=&H00FFFFFF,"
                "OutlineColour=&H002A1EC4,Outline=2,Alignment=2,MarginV=96"),
    "politics": ("FontName=Arial,FontSize=18,Bold=1,PrimaryColour=&H005C2618,"
                 "OutlineColour=&H00FFFFFF,Outline=2,Alignment=2,MarginV=92"),
}

def _chapter_time(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}" \
        if seconds >= 3600 else f"{seconds // 60}:{seconds % 60:02d}"

def write_preset_extras(out_dir, preset, topic, channel, scenes, durations):
    """Preset ke hisaab se extra files: chapters / description / sources."""
    extras = {}
    if preset in ("bible", "warning"):
        lines, clock = [], 0.0
        for scene, dur in zip(scenes, durations):
            title = (scene.get("headline") or scene.get("title") or "Part").strip()
            ref = scene.get("reference")
            lines.append(f"{_chapter_time(clock)} {title}" + (f" ({ref})" if ref else ""))
            clock += dur
        path = out_dir / "chapters.txt"
        path.write_text("\n".join(lines) + "\n\nNote: scripture references publish se "
                        "pehle apni Bible se verify karein.\n", encoding="utf-8")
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
    return extras


# --------------------------------------------------------------- orchestrator
def generate(config, log=print):
    """
    config keys: topic, niche, preset(general/bible/warning/politics),
    language(en/es/de), voice(male/female),
    minutes, script(optional), channel, color(hex), burn_captions(bool),
    use_nvenc(bool), ref_images(list of paths), demo(bool)
    Returns dict with output paths.
    """
    load_env()
    if not (Path(FFMPEG).exists() or shutil.which("ffmpeg")) or \
            not (Path(FFPROBE).exists() or shutil.which("ffprobe")):
        raise RuntimeError("FFmpeg nahi mila. README mein diye gaye link se FFmpeg "
                           "install karein aur dobara try karein.")
    topic = (config.get("topic") or "").strip()
    if not topic:
        raise ValueError("Topic khaali hai. Pehle video ka topic/title likhein.")
    if len(topic) > 200:
        raise ValueError("Topic bohat lamba hai (max 200 characters).")
    niche = (config.get("niche") or "").strip()
    language = str(config.get("language", "en")).lower()
    if language not in ("en", "es", "de"):
        raise ValueError("Language sirf en (English), es (Spanish) ya de (German) ho sakti hai.")
    gender = str(config.get("voice", "male")).lower()
    if gender not in ("male", "female"):
        raise ValueError("Voice sirf male ya female ho sakti hai.")
    preset = normalize_preset(config.get("preset", "general"))
    try:
        minutes = float(config.get("minutes", 10))
    except (TypeError, ValueError):
        raise ValueError("Length number honi chahiye (masalan 8, 10, 15, 20 ya 25).")
    if not 1 <= minutes <= 60:
        raise ValueError("Length 1 se 60 minute ke darmiyan rakhein.")
    if len(config.get("script") or "") > 200000:
        raise ValueError("Script bohat lambi hai (max 200,000 characters).")
    channel = (config.get("channel") or "My Channel").strip()
    color = hex_to_rgb(config.get("color", "#7c3aed"))
    demo = bool(config.get("demo"))

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = BASE_DIR / "outputs" / slugify(channel, "channel") / f"{slugify(topic)}-{stamp}"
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
    log(f"Topic: {topic} | Channel: {channel} | Language: {language} | "
        f"Voice: {gender} | Target: {minutes} min | Preset: {PRESETS[preset]['label']}")
    if preset == "politics":
        log("⚠️ FACT-CHECK: Politics video publish karne se pehle har number/date verified source se check karein.")
    log(f"Project folder: {out_dir}")

    # 1) Script / scenes
    user_script = (config.get("script") or "").strip()
    if demo:
        scenes = builtin_scenes(topic, niche, language, 3, preset)[:5]
        for s in scenes:  # keep demo short (~35-45s total)
            s["narration"] = " ".join(s["narration"].split()[:18])
        log(f"Demo mode: 5 short scenes ({PRESETS[preset]['label']} preset).")
    elif user_script:
        scenes = enrich_scenes(scenes_from_user_script(user_script, topic), preset, topic)
        log(f"Aap ki apni script use ho rahi hai — {len(scenes)} scenes.")
    else:
        scenes = llm_scenes(topic, niche, language, minutes, log, preset)
        if scenes:
            scenes = enrich_scenes(scenes, preset, topic)
            log(f"AI script tayyar — {len(scenes)} scenes.")
        else:
            scenes = builtin_scenes(topic, niche, language, minutes, preset)
            log(f"Built-in basic script mode — {len(scenes)} scenes. "
                "(Behtar script ke liye README dekhein: free Gemini/Groq key ya apni script paste karein.)")

    (out_dir / "script.txt").write_text(
        f"{topic}\n{'=' * len(topic)}\n\n" +
        "\n\n".join(f"[{i + 1}] {s['title']}\n{s['narration']}" for i, s in enumerate(scenes)),
        encoding="utf-8")
    (out_dir / "scenes.json").write_text(
        json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) Reference / stock images
    ref_images = [Path(p) for p in config.get("ref_images", []) if Path(p).exists()]
    if not ref_images:
        ref_images = fetch_pexels_images(topic, min(8, len(scenes)), work_dir, log)

    # 3) Voiceover
    log("Voiceover ban raha hai…")
    audio_paths, durations, used_tts = make_voice(
        [s["narration"] for s in scenes], language, gender, work_dir, log)
    total = sum(durations)
    log(f"Voiceover {'tayyar' if used_tts else 'silent fallback'} — "
        f"total duration {total / 60:.1f} minutes.")

    # 4) Scene cards
    scene_images = []
    for i, scene in enumerate(scenes):
        ref = ref_images[i % len(ref_images)] if ref_images else None
        img = draw_scene_card(scene, i, len(scenes), topic, channel, color, ref, preset)
        path = work_dir / f"scene-{i:03d}.jpg"
        img.save(path, quality=88)
        scene_images.append(path)
    log(f"{len(scene_images)} scene cards (motion graphics / infographics) tayyar.")

    # 5) Captions + thumbnails
    srt_path = write_srt(scenes, durations, out_dir / "captions.srt")
    # copy SRT into work dir so the subtitles filter can use a simple name
    shutil.copyfile(srt_path, work_dir / "captions.srt")
    watermark = (BASE_DIR / "assets" / "avatar.png") \
        if config.get("avatar_watermark") else None
    thumbs = make_thumbnails(topic, channel, color,
                             ref_images[0] if ref_images else None, out_dir,
                             watermark=watermark, preset=preset)
    extras = write_preset_extras(out_dir, preset, topic, channel, scenes, durations)
    if extras:
        log("Preset extra files tayyar: " + ", ".join(Path(v).name for v in extras.values()))
    log("Captions (SRT) aur 3 thumbnails tayyar.")

    # 6) Render
    log("HD video render ho rahi hai (1920x1080)… lambi video mein waqt lagega.")
    video_path = out_dir / "video.mp4"
    render_video(scene_images, audio_paths, durations, work_dir, video_path,
                 bool(config.get("burn_captions", True)), work_dir / "captions.srt",
                 bool(config.get("use_nvenc")), log,
                 caption_style=CAPTION_STYLES[preset])

    result = {
        "out_dir": str(out_dir),
        "video": str(video_path),
        "thumbnails": [str(p) for p in thumbs],
        "srt": str(srt_path),
        "script": str(out_dir / "script.txt"),
        "duration_seconds": round(probe_duration(video_path), 1),
        "scenes": len(scenes),
        "voiceover": "edge-tts" if used_tts else "silent-fallback",
        "preset": preset,
        "extras": extras,
    }
    (out_dir / "project.json").write_text(json.dumps({
        "brand": BRAND, "topic": topic, "niche": niche, "channel": channel,
        "language": language, "voice": gender, "target_minutes": minutes, "preset": preset,
        "burn_captions": bool(config.get("burn_captions", True)),
        "use_nvenc": bool(config.get("use_nvenc")),
        "reference_images": len(ref_images), "result": result,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"Done! Video: {video_path} ({result['duration_seconds']}s)")
    _log_file.close()
    return result
