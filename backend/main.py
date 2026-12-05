import hashlib
import asyncio
import os
import threading
import time
import re
import sqlite3
from pathlib import Path
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from ytmusicapi import YTMusic
import yt_dlp

try:
    from JioSaavn import JioSaavnClient
    HAS_SAAVN = True
except Exception:
    HAS_SAAVN = False

APP_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = APP_DIR / "frontend"


def _user_data_dir() -> Path:
    """Where your library lives: your user folder, not the app folder, so updating or
    re-downloading Velvet never touches your likes, playlists and history."""
    import sys
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "Velvet"


def _default_db_path() -> Path:
    legacy = APP_DIR / "velvet.db"   # copies set up before this change keep using their database
    if legacy.exists():
        return legacy
    folder = _user_data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "velvet.db"


# Both can be overridden with environment variables (the test suite uses a temporary folder)
MUSIC_DIR = Path(os.environ.get("VELVET_MUSIC_DIR") or Path.home() / "Music" / "Velvet")
DB_PATH = Path(os.environ.get("VELVET_DB") or _default_db_path())

MUSIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Velvet Music Server")
# Only the Velvet page itself may call the API. With "*", any website open in your browser
# could read your library, delete downloads or trigger folder scans on this server.
# Add extra origins (comma-separated) via VELVET_ALLOWED_ORIGINS if you really need them.
ALLOWED_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    *[o.strip() for o in os.environ.get("VELVET_ALLOWED_ORIGINS", "").split(",") if o.strip()],
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)


# A website can point its own domain at 127.0.0.1 ("DNS rebinding") and then read this server as if it
# were the same site. Rejecting requests whose Host isn't this computer blocks that.
ALLOWED_HOSTS = {
    "127.0.0.1", "localhost", "[::1]",
    *[h.strip().lower() for h in os.environ.get("VELVET_ALLOWED_HOSTS", "").split(",") if h.strip()],
}


@app.middleware("http")
async def only_local_hosts(request: Request, call_next):
    host = (request.headers.get("host") or "").lower()
    hostname = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    if hostname not in ALLOWED_HOSTS:
        return Response(status_code=400, content="Unknown host")
    return await call_next(request)


@app.middleware("http")
async def block_cross_site_writes(request: Request, call_next):
    """CORS alone doesn't stop simple cross-site POST/DELETE requests from being *sent*.
    Reject state-changing requests whose Origin is another website."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin and origin != "null" and origin not in ALLOWED_ORIGINS:
            return Response(status_code=403, content="Cross-site request blocked")
    return await call_next(request)

# =====================================================================
# Phone mode: use Velvet from other devices on your Wi-Fi, with a password.
# Off unless Velvet is started in phone mode (Start-Velvet-Phone.bat sets VELVET_LAN=1).
# =====================================================================
LAN_MODE = os.environ.get("VELVET_LAN") == "1"
PORT = int(os.environ.get("VELVET_PORT", "8000"))
SESSION_COOKIE = "velvet_session"
SESSION_DAYS = 30
_login_failures: dict = {}   # ip -> [timestamps of failed logins]


def _lan_addresses() -> list:
    """This computer's addresses on the local network (what you type on your phone)."""
    import socket
    found = set()
    try:
        s_ = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s_.connect(("8.8.8.8", 80))  # picks the Wi-Fi interface; no packet is actually sent
        found.add(s_.getsockname()[0])
        s_.close()
    except OSError:
        pass
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith("127."))


LAN_ADDRESSES = _lan_addresses() if LAN_MODE else []
if LAN_MODE:
    ALLOWED_HOSTS.update(LAN_ADDRESSES)
    ALLOWED_ORIGINS.extend(f"http://{a}:{PORT}" for a in LAN_ADDRESSES)


# Headers added by reverse proxies and tunnel tools (ngrok, Cloudflare Tunnel, ...). Those tools run on
# this computer, so their visitors arrive from 127.0.0.1 too; these headers show they came from elsewhere.
_FORWARDING_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded",
                       "cf-connecting-ip", "cf-ray", "true-client-ip", "ngrok-trace-id")


def _is_local_client(request: Request) -> bool:
    """True only for requests made on this computer itself, never for anything relayed from outside."""
    host = request.client.host if request.client else ""
    if not (host in ("127.0.0.1", "::1", "localhost") or host.startswith("127.")):
        return False
    return not any(h in request.headers for h in _FORWARDING_HEADERS)


def _hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 300_000)
    return f"pbkdf2$300000${salt.hex()}${digest.hex()}"


def _check_password(password: str, stored: str) -> bool:
    import hmac
    try:
        _, iterations, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


def _sessions_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS lan_sessions (token_hash TEXT PRIMARY KEY, device TEXT, created REAL, last_seen REAL)")


def _session_valid(token: str) -> bool:
    if not token:
        return False
    th = hashlib.sha256(token.encode()).hexdigest()
    with sqlite3.connect(DB_PATH) as conn:
        _sessions_table(conn)
        row = conn.execute("SELECT created FROM lan_sessions WHERE token_hash = ?", (th,)).fetchone()
        if not row or time.time() - row[0] > SESSION_DAYS * 86400:
            return False
        conn.execute("UPDATE lan_sessions SET last_seen = ? WHERE token_hash = ?", (time.time(), th))
    return True


# Endpoints a phone may reach before logging in
_PUBLIC_PATHS = {"/login.html", "/api/login", "/favicon.ico"}
# Endpoints that only make sense on (or must only be used from) the computer running Velvet
_LOCAL_ONLY_PATHS = {"/api/lan/password", "/api/lan/sessions", "/api/open-folder", "/api/scan-local"}


@app.middleware("http")
async def phone_mode_guard(request: Request, call_next):
    if _is_local_client(request):
        return await call_next(request)
    path = request.url.path
    if not LAN_MODE:  # not in phone mode: only this computer may use Velvet
        return Response(status_code=403, content="Velvet only accepts connections from this computer")
    if path in _LOCAL_ONLY_PATHS:
        return Response(status_code=403, content="This can only be done on the computer running Velvet")
    if path in _PUBLIC_PATHS or _session_valid(request.cookies.get(SESSION_COOKIE, "")):
        return await call_next(request)
    if path.startswith("/api/"):
        return Response(status_code=401, content='{"detail":"Log in first"}', media_type="application/json")
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/login.html", status_code=302)


ytm = YTMusic()
_yt_local = threading.local()


def _yt() -> YTMusic:
    """A YTMusic client for the current thread; reusing it avoids re-creating sessions on every call."""
    client = getattr(_yt_local, "client", None)
    if client is None:
        client = _yt_local.client = type(ytm)()
    return client


class TTLCache:
    """Tiny in-memory cache with per-entry expiry (no extra dependency)."""

    def __init__(self, ttl: float, maxsize: int = 500):
        self.ttl, self.maxsize, self._d = ttl, maxsize, {}

    def get(self, key):
        item = self._d.get(key)
        if item is None:
            return None
        expires, value = item
        if time.monotonic() > expires:
            self._d.pop(key, None)
            return None
        return value

    def set(self, key, value, ttl: Optional[float] = None):
        if key not in self._d and len(self._d) >= self.maxsize:
            # make room by dropping the entry that expires soonest
            self._d.pop(min(self._d, key=lambda k: self._d[k][0]), None)
        self._d[key] = (time.monotonic() + (self.ttl if ttl is None else ttl), value)

    def pop(self, key):
        self._d.pop(key, None)

    def clear(self):
        self._d.clear()


# One shared HTTP client: reuses TCP/TLS connections instead of a fresh handshake per request.
_http_client: Optional[httpx.AsyncClient] = None


def http() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )
    return _http_client


