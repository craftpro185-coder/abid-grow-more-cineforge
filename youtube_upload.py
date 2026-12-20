#!/usr/bin/env python3
"""
Abid Grow More CineForge — YouTube auto-upload (sirf stdlib, koi pip package nahi).

Tareeqa:
- Abid apna Google Cloud OAuth Client ID + Secret Settings mein daalta hai
  (guide: docs/YOUTUBE-SETUP-Roman-Urdu.md). Woh sirf is laptop ki local
  .env file mein save hotay hain, screen par kabhi wapas show nahi hotay.
- Har channel profile ke liye "Connect YouTube" browser mein Google login
  kholta hai (OAuth2 installed-app flow, local redirect server 127.0.0.1 par).
  Tokens sirf local youtube_tokens.json mein rehtay hain.
- Upload resumable hai: video + thumbnail + title + description + tags,
  privacy (private default) aur publishAt schedule ke saath.

Quota note: YouTube Data API v3 ki default quota 10,000 units/day hai aur
ek upload ~1,600 units leta hai, yani taqreeban 6 uploads roz. Quota khatam
ho to saaf Roman Urdu error milta hai, video laptop par mehfooz rehti hai.
"""
import json
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TOKENS_FILE = "youtube_tokens.json"
ENV_ID = "YOUTUBE_CLIENT_ID"
ENV_SECRET = "YOUTUBE_CLIENT_SECRET"

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = ("https://www.googleapis.com/upload/youtube/v3/videos"
              "?uploadType=resumable&part=snippet,status")
THUMBNAIL_URL = ("https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
                 "?uploadType=media&videoId=")
CHANNEL_URL = ("https://www.googleapis.com/youtube/v3/channels"
               "?part=snippet&mine=true")
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
PRIVACIES = ("private", "unlisted", "public")
CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB, YouTube ke 256 KB multiple rule ke mutabiq

QUOTA_MSG = ("YouTube ki rozana upload limit (quota) khatam ho gayi hai. "
             "Default quota se taqreeban 6 videos roz upload hoti hain. "
             "Video aap ke laptop par mehfooz hai — kal dobara try karein, "
             "ya Google Cloud mein quota barhanay ki request bhejein.")
RECONNECT_MSG = ("YouTube connection purana ho gaya hai ya permission khatam "
                 "ho gayi hai. Channel card par dobara 'Connect YouTube' "
                 "dabakar login karein, phir upload karein.")
NO_CLIENT_MSG = ("Pehle Settings mein apna Google OAuth Client ID aur Secret "
                 "daalein (guide: docs/YOUTUBE-SETUP-Roman-Urdu.md), phir "
                 "channel connect karein.")
NOT_CONNECTED_MSG = ("Ye channel YouTube se connected nahi hai. Channel card "
                     "par 'Connect YouTube' dabakar pehle login karein.")


class YouTubeError(RuntimeError):
    """Roman Urdu error jo seedha screen par dikhaya ja sakta hai."""


# --------------------------------------------------------------- local files
def _base(base_dir=None):
    return Path(base_dir or BASE_DIR)


def _read_env(base_dir=None):
    """Local .env ko seedha parho (os.environ purana ho sakta hai)."""
    values = {}
    env_path = _base(base_dir) / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8",
                                       errors="ignore").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    for key in (ENV_ID, ENV_SECRET):
        if not values.get(key) and os.environ.get(key):
            values[key] = os.environ[key].strip()
    return values


def client_credentials(base_dir=None):
    """(client_id, client_secret) ya (None, None). Value kabhi UI ko nahi jati."""
    env = _read_env(base_dir)
    return env.get(ENV_ID) or None, env.get(ENV_SECRET) or None


def credentials_configured(base_dir=None):
    client_id, client_secret = client_credentials(base_dir)
    return bool(client_id and client_secret)