@app.on_event("shutdown")
async def _close_http_client():
    if _http_client is not None:
        await _http_client.aclose()


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cover_cache (
                tid TEXT PRIMARY KEY,
                url TEXT,
                fetched_at REAL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS lyrics_cache (
                key TEXT PRIMARY KEY,
                synced INTEGER,
                lyrics TEXT,
                plain TEXT,
                fetched_at REAL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS downloads (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                artist TEXT,
                album TEXT,
                duration INTEGER,
                thumbnail TEXT,
                filepath TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                artist TEXT,
                thumbnail TEXT,
                played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                artist TEXT,
                thumbnail TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS playlists (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS playlist_tracks (
                playlist_id INTEGER,
                track_id TEXT,
                source TEXT,
                title TEXT,
                artist TEXT,
                thumbnail TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (playlist_id, track_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS play_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id TEXT,
                title TEXT,
                artist TEXT,
                thumbnail TEXT,
                played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)


init_db()


def migrate_playlist_positions():
    """Playlists used to be shown newest-first with no way to reorder. Add a position column,
    filled so the current order stays exactly as it was."""
    with sqlite3.connect(DB_PATH) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(playlist_tracks)")]
        if cols and "position" not in cols:
            conn.execute("ALTER TABLE playlist_tracks ADD COLUMN position INTEGER")
            for (pid,) in conn.execute("SELECT DISTINCT playlist_id FROM playlist_tracks").fetchall():
                ids = [r[0] for r in conn.execute(
                    "SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY added_at DESC", (pid,))]
                for pos, tid in enumerate(ids):
                    conn.execute("UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?", (pos, pid, tid))


migrate_playlist_positions()


def forget_lyrics_misses():
    """Lyrics now have a second source (YouTube Music). Songs that found nothing before get a fresh try."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM lyrics_cache WHERE COALESCE(lyrics, '') = '' AND COALESCE(plain, '') = ''")


forget_lyrics_misses()


def remove_duplicate_downloads():
    """A folder scan used to re-add Velvet's own downloads as "local" songs without covers, so they
    appeared twice. Keep the original entry (it has the cover); drop only the duplicate row, never the file."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""
                DELETE FROM downloads
                WHERE source = 'local'
                  AND filepath IN (SELECT filepath FROM downloads WHERE source != 'local')
            """)
    except sqlite3.OperationalError:
        pass  # brand-new database: tables are created on first use


remove_duplicate_downloads()


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()[:120]


def join_artists(names) -> str:
    """Join artist names, dropping duplicates ("A, A, A" -> "A") while keeping order."""
    if isinstance(names, str):
        names = names.split(",")
    seen, out = set(), []
    for n in names:
        n = (n or "").strip()
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return ", ".join(out) or "Unknown"


def upscale_thumb(url: str) -> str:
    if not url:
        return ""
    return re.sub(r"w\d+-h\d+", "w544-h544", url)


def get_local_file(track_id: str) -> Optional[Path]:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT filepath FROM downloads WHERE id = ?", (track_id,)).fetchone()
        if row and Path(row[0]).exists():
            return Path(row[0])
    return None


@app.get("/api/health")
def health():
    st = _resolve_stats
    return {
        "status": "ok",
        "saavn": HAS_SAAVN,
        "music_dir": str(MUSIC_DIR),
        "library_file": str(DB_PATH),
        "stream_lookups": {
            "done": st["count"],
            "failed": st["failures"],
            "avg_ms": round(st["total_ms"] / st["count"]) if st["count"] else None,
            "last_ms": st["last_ms"],
            "last_attempts": st["last_attempts"],
            "last_mode": st["last_mode"],
            "main_mode": _mode_name(*_preferred_attempt) if _preferred_attempt else None,
            "modes": {k: {"ok": v["ok"], "fail": v["fail"], "avg_ms": round(v["avg_ms"]) if v["avg_ms"] else None,
                  "usable": _mode_usable(_mode_from_name(k))}
              for k, v in _mode_stats.items()},
            "warmups_paused_s": max(0, round(_bot_block_until - time.time())),
            "warmups_last_10min": len(_warm_times),
            "cached_urls": len(_stream_cache._d),
            "warming_now": len(_warming),
        },
    }


@app.get("/api/search")
async def search(
    q: str = Query(..., min_length=1),
    source: str = Query("both", pattern="^(both|saavn|ytm)$"),
    limit: int = Query(15, ge=1, le=30),
    warm: int = Query(3, ge=0, le=5),  # how many top results to get ready for instant play
):
    cache_key = (q.strip().lower(), source, limit)
    cached = _search_cache.get(cache_key)
    if cached is None:
        cached = await _run_search(q, source, limit)
        if cached:  # don't remember an empty/failed search
            _search_cache.set(cache_key, cached)
    # "downloaded" can change at any time, so it is never served from the cache
    results = [{**t, "downloaded": get_local_file(t["id"]) is not None} for t in cached]
    if warm:
        warm_streams([t["id"] for t in results], limit=warm)
    return {"query": q, "count": len(results), "results": results}


_search_cache = TTLCache(ttl=10 * 60, maxsize=300)


async def _run_search(q: str, source: str, limit: int) -> list:
    async def saavn_part():
        results = []
        if source not in ("both", "saavn") or not HAS_SAAVN:
            return results
        try:
            async with JioSaavnClient() as client:
                songs = await client.search_songs(q, limit=limit)
                for s in songs or []:
                    sid = str(s.get("id", ""))
                    if not sid:
                        continue
                    results.append({
                        "id": f"saavn_{sid}",
                        "raw_id": sid,
                        "source": "saavn",
                        "title": s.get("name") or s.get("song") or s.get("title", "Unknown"),
                        "artist": join_artists(s.get("primaryArtists") or s.get("primary_artists") or ""),
                        "album": s.get("album", {}).get("name", "") if isinstance(s.get("album"), dict) else str(s.get("album", "")),
                        "duration": int(s.get("duration", 0) or 0),
                        "thumbnail": s.get("image")[-1]["url"] if isinstance(s.get("image"), list) and s.get("image") else str(s.get("image", "")),
                    })
        except Exception as e:
            print(f"[Saavn search error]: {e}")
        return results

    async def ytm_part():
        results = []
        if source not in ("both", "ytm"):
            return results
        try:
            yt_res = await asyncio.to_thread(ytm.search, q, filter="songs", limit=limit)
            for item in yt_res or []:
                vid = item.get("videoId")
                if not vid:
                    continue
                artists = join_artists(a["name"] for a in item.get("artists", []))
                thumbs = item.get("thumbnails", [])
                thumb = upscale_thumb(thumbs[-1]["url"] if thumbs else "")
                results.append({
                    "id": f"ytm_{vid}",
                    "raw_id": vid,
                    "source": "ytm",
                    "title": item.get("title", "Unknown"),
                    "artist": artists,
                    "album": item.get("album", {}).get("name", "") if item.get("album") else "",
                    "duration": item.get("duration_seconds", 0) or 0,
                    "thumbnail": thumb,
                })
        except Exception as e:
            print(f"[YTM search error]: {e}")
        return results

    saavn_results, ytm_results = await asyncio.gather(saavn_part(), ytm_part())
    return saavn_results + ytm_results


# ---------- yt-dlp lookup tuning ----------
# A lookup is: fetch YouTube's player data -> pick the best audio format -> check the CDN accepts it.
# "fast" mode skips the watch-page download, client-config requests and DASH/HLS manifests, which
# Velvet doesn't need for a single audio URL. If fast mode fails, the full lookup runs as a fallback.
#
# Each (client, fast/full) combination is a "mode". The server tracks how fast and reliable every mode
# is, uses the best one for your clicks, and occasionally tries an untested/slower-looking mode during
# BACKGROUND warm-ups only, so you never wait for an experiment. A mode that fails twice (or hits
# YouTube's "confirm you're not a bot" check) is dropped, and a bot check also pauses background
# warm-ups for a while so Velvet doesn't look like a bot.
_YT_CLIENTS = [None, ["mweb"], ["android_vr"]]
_MODE_MAX_FAILS = 2
_EXPLORE_EVERY = 6           # one experiment per this many background lookups
_SWITCH_IF_FASTER = 0.8      # switch the main mode when another averages 20 % faster
_BOT_COOLDOWN = 15 * 60      # seconds to pause background warm-ups after a bot check
_PREF_FILE = DB_PATH.parent / "velvet_ytdlp_pref.json"  # remembers the working mode across restarts


_MODE_RETRY_AFTER = 24 * 3600  # a dropped mode gets another chance after a day


def _load_tuning():
    try:
        import json
        d = json.loads(_PREF_FILE.read_text())
        pref = (d.get("client"), bool(d.get("fast"))) if "client" in d else None
        return pref, dict(d.get("modes") or {})
    except Exception:
        return None, {}


def _save_tuning():
    try:
        import json
        pref = _preferred_attempt
        _PREF_FILE.write_text(json.dumps({
            **({"client": pref[0], "fast": pref[1]} if pref else {}),
            "modes": _mode_stats,
        }))
    except Exception:
        pass


def _save_preferred_attempt(_attempt=None):
    _save_tuning()


# best known mode (tried first for every click) + per-mode stats, kept across restarts
_preferred_attempt, _mode_stats = _load_tuning()
_bot_block_until = 0.0
_background_lookups = 0
_thread_state = threading.local()  # yt-dlp objects aren't thread-safe, so one set per worker thread
_resolve_stats = {"count": 0, "failures": 0, "total_ms": 0.0, "last_ms": None, "last_attempts": None, "last_mode": None}


def _ydl_options(client, fast: bool) -> dict:
    opts = {
        "format": "bestaudio/best",
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 12,
        "retries": 2,
        "noplaylist": True,
        "skip_download": True,
    }
    yt_args = {}
    if client:
        yt_args["player_client"] = client
    if fast:
        yt_args["player_skip"] = ["webpage", "configs"]
        yt_args["skip"] = ["dash", "hls", "translated_subs"]
    if yt_args:
        opts["extractor_args"] = {"youtube": yt_args}
    return opts


def _ydl(client, fast: bool):
    """Reuse YoutubeDL objects (per thread) so player/signature work stays cached in memory."""
    cache = getattr(_thread_state, "ydl", None)
    if cache is None:
        cache = _thread_state.ydl = {}
    key = (tuple(client) if client else None, fast)
    if key not in cache:
        cache[key] = yt_dlp.YoutubeDL(_ydl_options(client, fast))
    return cache[key]


def _probe_client() -> httpx.Client:
    c = getattr(_thread_state, "probe", None)
    if c is None:
        c = _thread_state.probe = httpx.Client(follow_redirects=True, timeout=6.0)
    return c


def _mode_name(client, fast) -> str:
    return f"{(client or ['default'])[0]} {'fast' if fast else 'full'}"


def _mode_usable(mode) -> bool:
    st = _mode_stats.get(_mode_name(*mode))
    if not st or st["fail"] < _MODE_MAX_FAILS or st["ok"] > st["fail"] * 3:
        return True
    return time.time() - st.get("last_fail", 0) > _MODE_RETRY_AFTER


def _note_mode(mode, ok: bool, ms: float = 0.0, bot: bool = False):
    st = _mode_stats.setdefault(_mode_name(*mode), {"ok": 0, "fail": 0, "avg_ms": None})
    if ok:
        st["ok"] += 1
        # moving average, so one slow lookup doesn't dominate
        st["avg_ms"] = ms if st["avg_ms"] is None else 0.7 * st["avg_ms"] + 0.3 * ms
    else:
        if st["fail"] >= _MODE_MAX_FAILS and time.time() - st.get("last_fail", 0) > _MODE_RETRY_AFTER:
            st["fail"] = 0  # this was its retry after a day: start counting afresh
        st["fail"] += _MODE_MAX_FAILS if bot else 1
        st["last_fail"] = time.time()
    if not ok or st["ok"] <= 3 or st["ok"] % 10 == 0:
        _save_tuning()  # write occasionally, not on every lookup


# Fast (shortcut) lookups triggered YouTube's bot check or failed for every client on this
# connection (measured 2026-12-05), so they're off unless VELVET_FAST_LOOKUPS=1 is set.
FAST_LOOKUPS = os.environ.get("VELVET_FAST_LOOKUPS") == "1"


def _all_modes() -> list:
    # The default (web) client needs the watch page YouTube's bot check relies on, so "default fast"
    # is never used, even when fast lookups are enabled.
    return [(c, f) for c in _YT_CLIENTS for f in (True, False)
            if (c is not None or not f) and (FAST_LOOKUPS or not f)]


def _mode_from_name(name: str):
    client, kind = name.split()
    return (None if client == "default" else [client], kind == "fast")


def _resolve_attempt_order(explore: bool = False) -> list:
    usable = [m for m in _all_modes() if _mode_usable(m)]
    # full lookups are the safety net: keep them at the end even if they failed before
    order = usable + [m for m in _all_modes() if m not in usable and not m[1]]
    if _preferred_attempt in order:
        order.remove(_preferred_attempt)
        order.insert(0, _preferred_attempt)
    if explore:
        untested = [m for m in usable if _mode_name(*m) not in _mode_stats and m != _preferred_attempt]
        if untested:
            # prefer trying fast modes first: they're the ones that can be quicker
            candidate = sorted(untested, key=lambda m: not m[1])[0]
            order.remove(candidate)
            order.insert(0, candidate)
    return order


def _maybe_switch_preferred(mode):
    """Make `mode` the main mode if it's clearly faster than the current one (or there is none)."""
    global _preferred_attempt
    if mode == _preferred_attempt:
        return
    cur = _mode_stats.get(_mode_name(*_preferred_attempt)) if _preferred_attempt else None
    new = _mode_stats.get(_mode_name(*mode))
    if (not cur or not cur["avg_ms"] or not _mode_usable(_preferred_attempt)
            or (new and new["avg_ms"] is not None and new["avg_ms"] < cur["avg_ms"] * _SWITCH_IF_FASTER)):
        _preferred_attempt = mode
        _save_preferred_attempt(mode)
        print(f"[resolve] main mode is now: {_mode_name(*mode)}")


def _is_bot_check(err: Exception) -> bool:
    msg = str(err).lower()
    return "not a bot" in msg or "confirm you" in msg or "sign in to confirm" in msg


def _record_resolve(t0: float, attempts: int, client, fast, failed: bool = False):
    ms = (time.perf_counter() - t0) * 1000
    st = _resolve_stats
    st["last_ms"], st["last_attempts"] = round(ms), attempts
    if failed:
        st["failures"] += 1
        return
    st["count"] += 1
    st["total_ms"] += ms
    st["last_mode"] = _mode_name(client, fast)
    print(f"[resolve] {ms:.0f} ms via {st['last_mode']} ({attempts} attempt{'s' if attempts > 1 else ''})")


async def resolve_stream_url(track_id: str, explore: bool = False) -> str:
    if track_id.startswith("saavn_") and HAS_SAAVN:
        raw_id = track_id.replace("saavn_", "", 1)
        async with JioSaavnClient() as client:
            song = await client.get_song(raw_id)
            if isinstance(song, list) and song:
                song = song[0]
            urls = song.get("downloadUrl") or song.get("media_url")
            if isinstance(urls, list) and urls:
                return urls[-1].get("url") or urls[-1].get("link")
            if isinstance(urls, str):
                return urls

    if track_id.startswith("ytm_"):
        vid = track_id.replace("ytm_", "", 1)

        def extract():
            global _bot_block_until
            t0 = time.perf_counter()
            attempts = _resolve_attempt_order(explore=explore)
            last_err = None
            for n, (client, fast) in enumerate(attempts, 1):
                t_mode = time.perf_counter()
                try:
                    info = _ydl(client, fast).extract_info(f"https://music.youtube.com/watch?v={vid}", download=False)
                    url = info.get("url") if info else None
                    if not url:
                        raise RuntimeError("no audio URL in response")
                    hdrs = dict(info.get("http_headers") or {"User-Agent": "Mozilla/5.0"})
                    # Verify the CDN actually allows streaming this URL (not 403)
                    pr = _probe_client().get(url, headers={**hdrs, "Range": "bytes=0-1"})
                    if pr.status_code not in (200, 206):
                        raise RuntimeError(f"CDN returned HTTP {pr.status_code}")
                    _note_mode((client, fast), ok=True, ms=(time.perf_counter() - t_mode) * 1000)
                    _maybe_switch_preferred((client, fast))
                    if not hasattr(resolve_stream_url, "headers"):
                        resolve_stream_url.headers = {}
                    resolve_stream_url.headers[url] = hdrs
                    _record_resolve(t0, n, client, fast)
                    return url
                except Exception as e:
                    bot = _is_bot_check(e)
                    last_err = f"{_mode_name(client, fast)}: {e}"
                    _note_mode((client, fast), ok=False, bot=bot)
                    if bot:
                        _bot_block_until = time.time() + _BOT_COOLDOWN
                        print(f"[resolve] YouTube bot check on {_mode_name(client, fast)}; "
                              f"dropping that mode and pausing background warm-ups for {_BOT_COOLDOWN // 60} min")
            _record_resolve(t0, len(attempts), None, None, failed=True)
            raise HTTPException(status_code=502, detail=f"Stream unavailable: {last_err}")

        return await asyncio.to_thread(extract)

    raise HTTPException(status_code=404, detail="Unable to resolve stream URL")


# Resolving a YouTube stream with yt-dlp takes 5-15 s. Before this cache it ran on EVERY request,
# including each Range request the browser sends when you seek. Resolved URLs stay valid for hours.
_stream_cache = TTLCache(ttl=30 * 60, maxsize=300)
_resolve_locks: dict = {}
_background_tasks: set = set()


def _stream_url_ttl(url: str) -> float:
    """googlevideo URLs carry expire=<unix time>; keep them until 5 min before that (max 5 h)."""
    m = re.search(r"[?&]expire=(\d+)", url)
    if m:
        return max(60.0, min(int(m.group(1)) - time.time() - 300, 5 * 3600))
    return 30 * 60


_foreground_lookups = 0


async def get_stream_source(track_id: str, force: bool = False, background: bool = False):
    """Return (url, headers) for a track, resolving at most once even if several requests arrive together."""
    if not force:
        hit = _stream_cache.get(track_id)
        if hit:
            return hit
    lock = _resolve_locks.setdefault(track_id, asyncio.Lock())
    async with lock:
        if not force:
            hit = _stream_cache.get(track_id)
            if hit:  # another request resolved it while we waited
                return hit
        if background:
            global _background_lookups
            _background_lookups += 1
            explore = _background_lookups % _EXPLORE_EVERY == 1  # 1st, 7th, 13th ... background lookup
            url = await resolve_stream_url(track_id, explore=explore) if explore else await resolve_stream_url(track_id)
        else:
            global _foreground_lookups
            _foreground_lookups += 1
            try:
                url = await resolve_stream_url(track_id)
            finally:
                _foreground_lookups -= 1
        stash = getattr(resolve_stream_url, "headers", {})
        headers = dict(stash.pop(url, None) or {"User-Agent": "Mozilla/5.0"})
        _stream_cache.set(track_id, (url, headers), ttl=_stream_url_ttl(url))
    _resolve_locks.pop(track_id, None)
    return url, headers


# Get stream URLs ready for tracks the user is likely to press (top of Home, top search results,
# hovered cards). At most 2 lookups run at once in the background so playback is never starved.
_warm_sem = asyncio.Semaphore(1)  # one background lookup at a time: parallel ones slowed every lookup 2-5x
_warming: set = set()
_WARM_MAX_PENDING = 24
_WARM_BUDGET = 20            # at most this many background lookups ...
_WARM_WINDOW = 10 * 60       # ... per 10 minutes, to keep request volume to YouTube modest
_warm_times: list = []


def _warm_allowed() -> bool:
    now = time.time()
    if now < _bot_block_until:
        return False
    while _warm_times and now - _warm_times[0] > _WARM_WINDOW:
        _warm_times.pop(0)
    return len(_warm_times) < _WARM_BUDGET


def warm_streams(track_ids, limit: int):
    picked = 0
    for tid in track_ids:
        if picked >= limit or len(_warming) >= _WARM_MAX_PENDING:
            break
        if not tid or not str(tid).startswith(("ytm_", "saavn_")):
            continue
        picked += 1
        if tid in _warming or _stream_cache.get(tid) or get_local_file(tid):
            continue
        if not _warm_allowed():
            break
        _warm_times.append(time.time())
        _warming.add(tid)
        task = asyncio.create_task(_warm_one(tid))
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)


async def _warm_one(tid: str):
    try:
        async with _warm_sem:
            # never compete with a song the user actually clicked
            while _foreground_lookups > 0:
                await asyncio.sleep(0.25)
            if not _stream_cache.get(tid) and time.time() >= _bot_block_until:
                await get_stream_source(tid, background=True)
    except Exception as e:
        print(f"[warm] {tid}: {e}")
    finally:
        _warming.discard(tid)


@app.post("/api/prefetch/{track_id}")
async def prefetch_stream(track_id: str):
    """Resolve the next track's stream in the background so skipping to it starts instantly."""
    if get_local_file(track_id) or _stream_cache.get(track_id):
        return {"status": "ready"}
    warm_streams([track_id], limit=1)
    return {"status": "queued"}


@app.get("/api/stream/{track_id}")
async def stream_track(track_id: str, request: Request):
    local_path = get_local_file(track_id)
    if local_path:
        return FileResponse(local_path, headers={"Cache-Control": "no-store"})

    client = http()

    browser_range = request.headers.get("range")

    async def open_upstream(force: bool = False):
        url, base_headers = await get_stream_source(track_id, force=force)
        headers = dict(base_headers)
        # YouTube's CDN answers plain GETs slowly (~2 s to first byte) but byte-range requests
        # fast (~0.2 s), so always ask for a range, even when the browser didn't.
        headers["Range"] = browser_range or "bytes=0-"
        return await client.send(client.build_request("GET", url, headers=headers), stream=True)

    r = await open_upstream()
    if r.status_code in (403, 410):  # cached URL expired or was revoked: resolve again once
        await r.aclose()
        _stream_cache.pop(track_id)
        r = await open_upstream(force=True)

    resp_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-store",
        "Content-Type": r.headers.get("content-type", "audio/webm"),
    }
    status = r.status_code
    if "content-length" in r.headers:
        resp_headers["Content-Length"] = r.headers["content-length"]
    if browser_range:
        if "content-range" in r.headers:
            resp_headers["Content-Range"] = r.headers["content-range"]
    elif status == 206:
        # We added the range ourselves, so answer the browser like a normal full download
        status = 200

    async def iter_stream():
        try:
            async for chunk in r.aiter_bytes(chunk_size=65536):
                yield chunk
        finally:
            await r.aclose()  # the shared client stays open for the next request

    return StreamingResponse(iter_stream(), status_code=status, headers=resp_headers)


@app.post("/api/download/{track_id}")
async def download_track(
    track_id: str,
    title: str = Query("Unknown"),
    artist: str = Query("Unknown"),
    album: str = Query(""),
    duration: int = Query(0),
    thumbnail: str = Query(""),
):
    return await _download(track_id, title, artist, album, duration, thumbnail)


async def _download(track_id: str, title: str, artist: str, album: str = "", duration: int = 0, thumbnail: str = ""):
    existing = get_local_file(track_id)
    if existing:
        return {"status": "already_downloaded", "id": track_id, "filepath": str(existing)}

    safe_name = sanitize_filename(f"{artist} - {title}")
    source = "saavn" if track_id.startswith("saavn_") else "ytm"

    try:
        if source == "ytm":
            vid = track_id.replace("ytm_", "", 1)
            out_tmpl = str(MUSIC_DIR / f"{safe_name}.%(ext)s")
            final_path = str(MUSIC_DIR / f"{safe_name}.m4a")
            ydl_opts = {
                "format": "bestaudio/best",
                "outtmpl": out_tmpl,
                "retries": 10,
                "fragment_retries": 10,
                "writethumbnail": True,  # cover art goes inside the file, so other music apps show it too
                "postprocessors": [
                    {"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "0"},
                    {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                    {"key": "FFmpegMetadata", "add_metadata": True},
                    {"key": "EmbedThumbnail", "already_have_thumbnail": False},
                ],
                "postprocessor_args": {"ffmpeg": ["-movflags", "+faststart"]},
                "quiet": False,
                "no_warnings": False,
            }

            def run_dl():
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.extract_info(f"https://music.youtube.com/watch?v={vid}", download=True)
                    return final_path

            filepath = await asyncio.to_thread(run_dl)
        else:
            url = await resolve_stream_url(track_id)
            ext = "m4a" if ".mp4" in url or ".m4a" in url else "mp3"
            filepath = str(MUSIC_DIR / f"{safe_name}.{ext}")
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.get(url)
                r.raise_for_status()
                Path(filepath).write_bytes(r.content)

        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                """INSERT OR REPLACE INTO downloads
                   (id, source, title, artist, album, duration, thumbnail, filepath)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (track_id, source, title, artist, album, duration, thumbnail, filepath),
            )
        return {"status": "downloaded", "id": track_id, "filepath": filepath}
    except Exception as e:
        print(f"[DOWNLOAD ERROR] {track_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =====================================================================
# Recommendations: YouTube Music's own "radio" (songs similar to a song)
# =====================================================================
_radio_cache = TTLCache(ttl=30 * 60, maxsize=200)


def _track_from_ytm(item: dict) -> Optional[dict]:
    vid = item.get("videoId")
    if not vid:
        return None
    thumbs = item.get("thumbnail") or item.get("thumbnails") or []
    if isinstance(thumbs, dict):
        thumbs = thumbs.get("thumbnails", [])
    album = item.get("album")
    return {
        "id": f"ytm_{vid}",
        "raw_id": vid,
        "source": "ytm",
        "title": item.get("title", "Unknown"),
        "artist": join_artists(a.get("name", "") for a in (item.get("artists") or [])),
        "album": album.get("name", "") if isinstance(album, dict) else "",
        "duration": item.get("duration_seconds") or 0,
        "thumbnail": upscale_thumb(thumbs[-1]["url"]) if thumbs else "",
    }


async def _video_id_for(track_id: str, title: str = "", artist: str = "") -> Optional[str]:
    """Radio needs a YouTube video id. Saavn and local songs are matched by title and artist."""
    if track_id.startswith("ytm_"):
        return track_id[4:]
    if not title:
        with sqlite3.connect(DB_PATH) as conn:
            row = (conn.execute("SELECT title, artist FROM downloads WHERE id = ?", (track_id,)).fetchone()
                   or conn.execute("SELECT title, artist FROM history WHERE id = ?", (track_id,)).fetchone())
        if row:
            title, artist = row
    if not title:
        return None
    query = f"{title} {artist}" if artist and artist != "Local File" else title
    results = await asyncio.to_thread(lambda: _yt().search(query, filter="songs", limit=1))
    return (results or [{}])[0].get("videoId")


async def song_radio(track_id: str, title: str = "", artist: str = "", limit: int = 25) -> list:
    cached = _radio_cache.get(track_id)
    if cached is not None:
        return cached[:limit]
    vid = await _video_id_for(track_id, title, artist)
    if not vid:
        return []
    data = await asyncio.to_thread(lambda: _yt().get_watch_playlist(videoId=vid, limit=max(limit, 25), radio=True))
    tracks = [t for t in (_track_from_ytm(i) for i in (data or {}).get("tracks", [])) if t]
    tracks = [t for t in tracks if t["raw_id"] != vid]  # the radio starts with the song itself
    if tracks:
        _radio_cache.set(track_id, tracks)
    return tracks[:limit]


@app.get("/api/radio/{track_id}")
async def get_radio(track_id: str, title: str = "", artist: str = "", limit: int = Query(25, ge=1, le=50)):
    try:
        tracks = await song_radio(track_id, title, artist, limit)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Couldn't get similar songs: {e}")
    with_flags = [{**t, "downloaded": get_local_file(t["id"]) is not None} for t in tracks]
    if with_flags:
        warm_streams([with_flags[0]["id"]], limit=1)  # the first song is the one played next
    return {"seed": track_id, "tracks": with_flags}


_browse_cache = TTLCache(ttl=60 * 60, maxsize=100)


def _best_thumb(item: dict) -> str:
    thumbs = item.get("thumbnails") or item.get("thumbnail") or []
    if isinstance(thumbs, dict):
        thumbs = thumbs.get("thumbnails", [])
    return upscale_thumb(thumbs[-1]["url"]) if thumbs else ""


@app.get("/api/search/artists")
async def search_artists(q: str = Query(..., min_length=1), limit: int = Query(8, ge=1, le=20)):
    key = ("artists", q.strip().lower(), limit)
    if (hit := _browse_cache.get(key)) is not None:
        return {"results": hit}
    res = await asyncio.to_thread(lambda: _yt().search(q, filter="artists", limit=limit))
    out = [{"id": a["browseId"], "name": a.get("artist") or a.get("title") or "Unknown", "thumbnail": _best_thumb(a)}
           for a in (res or []) if a.get("browseId")][:limit]
    if out:
        _browse_cache.set(key, out)
    return {"results": out}


@app.get("/api/search/albums")
async def search_albums(q: str = Query(..., min_length=1), limit: int = Query(8, ge=1, le=20)):
    key = ("albums", q.strip().lower(), limit)
    if (hit := _browse_cache.get(key)) is not None:
        return {"results": hit}
    res = await asyncio.to_thread(lambda: _yt().search(q, filter="albums", limit=limit))
    out = [{"id": a["browseId"], "title": a.get("title", "Unknown"),
            "artist": join_artists(x.get("name", "") for x in (a.get("artists") or [])),
            "year": a.get("year") or "", "thumbnail": _best_thumb(a)}
           for a in (res or []) if a.get("browseId")][:limit]
    if out:
        _browse_cache.set(key, out)
    return {"results": out}


@app.get("/api/artist/{browse_id}")
async def artist_page(browse_id: str):
    if (hit := _browse_cache.get(("artist", browse_id))) is not None:
        return hit
    try:
        a = await asyncio.to_thread(lambda: _yt().get_artist(browse_id))
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Couldn't load that artist: {e}")
    songs = [t for t in (_track_from_ytm(i) for i in ((a.get("songs") or {}).get("results") or [])) if t]
    albums = [{"id": x["browseId"], "title": x.get("title", ""), "year": x.get("year") or "", "thumbnail": _best_thumb(x)}
              for x in ((a.get("albums") or {}).get("results") or []) if x.get("browseId")]
    singles = [{"id": x["browseId"], "title": x.get("title", ""), "year": x.get("year") or "", "thumbnail": _best_thumb(x)}
               for x in ((a.get("singles") or {}).get("results") or []) if x.get("browseId")]
    page = {"id": browse_id, "name": a.get("name", "Unknown"), "thumbnail": _best_thumb(a),
            "description": (a.get("description") or "")[:400], "songs": songs, "albums": albums + singles}
    _browse_cache.set(("artist", browse_id), page)
    return page


@app.get("/api/album/{browse_id}")
async def album_page(browse_id: str):
    if (hit := _browse_cache.get(("album", browse_id))) is not None:
        return hit
    try:
        a = await asyncio.to_thread(lambda: _yt().get_album(browse_id))
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Couldn't load that album: {e}")
    cover = _best_thumb(a)
    tracks = []
    for i in a.get("tracks") or []:
        t = _track_from_ytm(i)
        if t:
            t["thumbnail"] = t["thumbnail"] or cover   # album tracks share the album cover
            t["album"] = t["album"] or a.get("title", "")
            tracks.append(t)
    page = {"id": browse_id, "title": a.get("title", "Unknown"),
            "artist": join_artists(x.get("name", "") for x in (a.get("artists") or [])),
            "year": a.get("year") or "", "thumbnail": cover, "tracks": tracks}
    _browse_cache.set(("album", browse_id), page)
    return page


@app.get("/api/artist-by-name")
async def artist_by_name(name: str = Query(..., min_length=1)):
    """Used when you click an artist's name: finds their page from the (first) name."""
    first = name.split(",")[0].split("&")[0].strip()
    res = (await search_artists(first, 1))["results"]
    if not res:
        raise HTTPException(status_code=404, detail=f"Couldn't find an artist page for {first}")
    return res[0]


_for_you_cache = TTLCache(ttl=20 * 60, maxsize=4)


@app.get("/api/for-you")
async def for_you(limit: int = Query(30, ge=5, le=60)):
    """A personal mix: radio from the songs you play most and like, minus what you just heard."""
    with sqlite3.connect(DB_PATH) as conn:
        top = conn.execute("""
            SELECT track_id, title, artist, COUNT(*) AS plays FROM play_log
            WHERE played_at >= datetime('now', '-30 days')
            GROUP BY track_id HAVING plays >= 2 ORDER BY plays DESC LIMIT 6
        """).fetchall()
        liked = conn.execute("SELECT id, title, artist FROM favorites ORDER BY added_at DESC LIMIT 6").fetchall()
        recent_ids = {r[0] for r in conn.execute(
            "SELECT track_id FROM play_log ORDER BY played_at DESC LIMIT 60").fetchall()}

    # up to 4 seeds: alternate between most-played and recently liked, one song per artist
    seeds, seen_artists = [], set()
    for row in [x for pair in zip(top, liked) for x in pair] + list(top) + list(liked):
        tid, title, artist = row[0], row[1], row[2]
        key = (artist or "").split(",")[0].strip().lower()
        if key in seen_artists or any(s[0] == tid for s in seeds):
            continue
        seen_artists.add(key)
        seeds.append((tid, title, artist))
        if len(seeds) == 4:
            break
    if not seeds:
        return {"title": "Made for you", "subtitle": "Play or like a few songs and this mix fills itself", "seeds": [], "tracks": []}

    cache_key = tuple(s[0] for s in seeds)
    mixed = _for_you_cache.get(cache_key)
    if mixed is None:
        radios = await asyncio.gather(*(song_radio(tid, title, artist, 20) for tid, title, artist in seeds),
                                      return_exceptions=True)
        radios = [r for r in radios if isinstance(r, list)]
        seed_ids = set(cache_key)
        mixed = [t for t in _interleave(radios, 80) if t["id"] not in seed_ids]
        if mixed:
            _for_you_cache.set(cache_key, mixed)
    fresh = [t for t in mixed if t["id"] not in recent_ids] or mixed  # prefer songs you haven't just heard
    tracks = [{**t, "downloaded": get_local_file(t["id"]) is not None} for t in fresh[:limit]]
    names = [s[2].split(",")[0].strip() for s in seeds if s[2] and s[2] != "Local File"]
    subtitle = f"Based on {', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else (
        f"Based on {names[0]}" if names else "Based on what you play")
    if tracks:
        warm_streams([tracks[0]["id"]], limit=1)
    return {"title": "Made for you", "subtitle": subtitle, "seeds": [s[0] for s in seeds], "tracks": tracks}


# =====================================================================
# Settings stored on the server + automatic downloads of liked songs
# =====================================================================
def _get_setting(key: str, default: str = "") -> str:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def _set_setting(key: str, value: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))


_auto_dl_queue: list = []         # track dicts waiting to be downloaded
_auto_dl_state = {"running": False, "current": None, "done": 0, "failed": 0}
AUTO_DL_PAUSE = 20                # seconds between downloads, to stay gentle with YouTube


def _auto_download_enabled() -> bool:
    return _get_setting("auto_download_likes", "0") == "1"


def queue_auto_download(tracks):
    queued_ids = {t["id"] for t in _auto_dl_queue}
    for t in tracks:
        tid = t.get("id", "")
        if not tid.startswith(("ytm_", "saavn_")) or tid in queued_ids or get_local_file(tid):
            continue
        _auto_dl_queue.append(t)
        queued_ids.add(tid)
    if _auto_dl_queue and not _auto_dl_state["running"]:
        task = asyncio.create_task(_auto_download_worker())
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)


async def _auto_download_worker():
    _auto_dl_state["running"] = True
    try:
        while _auto_dl_queue and _auto_download_enabled():
            if time.time() < _bot_block_until:  # YouTube asked us to slow down
                await asyncio.sleep(60)
                continue
            while _foreground_lookups > 0:      # never slow down a song you just clicked
                await asyncio.sleep(1)
            t = _auto_dl_queue.pop(0)
            _auto_dl_state["current"] = t.get("title")
            try:
                await _download(t["id"], t.get("title") or "Unknown", t.get("artist") or "Unknown",
                                t.get("album") or "", int(t.get("duration") or 0), t.get("thumbnail") or "")
                _auto_dl_state["done"] += 1
            except Exception as e:
                _auto_dl_state["failed"] += 1
                print(f"[auto-download] {t.get('title')}: {e}")
            _auto_dl_state["current"] = None
            if _auto_dl_queue:
                await asyncio.sleep(AUTO_DL_PAUSE)
    finally:
        _auto_dl_state["running"] = False
        _auto_dl_state["current"] = None


def _liked_not_downloaded() -> list:
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM favorites ORDER BY added_at DESC").fetchall()]
    return [r for r in rows if not get_local_file(r["id"])]


@app.get("/api/auto-download")
def auto_download_status():
    return {
        "enabled": _auto_download_enabled(),
        "queued": len(_auto_dl_queue),
        "current": _auto_dl_state["current"],
        "done": _auto_dl_state["done"],
        "failed": _auto_dl_state["failed"],
        "liked_not_downloaded": len(_liked_not_downloaded()),
    }


@app.post("/api/auto-download")
async def set_auto_download(payload: dict):
    enabled = bool(payload.get("enabled"))
    _set_setting("auto_download_likes", "1" if enabled else "0")
    if enabled:
        queue_auto_download(_liked_not_downloaded())   # catch up on songs liked earlier
    else:
        _auto_dl_queue.clear()
    return auto_download_status()


# ---------- phone mode endpoints ----------
@app.get("/api/lan")
def lan_status(request: Request):
    local = _is_local_client(request)
    info = {"enabled": LAN_MODE, "on_this_computer": local,
            "has_password": bool(_get_setting("lan_password_hash"))}
    if local:
        info["addresses"] = [f"http://{a}:{PORT}" for a in LAN_ADDRESSES]
        with sqlite3.connect(DB_PATH) as conn:
            _sessions_table(conn)
            info["signed_in_devices"] = conn.execute(
                "SELECT COUNT(*) FROM lan_sessions WHERE created > ?", (time.time() - SESSION_DAYS * 86400,)).fetchone()[0]
    return info


@app.post("/api/lan/password")
def set_lan_password(payload: dict):
    password = payload.get("password") or ""
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Use at least 8 characters")
    _set_setting("lan_password_hash", _hash_password(password))
    with sqlite3.connect(DB_PATH) as conn:  # a new password signs out every phone
        _sessions_table(conn)
        conn.execute("DELETE FROM lan_sessions")
    return {"status": "saved"}


@app.delete("/api/lan/sessions")
def sign_out_all_devices():
    with sqlite3.connect(DB_PATH) as conn:
        _sessions_table(conn)
        n = conn.execute("DELETE FROM lan_sessions").rowcount
    return {"signed_out": n}


@app.post("/api/login")
def lan_login(payload: dict, request: Request):
    ip = request.client.host if request.client else "?"
    now = time.time()
    recent = [t for t in _login_failures.get(ip, []) if now - t < 600]
    if len(recent) >= 5:
        raise HTTPException(status_code=429, detail="Too many wrong passwords. Try again in 10 minutes.")
    stored = _get_setting("lan_password_hash")
    if not stored:
        raise HTTPException(status_code=403, detail="Set a password in Velvet's Settings on your computer first")
    if not _check_password(payload.get("password") or "", stored):
        _login_failures[ip] = recent + [now]
        raise HTTPException(status_code=401, detail="Wrong password")
    _login_failures.pop(ip, None)
    import secrets
    token = secrets.token_urlsafe(32)
    with sqlite3.connect(DB_PATH) as conn:
        _sessions_table(conn)
        conn.execute("INSERT INTO lan_sessions (token_hash, device, created, last_seen) VALUES (?, ?, ?, ?)",
                     (hashlib.sha256(token.encode()).hexdigest(), request.headers.get("user-agent", "")[:120], now, now))
    from fastapi.responses import JSONResponse
    resp = JSONResponse({"status": "ok"})
    resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict")
    return resp


@app.post("/api/logout")
def lan_logout(request: Request):
    token = request.cookies.get(SESSION_COOKIE, "")
    if token:
        with sqlite3.connect(DB_PATH) as conn:
            _sessions_table(conn)
            conn.execute("DELETE FROM lan_sessions WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))
    from fastapi.responses import JSONResponse
    resp = JSONResponse({"status": "signed_out"})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/api/download-file/{track_id}")
def get_downloaded_file(track_id: str):
    local_path = get_local_file(track_id)
    if not local_path:
        raise HTTPException(status_code=404, detail="File not downloaded yet")
    return FileResponse(local_path, filename=local_path.name, media_type="application/octet-stream")


@app.delete("/api/downloads/{track_id}")
def delete_download(track_id: str):
    local_path = get_local_file(track_id)
    if local_path and local_path.exists():
        local_path.unlink()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM downloads WHERE id = ?", (track_id,))
        if local_path:  # other entries for the same file would now point at nothing
            conn.execute("DELETE FROM downloads WHERE filepath = ?", (str(local_path),))
    return {"status": "deleted", "id": track_id}


def _reveal_in_file_manager(target: Path, select: bool = False):
    """Open the folder (or highlight one file) in the computer's file manager."""
    import platform
    import subprocess
    system = platform.system()
    if system == "Windows":
        if select:
            subprocess.Popen(["explorer", f"/select,{target}"])
        else:
            os.startfile(str(target))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", "-R", str(target)] if select else ["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target.parent if select else target)])


@app.post("/api/open-folder")
def open_music_folder(track_id: Optional[str] = Query(None)):
    """Show where downloads live. Only ever opens Velvet's music folder or a downloaded file's folder."""
    target, select = MUSIC_DIR, False
    if track_id:
        local = get_local_file(track_id)
        if not local:
            raise HTTPException(status_code=404, detail="That song isn't downloaded")
        target, select = local, True
    try:
        _reveal_in_file_manager(target, select)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Couldn't open the file manager: {e}")
    return {"status": "opened", "path": str(target)}


@app.get("/api/downloads")
def list_downloads():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM downloads ORDER BY added_at DESC").fetchall()
    out, seen_paths = [], set()
    # non-local entries first, so if a file is listed twice the one with the cover wins
    for r in sorted(rows, key=lambda r: r["source"] == "local"):
        path = r["filepath"]
        if path in seen_paths or not Path(path).exists():
            continue
        seen_paths.add(path)
        d = dict(r)
        d["artist"] = join_artists(d.get("artist") or "")
        if not d.get("thumbnail"):
            d["thumbnail"] = f"/api/local_cover/{d['id']}"  # embedded art, or looked up online
        out.append(d)
    order = {r["id"]: i for i, r in enumerate(rows)}
    out.sort(key=lambda d: order[d["id"]])  # back to newest-first
    return {"downloads": out}