def save_client_credentials(client_id, client_secret, base_dir=None):
    """Client ID/Secret sirf local .env mein. Khaali field = purani value rehne do."""
    base = _base(base_dir)
    updates = {}
    for env_key, value, label in ((ENV_ID, client_id, "Client ID"),
                                  (ENV_SECRET, client_secret, "Client Secret")):
        value = str(value or "").strip()
        if not value:
            continue
        if any(c in value for c in "\n\r \t"):
            raise YouTubeError(f"{label} mein space ya newline hai — "
                               "Google Cloud se poori value copy karke paste karein.")
        updates[env_key] = value
    if not updates:
        return credentials_configured(base)
    env_path = base / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() \
        if env_path.is_file() else []
    for env_key, value in updates.items():
        lines = [l for l in lines if not l.startswith(env_key + "=")]
        lines.append(f"{env_key}={value}")
        os.environ[env_key] = value
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return credentials_configured(base)


def _tokens_path(base_dir=None):
    return _base(base_dir) / TOKENS_FILE


def load_tokens(base_dir=None):
    path = _tokens_path(base_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_tokens(tokens, base_dir=None):
    path = _tokens_path(base_dir)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
    tmp.replace(path)


def connected_status(channel_ids, base_dir=None):
    """Sirf connected hai ya nahi + YouTube channel ka naam. Token kabhi nahi."""
    tokens = load_tokens(base_dir)
    status = {}
    for channel_id in channel_ids:
        entry = tokens.get(str(channel_id)) or {}
        status[str(channel_id)] = {
            "connected": bool(entry.get("refresh_token")
                              or entry.get("access_token")),
            "youtube_title": entry.get("youtube_title") or "",
        }
    return status


def disconnect(channel_id, base_dir=None):
    tokens = load_tokens(base_dir)
    existed = tokens.pop(str(channel_id), None) is not None
    if existed:
        _save_tokens(tokens, base_dir)
    return existed


# ------------------------------------------------------------------ HTTP layer
def _http(method, url, headers=None, body=None, timeout=120):
    """Ek hi HTTP darwaza — tests isay mock se badal sakte hain.
    Return: (status, headers-lowercase-dict, body-bytes)."""
    request = urllib.request.Request(url, data=body, method=method,
                                     headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return (response.status,
                    {k.lower(): v for k, v in response.headers.items()},
                    response.read())
    except urllib.error.HTTPError as exc:
        return (exc.code,
                {k.lower(): v for k, v in (exc.headers or {}).items()},
                exc.read() if hasattr(exc, "read") else b"")


def _api_error(status, body, action="upload"):
    """Google ke error ko saaf Roman Urdu mein badlo."""
    reason, message = "", ""
    try:
        error = json.loads(body.decode("utf-8", "ignore")).get("error", {})
        message = error.get("message", "") or ""
        errors = error.get("errors") or []
        if errors:
            reason = errors[0].get("reason", "") or ""
        if not reason and isinstance(error.get("status"), str):
            reason = error["status"]
    except Exception:
        pass
    blob = f"{reason} {message}".lower()
    if "quota" in blob or "dailylimit" in blob or "uploadlimit" in blob \
            or "ratelimitexceeded" in blob:
        return YouTubeError(QUOTA_MSG)
    if status == 401 or "invalid_grant" in blob or "unauthenticated" in blob:
        return YouTubeError(RECONNECT_MSG)
    if status == 403 and ("forbidden" in blob or "insufficient" in blob):
        return YouTubeError(
            "Google ne permission nahi di. Check karein ke YouTube Data API v3 "
            "enable hai aur jis Google account se login kiya tha usi ka "
            "channel hai. Phir dobara Connect karke try karein.")
    detail = message or f"HTTP {status}"
    return YouTubeError(f"YouTube {action} nahi ho saka: {detail} "
                        "Internet check karke dobara try karein, video "
                        "laptop par mehfooz hai.")


# --------------------------------------------------------------------- OAuth2
def build_auth_url(client_id, redirect_uri, state):
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",   # refresh token mile taake baar baar login na ho
        "prompt": "consent",
        "state": state,
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def exchange_code(code, redirect_uri, base_dir=None, http=None):
    client_id, client_secret = client_credentials(base_dir)
    if not (client_id and client_secret):
        raise YouTubeError(NO_CLIENT_MSG)
    body = urllib.parse.urlencode({
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    status, _headers, data = (http or _http)(
        "POST", TOKEN_URL,
        {"Content-Type": "application/x-www-form-urlencoded"}, body)
    if status != 200:
        raise _api_error(status, data, "login")
    return json.loads(data.decode("utf-8"))


def fetch_channel_title(access_token, http=None):
    """Connected YouTube channel ka naam (best effort, fail ho to khaali)."""
    try:
        status, _h, data = (http or _http)(
            "GET", CHANNEL_URL, {"Authorization": f"Bearer {access_token}"})
        if status != 200:
            return "", ""
        items = json.loads(data.decode("utf-8")).get("items") or []
        if not items:
            return "", ""
        return (items[0].get("snippet", {}).get("title", ""),
                items[0].get("id", ""))
    except Exception:
        return "", ""


def store_token(channel_id, token_response, base_dir=None, http=None):
    tokens = load_tokens(base_dir)
    old = tokens.get(str(channel_id)) or {}
    entry = {
        "access_token": token_response.get("access_token", ""),
        # Google dobara login par refresh token kabhi kabhi nahi bhejta —
        # purana wala mehfooz rakho.
        "refresh_token": token_response.get("refresh_token")
        or old.get("refresh_token", ""),
        "expiry": time.time() + float(token_response.get("expires_in", 3600)),
        "scope": token_response.get("scope", SCOPE),
    }
    title, yt_id = fetch_channel_title(entry["access_token"], http=http)
    entry["youtube_title"] = title or old.get("youtube_title", "")
    entry["youtube_channel_id"] = yt_id or old.get("youtube_channel_id", "")
    tokens[str(channel_id)] = entry
    _save_tokens(tokens, base_dir)
    return entry


# Pending connect flows: channel_id -> {state: waiting|done|error, message}
_PENDING = {}
_PENDING_LOCK = threading.Lock()


def pending_status(channel_id):
    with _PENDING_LOCK:
        return dict(_PENDING.get(str(channel_id)) or {})


def start_connect(channel_id, base_dir=None, opener=None, http=None,
                  timeout_seconds=300):
    """Local redirect server chalao, browser login ka URL wapas do.

    opener: URL kholne wala function. None ho to caller (UI) khud browser
    mein URL kholega; default webbrowser.open hai.
    """
    client_id, client_secret = client_credentials(base_dir)
    if not (client_id and client_secret):
        raise YouTubeError(NO_CLIENT_MSG)
    channel_id = str(channel_id)
    state = secrets.token_urlsafe(24)
    result = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            query = urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query)
            page = ("<html><body style='font-family:sans-serif;"
                    "background:#0d0e12;color:#f4f5f8;text-align:center;"
                    "padding:60px'><h2>{}</h2><p>{}</p></body></html>")
            if query.get("state", [""])[0] != state:
                result["error"] = "Login wala link purana ho gaya tha. " \
                                  "CineForge se dobara Connect karein."
                title, text = "Login nahi hua", result["error"]
            elif query.get("error"):
                result["error"] = ("Google login cancel ho gaya. Channel "
                                   "connect karne ke liye dobara Connect "
                                   "dabakar Allow karein.")
                title, text = "Login cancel", result["error"]
            elif query.get("code"):
                result["code"] = query["code"][0]
                title = "YouTube connect ho gaya!"
                text = "Ye tab band karke CineForge par wapas jayein."
            else:
                result["error"] = "Google se login code nahi mila, dobara try karein."
                title, text = "Login nahi hua", result["error"]
            body = page.format(title, text).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), CallbackHandler)
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/"
    auth_url = build_auth_url(client_id, redirect_uri, state)
    with _PENDING_LOCK:
        _PENDING[channel_id] = {"state": "waiting",
                                "message": "Browser mein Google login "
                                           "mukammal karein…"}

    def worker():
        try:
            server.timeout = timeout_seconds
            server.handle_request()  # sirf ek callback ka intezaar
            if "code" not in result:
                raise YouTubeError(result.get(
                    "error", "Login ka waqt khatam ho gaya. Dobara Connect "
                             "dabakar jaldi login karein."))
            token = exchange_code(result["code"], redirect_uri,
                                  base_dir=base_dir, http=http)
            entry = store_token(channel_id, token, base_dir=base_dir,
                                http=http)
            name = entry.get("youtube_title") or "YouTube channel"
            with _PENDING_LOCK:
                _PENDING[channel_id] = {
                    "state": "done",
                    "message": f"Connect ho gaya: {name}"}
        except YouTubeError as exc:
            with _PENDING_LOCK:
                _PENDING[channel_id] = {"state": "error", "message": str(exc)}
        except Exception:
            with _PENDING_LOCK:
                _PENDING[channel_id] = {
                    "state": "error",
                    "message": "Connect nahi ho saka. Internet check karke "
                               "dobara try karein."}
        finally:
            server.server_close()

    threading.Thread(target=worker, daemon=True).start()
    if opener is not False:
        (opener or webbrowser.open)(auth_url)
    return {"auth_url": auth_url, "redirect_uri": redirect_uri}


def ensure_access_token(channel_id, base_dir=None, http=None):
    """Valid access token do; expiry qareeb ho to refresh token se naya lo."""
    tokens = load_tokens(base_dir)
    entry = tokens.get(str(channel_id)) or {}
    if not entry:
        raise YouTubeError(NOT_CONNECTED_MSG)
    if entry.get("access_token") and entry.get("expiry", 0) > time.time() + 60:
        return entry["access_token"]
    if not entry.get("refresh_token"):
        raise YouTubeError(RECONNECT_MSG)
    client_id, client_secret = client_credentials(base_dir)
    if not (client_id and client_secret):
        raise YouTubeError(NO_CLIENT_MSG)
    body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": entry["refresh_token"],
        "grant_type": "refresh_token",
    }).encode("utf-8")
    status, _h, data = (http or _http)(
        "POST", TOKEN_URL,
        {"Content-Type": "application/x-www-form-urlencoded"}, body)
    if status != 200:
        raise _api_error(status, data, "login refresh")
    fresh = json.loads(data.decode("utf-8"))
    entry["access_token"] = fresh.get("access_token", "")
    entry["expiry"] = time.time() + float(fresh.get("expires_in", 3600))
    tokens[str(channel_id)] = entry
    _save_tokens(tokens, base_dir)
    return entry["access_token"]