COVER_MISS_TTL = 7 * 24 * 3600  # songs with no cover online are re-checked weekly


def _embedded_cover(filepath: str):
    from mutagen import File as _MF
    audio = _MF(filepath)
    if audio and audio.tags:
        if "covr" in audio.tags and audio.tags["covr"]:
            cov = bytes(audio.tags["covr"][0])
            return cov, ("image/png" if cov[:8].startswith(b"\x89PNG") else "image/jpeg")
        for k, v in audio.tags.items():
            if k.startswith("APIC"):
                return v.data, (v.mime or "image/jpeg")
    return None


def _lookup_cover_online(title: str, artist: str) -> str:
    query = f"{title} {artist}" if artist and artist != "Local File" else title
    for item in _yt().search(query, filter="songs", limit=1) or []:
        thumbs = item.get("thumbnails") or []
        if thumbs:
            return upscale_thumb(thumbs[-1]["url"])
    return ""


@app.get("/api/local_cover/{tid}")
async def get_local_cover(tid: str):
    with sqlite3.connect(DB_PATH) as c:
        row = c.execute("SELECT filepath, title, artist FROM downloads WHERE id = ?", (tid,)).fetchone()
        cached = c.execute("SELECT url, fetched_at FROM cover_cache WHERE tid = ?", (tid,)).fetchone()
    if not row:
        return Response(status_code=404)
    filepath, title, artist = row
    if filepath and Path(filepath).exists():
        try:
            found = await asyncio.to_thread(_embedded_cover, filepath)
            if found:
                return Response(content=found[0], media_type=found[1], headers={"Cache-Control": "public, max-age=86400"})
        except Exception:
            pass
    # No artwork inside the file: find the song on YouTube Music once and remember its cover
    if cached and (cached[0] or time.time() - cached[1] < COVER_MISS_TTL):
        url = cached[0]
    else:
        try:
            url = await asyncio.to_thread(_lookup_cover_online, title or Path(filepath).stem, artist or "")
        except Exception:
            url = ""
        with sqlite3.connect(DB_PATH) as c:
            c.execute("INSERT OR REPLACE INTO cover_cache (tid, url, fetched_at) VALUES (?, ?, ?)", (tid, url, time.time()))
    if url:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "public, max-age=86400"})
    return Response(status_code=404)


def _youtube_music_lyrics(title: str, artist: str, track_id: str = "") -> Optional[dict]:
    yt = _yt()
    vid = track_id[4:] if track_id.startswith("ytm_") else None
    if not vid:
        query = f"{title} {artist}" if artist and artist != "Local File" else title
        found = yt.search(query, filter="songs", limit=1) or []
        vid = found[0].get("videoId") if found else None
    if not vid:
        return None
    browse_id = (yt.get_watch_playlist(videoId=vid, limit=1) or {}).get("lyrics")
    if not browse_id:
        return None
    try:
        data = yt.get_lyrics(browse_id, timestamps=True)
    except TypeError:  # older ytmusicapi without timed lyrics
        data = yt.get_lyrics(browse_id)
    if not data or not data.get("lyrics"):
        return None
    lines = data["lyrics"]
    if data.get("hasTimestamps") and isinstance(lines, list):
        def stamp(ms):
            return f"[{int(ms // 60000):02d}:{(ms % 60000) / 1000:05.2f}]"
        lrc = "\n".join(f"{stamp(getattr(l, 'start_time', 0) or 0)}{getattr(l, 'text', '')}" for l in lines)
        plain = "\n".join(getattr(l, "text", "") for l in lines)
        return {"synced": True, "lyrics": lrc, "plain": plain}
    text = lines if isinstance(lines, str) else "\n".join(getattr(l, "text", str(l)) for l in lines)
    return {"synced": False, "lyrics": "", "plain": text}