# -------------------------------------------------------------------- schedule
def next_schedule(schedule_time, now=None):
    """'HH:MM' (local time) ki agli occurrence, datetime (aware, local)."""
    text = str(schedule_time or "").strip()
    if not text:
        return None
    try:
        hour, minute = (int(part) for part in text.split(":"))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
    except Exception:
        raise YouTubeError("Schedule time HH:MM mein likhein, "
                           "masalan 18:00.")
    now = now or datetime.now().astimezone()
    candidate = now.replace(hour=hour, minute=minute, second=0,
                            microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def publish_at_iso(schedule_time, now=None):
    """YouTube publishAt ke liye UTC ISO string, ya None (schedule nahi)."""
    candidate = next_schedule(schedule_time, now=now)
    if candidate is None:
        return None
    return candidate.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------- upload
def upload_video(channel_id, video_path, title, description="", tags=None,
                 privacy="private", publish_at=None, thumbnail_path=None,
                 log=print, base_dir=None, http=None, chunk_size=CHUNK_SIZE,
                 sleep=time.sleep):
    """Resumable upload. Return dict: video_id, url, thumbnail_ok, privacy,
    publish_at. Har error Roman Urdu YouTubeError hai."""
    http = http or _http
    video_path = Path(video_path)
    if not video_path.is_file() or video_path.stat().st_size == 0:
        raise YouTubeError("Video file nahi mili, upload nahi ho saka. "
                           "Pehle video render karein.")
    privacy = str(privacy or "private").strip().lower()
    if privacy not in PRIVACIES:
        raise YouTubeError("Privacy sirf private, unlisted ya public ho sakti hai.")
    if publish_at:
        # YouTube ka rule: scheduled video pehle private hoti hai, waqt par
        # khud public ho jati hai.
        privacy = "private"
    title = (str(title or "").strip() or video_path.parent.name)[:100]
    clean_tags = []
    for tag in tags or []:
        tag = str(tag).strip().lstrip("#")[:60]
        if tag and tag not in clean_tags:
            clean_tags.append(tag)
    access_token = ensure_access_token(channel_id, base_dir=base_dir,
                                       http=http)
    size = video_path.stat().st_size
    metadata = {
        "snippet": {
            "title": title,
            "description": str(description or "")[:4900],
            "tags": clean_tags[:30],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    if publish_at:
        metadata["status"]["publishAt"] = publish_at
    log(f"YouTube upload shuru: {title} ({size / 1048576:.1f} MB, "
        f"{privacy}" + (f", schedule {publish_at}" if publish_at else "") + ")")
    status, headers, data = http("POST", UPLOAD_URL, {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(size),
    }, json.dumps(metadata).encode("utf-8"))
    if status not in (200, 201) or not headers.get("location"):
        raise _api_error(status, data, "upload shuru")
    session_url = headers["location"]

    offset, video_id = 0, None
    with video_path.open("rb") as handle:
        while offset < size:
            handle.seek(offset)
            chunk = handle.read(chunk_size)
            end = offset + len(chunk) - 1
            attempt = 0
            while True:
                attempt += 1
                try:
                    status, headers, data = http("PUT", session_url, {
                        "Authorization": f"Bearer {access_token}",
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    }, chunk)
                except (urllib.error.URLError, OSError):
                    status, headers, data = 503, {}, b""
                if status in (200, 201):
                    video_id = json.loads(
                        data.decode("utf-8", "ignore") or "{}").get("id")
                    offset = size
                    break
                if status == 308:  # Resume Incomplete — agla hissa bhejo
                    range_header = headers.get("range", "")
                    if "-" in range_header:
                        offset = int(range_header.rsplit("-", 1)[-1]) + 1
                    else:
                        offset = end + 1
                    break
                if status in (500, 502, 503, 504) and attempt < 4:
                    log("YouTube server busy hai, dobara koshish kar raha hoon…")
                    sleep(min(2 ** attempt, 10))
                    continue
                raise _api_error(status, data, "upload")
            pct = int(100 * min(offset, size) / size)
            log(f"YouTube upload {pct}% ho gaya…")
    if not video_id:
        raise YouTubeError("Upload mukammal hua lekin YouTube ne video ID "
                           "nahi di. YouTube Studio mein check kar lein ke "
                           "video aa gayi hai ya nahi, phir hi dobara "
                           "upload karein (duplicate se bachein).")
    log(f"YouTube upload mukammal: https://youtu.be/{video_id}")

    thumbnail_ok = False
    if thumbnail_path and Path(thumbnail_path).is_file():
        thumb = Path(thumbnail_path)
        ctype = "image/png" if thumb.suffix.lower() == ".png" else "image/jpeg"
        try:
            status, _h, data = http(
                "POST", THUMBNAIL_URL + urllib.parse.quote(video_id), {
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": ctype,
                }, thumb.read_bytes())
            thumbnail_ok = status in (200, 201)
            if not thumbnail_ok:
                log("Thumbnail YouTube par nahi lag saka (video upload ho "
                    "gayi hai). YouTube Studio se thumbnail laga lein. "
                    "Note: custom thumbnail ke liye channel phone-verified "
                    "hona chahiye.")
        except Exception:
            log("Thumbnail YouTube par nahi lag saka (video upload ho gayi "
                "hai). YouTube Studio se thumbnail laga lein.")
    return {
        "video_id": video_id,
        "url": f"https://youtu.be/{video_id}",
        "thumbnail_ok": thumbnail_ok,
        "privacy": privacy,
        "publish_at": publish_at,
        "title": title,
    }