@app.get("/api/lyrics")
async def get_lyrics(title: str, artist: str = "", track_id: str = ""):
    try:
        from pathlib import Path
        import sqlite3
        db = DB_PATH
        if db:
            with sqlite3.connect(db) as c:
                row = c.execute("SELECT filepath FROM downloads WHERE lower(title) = lower(?) AND filepath IS NOT NULL LIMIT 1", (title,)).fetchone()
            if row and row[0] and Path(row[0]).exists():
                from mutagen import File as _MF; audio = _MF(row[0])
                if audio and audio.tags:
                    raw = None
                    if "\xa9lyr" in audio.tags and audio.tags["\xa9lyr"]:
                        raw = str(audio.tags["\xa9lyr"][0])
                    else:
                        for k, v in audio.tags.items():
                            if k.startswith("USLT"):
                                raw = str(v.text)
                                break
                    if raw:
                        synced = "[" in raw and "]" in raw
                        return {"synced": synced, "lyrics": raw if synced else "", "plain": raw}
    except Exception:
        pass

    # Lyrics don't change, so keep lrclib answers in SQLite. "Not found" is retried after a day.
    key = f"{title.strip().lower()}|{artist.strip().lower()}"
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT synced, lyrics, plain, fetched_at FROM lyrics_cache WHERE key = ?", (key,)).fetchone()
    if row and (row[1] or row[2] or time.time() - row[3] < LYRICS_MISS_TTL):
        return {"synced": bool(row[0]), "lyrics": row[1] or "", "plain": row[2] or ""}

    result = None  # None = request failed (don't cache); dict = real answer, even if empty
    try:
        r = await http().get(
            "https://lrclib.net/api/search",
            params={"track_name": title, "artist_name": artist},
            headers={"User-Agent": "VelvetLocalPlayer/1.0"},
            timeout=8,
        )
        if r.status_code == 200:
            items = r.json()
            result = {"synced": False, "lyrics": "", "plain": ""}
            synced_item = next((i for i in items if i.get("syncedLyrics")), None)
            if synced_item:
                result = {"synced": True, "lyrics": synced_item["syncedLyrics"], "plain": synced_item.get("plainLyrics") or ""}
            elif items and items[0].get("plainLyrics"):
                result = {"synced": False, "lyrics": "", "plain": items[0]["plainLyrics"]}
    except Exception:
        pass

    if result is None or not (result["lyrics"] or result["plain"]):
        # lrclib had nothing: try YouTube Music's own lyrics (often has Indian songs lrclib lacks)
        try:
            yt = await asyncio.to_thread(_youtube_music_lyrics, title, artist, track_id)
        except Exception:
            yt = None
        if yt:
            result = yt
    if result is None:
        return {"synced": False, "lyrics": "", "plain": ""}
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO lyrics_cache (key, synced, lyrics, plain, fetched_at) VALUES (?, ?, ?, ?, ?)",
            (key, int(result["synced"]), result["lyrics"], result["plain"], time.time()),
        )
    return result


LYRICS_MISS_TTL = 24 * 3600


HOME_LANGS = ("English", "Hindi", "Punjabi", "Haryanvi")
HOME_CACHE_TTL = 15 * 60  # seconds; YouTube Music charts don't change minute to minute
_home_cache: dict = {}
_home_locks: dict = {}


# Search query -> title shown on Home (sentence case), per language
_HOME_QUERIES = {
    "English": [("Top English Hits 2026", "English hits"), ("New English Pop Releases", "New English pop"),
                ("Trending Global Songs", "Trending worldwide")],
    "Hindi": [("Top Hindi Hits 2026", "Hindi hits"), ("Bollywood Romantic Hits", "Bollywood romance"),
              ("Trending Hindi Songs", "Trending in Hindi")],
    "Punjabi": [("Top Punjabi Hits 2026", "Punjabi hits"), ("Karan Aujla Diljit Hits", "Karan Aujla & Diljit"),
                ("Trending Punjabi Songs", "Trending in Punjabi")],
    "Haryanvi": [("Top Haryanvi Hits 2026", "Haryanvi hits"), ("New Haryanvi Songs", "New Haryanvi songs"),
                 ("Trending Haryanvi DJ Songs", "Haryanvi DJ hits")],
}


async def _quick_ytm(q: str, limit: int = 10) -> list:
    def _search():
        for _ in range(2):
            try:
                return type(ytm)().search(q, filter="songs", limit=limit)
            except Exception:
                continue
        return []
    res = await asyncio.to_thread(_search)
    out = []
    for item in (res or [])[:limit]:
        vid = item.get("videoId")
        if not vid:
            continue
        thumbs = item.get("thumbnails", [])
        out.append({
            "id": f"ytm_{vid}",
            "raw_id": vid,
            "source": "ytm",
            "title": item.get("title", "Unknown"),
            "artist": join_artists(a["name"] for a in item.get("artists", [])),
            "album": item.get("album", {}).get("name", "") if item.get("album") else "",
            "duration": item.get("duration_seconds", 0) or 0,
            "thumbnail": upscale_thumb(thumbs[-1]["url"] if thumbs else ""),
            "downloaded": False,
        })
    return out


async def _lang_shelves(lang: str):
    """(hero, shelf1, shelf2) for one language. Searching YouTube Music takes 3-7 s, so results are
    cached per language; the lock makes simultaneous requests share one search."""
    lock = _home_locks.setdefault(lang, asyncio.Lock())
    async with lock:
        cached = _home_cache.get(lang)
        if cached and time.monotonic() - cached[0] < HOME_CACHE_TTL:
            return cached[1]
        (hq, _), (q1, _), (q2, _) = _HOME_QUERIES[lang]
        result = await asyncio.gather(_quick_ytm(hq, 8), _quick_ytm(q1, 10), _quick_ytm(q2, 10))
        if any(result):  # don't cache a failed (empty) search
            _home_cache[lang] = (time.monotonic(), tuple(result))
        return tuple(result)


def _interleave(lists, limit: int) -> list:
    """Take songs round-robin from several lists (one per language), skipping duplicates."""
    out, seen = [], set()
    for i in range(max((len(l) for l in lists), default=0)):
        for l in lists:
            if i < len(l) and l[i]["id"] not in seen:
                seen.add(l[i]["id"])
                out.append(l[i])
                if len(out) >= limit:
                    return out
    return out


@app.get("/api/home")
async def get_home(lang: str = Query("English")):
    if lang != "All" and lang not in HOME_LANGS:
        lang = "English"

    if lang == "All":
        # A real mix: the charts of all four languages, woven together
        per_lang = await asyncio.gather(*(_lang_shelves(l) for l in HOME_LANGS))
        hero_tracks = _interleave([r[0] for r in per_lang], 8)
        shelf1 = _interleave([r[1] for r in per_lang], 12)
        shelf2 = _interleave([r[2] for r in per_lang], 12)
        titles = ("Top hits in every language", "New and popular", "Trending everywhere")
        subtitle = "The most played songs in English, Hindi, Punjabi and Haryanvi right now"
    else:
        hero_tracks, shelf1, shelf2 = await _lang_shelves(lang)
        titles = tuple(t for _, t in _HOME_QUERIES[lang])
        subtitle = f"The most played {lang} songs right now"

    # copies, so the "downloaded" flag (which changes over time) never leaks into the cache
    hero_tracks, shelf1, shelf2 = (
        [{**t, "downloaded": get_local_file(t["id"]) is not None} for t in group]
        for group in (hero_tracks, shelf1, shelf2)
    )

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        recent = [dict(r) for r in conn.execute("SELECT * FROM history ORDER BY played_at DESC LIMIT 12").fetchall()]

    # Get the tracks people press most often ready in the background:
    # recently played (replays), the top of the hero mix, and the first cards of each shelf
    warm_streams([t["id"] for t in recent], limit=3)
    warm_streams([t["id"] for t in hero_tracks], limit=3)
    warm_streams([t["id"] for t in shelf1], limit=2)
    warm_streams([t["id"] for t in shelf2], limit=2)

    return {
        "lang": lang,
        "hero": {"title": titles[0], "subtitle": subtitle, "tracks": hero_tracks},
        "recent": recent,
        "shelves": [
            {"title": titles[1], "tracks": shelf1},
            {"title": titles[2], "tracks": shelf2},
        ],
    }


@app.post("/api/history")
def add_history(track: dict):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO history (id, source, title, artist, thumbnail, played_at)
               VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
            (track["id"], track.get("source", "ytm"), track["title"], track["artist"], track.get("thumbnail", "")),
        )
        conn.execute(
            """INSERT INTO play_log (track_id, title, artist, thumbnail)
               VALUES (?, ?, ?, ?)""",
            (track["id"], track["title"], track["artist"], track.get("thumbnail", "")),
        )
    return {"status": "ok"}


@app.get("/api/favorites")
def get_favorites():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM favorites ORDER BY added_at DESC").fetchall()
    return {"favorites": [dict(r) for r in rows]}


@app.post("/api/favorites/toggle")
async def toggle_favorite(track: dict):  # async: liking can start a background download
    with sqlite3.connect(DB_PATH) as conn:
        exists = conn.execute("SELECT 1 FROM favorites WHERE id = ?", (track["id"],)).fetchone()
        if exists:
            conn.execute("DELETE FROM favorites WHERE id = ?", (track["id"],))
            return {"favorited": False}
        conn.execute(
            """INSERT INTO favorites (id, source, title, artist, thumbnail)
               VALUES (?, ?, ?, ?, ?)""",
            (track["id"], track.get("source", "ytm"), track["title"], track["artist"], track.get("thumbnail", "")),
        )
    if _auto_download_enabled():
        queue_auto_download([track])
    return {"favorited": True}


@app.get("/api/playlists")
def list_playlists():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        pls = [dict(r) for r in conn.execute("SELECT * FROM playlists ORDER BY created_at DESC").fetchall()]
        for pl in pls:
            tracks = [dict(t) for t in conn.execute(
                "SELECT track_id as id, source, title, artist, thumbnail FROM playlist_tracks WHERE playlist_id = ? "
                "ORDER BY position, added_at",
                (pl["id"],),
            ).fetchall()]
            pl["tracks"] = tracks
            pl["count"] = len(tracks)
    return {"playlists": pls}


@app.post("/api/playlists")
def create_playlist(payload: dict):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Playlist name required")
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute("INSERT INTO playlists (name) VALUES (?)", (name,))
        pid = cur.lastrowid
    return {"id": pid, "name": name}


@app.delete("/api/playlists/{pid}")
def delete_playlist(pid: int):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (pid,))
        conn.execute("DELETE FROM playlists WHERE id = ?", (pid,))
    return {"status": "deleted"}


def _add_tracks(conn, pid: int, tracks: list) -> int:
    """Append songs to the end of a playlist, skipping ones already in it."""
    have = {r[0] for r in conn.execute("SELECT track_id FROM playlist_tracks WHERE playlist_id = ?", (pid,))}
    pos = (conn.execute("SELECT MAX(position) FROM playlist_tracks WHERE playlist_id = ?", (pid,)).fetchone()[0] or 0) + 1
    added = 0
    for t in tracks:
        if not t.get("id") or t["id"] in have:
            continue
        conn.execute(
            """INSERT INTO playlist_tracks (playlist_id, track_id, source, title, artist, thumbnail, position)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (pid, t["id"], t.get("source", "ytm"), t.get("title", "Unknown"), t.get("artist", ""), t.get("thumbnail", ""), pos),
        )
        have.add(t["id"]); pos += 1; added += 1
    return added


@app.post("/api/playlists/{pid}/tracks")
def add_to_playlist(pid: int, track: dict):
    with sqlite3.connect(DB_PATH) as conn:
        added = _add_tracks(conn, pid, [track])
    return {"status": "added" if added else "already_in_playlist"}


@app.post("/api/playlists/{pid}/rename")
def rename_playlist(pid: int, payload: dict):
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Playlist name required")
    with sqlite3.connect(DB_PATH) as conn:
        if not conn.execute("UPDATE playlists SET name = ? WHERE id = ?", (name[:80], pid)).rowcount:
            raise HTTPException(status_code=404, detail="Playlist not found")
    return {"id": pid, "name": name[:80]}


@app.post("/api/playlists/{pid}/order")
def reorder_playlist(pid: int, payload: dict):
    order = [str(t) for t in (payload.get("track_ids") or [])]
    with sqlite3.connect(DB_PATH) as conn:
        current = {r[0] for r in conn.execute("SELECT track_id FROM playlist_tracks WHERE playlist_id = ?", (pid,))}
        if set(order) != current:
            raise HTTPException(status_code=400, detail="The new order must contain exactly the playlist's songs")
        for pos, tid in enumerate(order):
            conn.execute("UPDATE playlist_tracks SET position = ? WHERE playlist_id = ? AND track_id = ?", (pos, pid, tid))
    return {"status": "reordered"}


def _playlist_id_from_link(link: str) -> Optional[str]:
    from urllib.parse import urlparse, parse_qs
    link = link.strip()
    if re.fullmatch(r"(PL|OLAK5uy_|RD|VL|LM|FL|UU)[\w-]{2,}", link):
        return link[2:] if link.startswith("VL") else link
    try:
        u = urlparse(link)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if not (host == "youtu.be" or host.endswith("youtube.com")):
        return None
    pid = (parse_qs(u.query).get("list") or [None])[0]
    return pid if pid and re.fullmatch(r"[\w-]{2,}", pid) else None


@app.post("/api/playlists/import")
async def import_playlist(payload: dict):
    """Copy a YouTube or YouTube Music playlist into Velvet from its link."""
    pid = _playlist_id_from_link(payload.get("url") or "")
    if not pid:
        raise HTTPException(status_code=400, detail="That doesn't look like a playlist link Velvet can import")
    try:
        data = await asyncio.to_thread(lambda: _yt().get_playlist(pid, limit=500))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Couldn't read that playlist. Is it public? ({e})")
    tracks = [t for t in (_track_from_ytm(i) for i in (data or {}).get("tracks", [])) if t]
    if not tracks:
        raise HTTPException(status_code=400, detail="That playlist has no songs Velvet can play")
    name = (data.get("title") or "Imported playlist").strip()[:80]
    with sqlite3.connect(DB_PATH) as conn:
        new_id = conn.execute("INSERT INTO playlists (name) VALUES (?)", (name,)).lastrowid
        added = _add_tracks(conn, new_id, tracks)
    return {"id": new_id, "name": name, "added": added}


@app.delete("/api/playlists/{pid}/tracks/{track_id}")
def remove_from_playlist(pid: int, track_id: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?", (pid, track_id))
    return {"status": "removed"}


@app.get("/api/stats")
def get_stats():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        total_plays = conn.execute("SELECT COUNT(*) FROM play_log").fetchone()[0]
        unique_tracks = conn.execute("SELECT COUNT(DISTINCT track_id) FROM play_log").fetchone()[0]
        top_tracks = [dict(r) for r in conn.execute("""
            SELECT track_id as id, title, artist, thumbnail, COUNT(*) as plays
            FROM play_log GROUP BY track_id ORDER BY plays DESC LIMIT 10
        """).fetchall()]
        for t in top_tracks:
            if not t.get("thumbnail") and str(t["id"]).startswith("local_"):
                t["thumbnail"] = f"/api/local_cover/{t['id']}"
        top_artists = [dict(r) for r in conn.execute("""
            SELECT artist, COUNT(*) as plays
            FROM play_log GROUP BY artist ORDER BY plays DESC LIMIT 8
        """).fetchall()]
    return {
        "total_plays": total_plays,
        "unique_tracks": unique_tracks,
        "top_tracks": top_tracks,
        "top_artists": top_artists,
    }


# Only album-art hosts. Without this list the endpoint would fetch ANY address it was given,
# including other devices and admin pages on your home network.
IMAGE_HOSTS = ("ytimg.com", "googleusercontent.com", "ggpht.com", "saavncdn.com", "jiosaavn.com")
IMAGE_MAX_BYTES = 5 * 1024 * 1024


def _is_allowed_image_url(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in IMAGE_HOSTS)


@app.get("/api/image-proxy")
async def image_proxy(url: str = Query(...)):
    if not _is_allowed_image_url(url):
        raise HTTPException(status_code=400, detail="Only album art from music services can be loaded")
    try:
        r = await http().get(url, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=False, timeout=10.0)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
            raise HTTPException(status_code=502, detail="That address didn't return an image")
        if len(r.content) > IMAGE_MAX_BYTES:
            raise HTTPException(status_code=502, detail="Image too large")
        return Response(content=r.content, media_type=r.headers["content-type"],
                        headers={"Cache-Control": "public, max-age=86400"})
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Couldn't load the image: {e}")


@app.post("/api/scan-local")
def scan_local_folder(payload: dict):
    from mutagen import File as MutagenFile

    raw_dir = (payload.get("path") or str(Path.home() / "Music")).strip()
    folder = Path(raw_dir).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise HTTPException(status_code=400, detail=f"Folder not found: {folder}")

    exts = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus"}
    added = skipped = 0

    with sqlite3.connect(DB_PATH) as conn:
        known = {fp: tid for tid, fp in conn.execute("SELECT id, filepath FROM downloads")}
        for file_path in folder.rglob("*"):
            if not file_path.is_file() or file_path.suffix.lower() not in exts:
                continue
            tid = "local_" + hashlib.md5(str(file_path).encode()).hexdigest()[:12]
            if known.get(str(file_path), tid) != tid:
                skipped += 1  # already in Velvet (e.g. a song downloaded through the app)
                continue
            title = file_path.stem
            artist = "Local File"
            album = file_path.parent.name
            duration = 0

            try:
                audio_meta = MutagenFile(file_path, easy=True)
                if audio_meta:
                    if audio_meta.get("title"): title = str(audio_meta["title"][0])
                    if audio_meta.get("artist"): artist = str(audio_meta["artist"][0])
                    if audio_meta.get("album"): album = str(audio_meta["album"][0])
                    if getattr(audio_meta, "info", None):
                        duration = int(getattr(audio_meta.info, "length", 0) or 0)
            except Exception:
                pass

            conn.execute(
                """INSERT OR REPLACE INTO downloads
                   (id, source, title, artist, album, duration, thumbnail, filepath)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (tid, "local", title, artist, album, duration, f"/api/local_cover/{tid}", str(file_path)),
            )
            added += 1

    return {"status": "ok", "scanned_folder": str(folder), "files_indexed": added, "already_known": skipped}


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
