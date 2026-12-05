"""Test setup for the Velvet backend.

Everything external is faked: YouTube Music search, stream resolving (yt-dlp), the
YouTube CDN and lrclib. Tests run offline in a couple of seconds and use a temporary
database, so your real library (velvet.db, ~/Music/Velvet) is never touched.
"""
import os
import sys
import tempfile
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Point the app at a throwaway DB and music folder BEFORE it is imported
_tmp = Path(tempfile.mkdtemp(prefix="velvet-tests-"))
os.environ["VELVET_DB"] = str(_tmp / "test.db")
os.environ["VELVET_MUSIC_DIR"] = str(_tmp / "music")
os.environ["VELVET_ALLOWED_HOSTS"] = "testserver"  # the test client's Host header


class FakeYTMusic:
    """Stands in for ytmusicapi.YTMusic. Records every search so tests can count them."""

    calls: list = []

    def __init__(self, *args, **kwargs):
        pass

    def search(self, q, filter=None, limit=10):
        FakeYTMusic.calls.append(q)
        if filter == "artists":
            return [{"browseId": "UCartist1", "artist": q.title(), "thumbnails": [{"url": "https://lh3.test/a=w60-h60"}]}]
        if filter == "albums":
            return [{"browseId": "MPREalbum1", "title": f"{q} album", "artists": [{"name": "Artist A"}], "year": "2024",
                     "thumbnails": [{"url": "https://lh3.test/al=w60-h60"}]}]
        return [
            {
                "videoId": f"vid{i}",
                "title": f"{q} song {i}",
                "artists": [{"name": "Artist A"}, {"name": "Artist A"}, {"name": "Artist B"}],
                "album": {"name": "Album"},
                "duration_seconds": 200,
                "thumbnails": [{"url": "https://lh3.test/img=w60-h60"}],
            }
            for i in range(3)
        ]

    def get_watch_playlist(self, videoId=None, limit=25, radio=False, **kw):
        FakeYTMusic.calls.append(f"radio:{videoId}")
        return {"lyrics": f"MPLY{videoId}", "tracks": [
            {"videoId": vid, "title": f"Like {videoId} #{i}", "artists": [{"name": f"Artist {i}"}],
             "thumbnail": [{"url": "https://lh3.test/r=w60-h60"}], "length": "3:20"}
            for i, vid in enumerate([videoId] + [f"{videoId}r{i}" for i in range(1, 12)])
        ]}


class _Line:
    def __init__(self, text, start):
        self.text, self.start_time, self.end_time, self.id = text, start, start + 900, 0


def _fake_get_playlist(self, playlistId, limit=100):
    FakeYTMusic.calls.append(f"playlist:{playlistId}")
    if playlistId == "PLprivate":
        raise Exception("playlist is private")
    return {"title": "Road trip", "tracks": [
        {"videoId": f"pl{i}", "title": f"Trip {i}", "artists": [{"name": "Band"}], "thumbnails": [{"url": "https://lh3.test/p=w60-h60"}]}
        for i in range(4)] + [{"videoId": None, "title": "Unavailable"}]}


def _fake_get_artist(self, channelId):
    return {"name": "Artist One", "description": "Singer from Punjab. Plays guitar.", "thumbnails": [{"url": "https://lh3.test/ar=w60-h60"}],
            "songs": {"results": [{"videoId": "as1", "title": "Hit", "artists": [{"name": "Artist One"}], "thumbnails": [{"url": "https://lh3.test/s=w60-h60"}]}]},
            "albums": {"results": [{"browseId": "MPREa", "title": "First Album", "year": "2022", "thumbnails": [{"url": "https://lh3.test/x=w60-h60"}]}]},
            "singles": {"results": [{"browseId": "MPREs", "title": "Single", "year": "2024", "thumbnails": []}]}}


def _fake_get_album(self, browseId):
    return {"title": "First Album", "artists": [{"name": "Artist One"}], "year": "2022",
            "thumbnails": [{"url": "https://lh3.test/cover=w60-h60"}],
            "tracks": [{"videoId": f"t{i}", "title": f"Track {i}", "artists": [{"name": "Artist One"}], "thumbnails": None} for i in range(3)]}


def _fake_get_lyrics(self, browseId, timestamps=False):
    FakeYTMusic.calls.append(f"lyrics:{browseId}")
    if timestamps:
        return {"lyrics": [_Line("Pehli line", 1000), _Line("Doosri line", 65500)], "hasTimestamps": True}
    return {"lyrics": "Pehli line\nDoosri line", "hasTimestamps": False}


FakeYTMusic.get_playlist = _fake_get_playlist
FakeYTMusic.get_artist = _fake_get_artist
FakeYTMusic.get_album = _fake_get_album
FakeYTMusic.get_lyrics = _fake_get_lyrics

import ytmusicapi  # noqa: E402

ytmusicapi.YTMusic = FakeYTMusic  # main.py does `from ytmusicapi import YTMusic`

from backend import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

OWN_ORIGIN = "http://127.0.0.1:8000"


class FakeNet:
    """Fake internet for the shared HTTP client: CDN audio + lrclib."""

    def __init__(self):
        self.requests = []
        self.cdn_status = {}  # url -> forced status code (e.g. 403)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if request.url.host == "cdn.test":
            forced = self.cdn_status.get(url)
            if forced:
                return httpx.Response(forced)
            body = b"A" * 1000
            rng = request.headers.get("range")
            if rng:
                start = int(rng.split("=")[1].split("-")[0])
                part = body[start:]
                return httpx.Response(206, content=part, headers={
                    "content-type": "audio/webm",
                    "content-range": f"bytes {start}-{len(body) - 1}/{len(body)}",
                })
            return httpx.Response(200, content=body, headers={"content-type": "audio/webm"})
        if request.url.host == "lrclib.net":
            title = request.url.params.get("track_name", "")
            if title == "Has Lyrics":
                return httpx.Response(200, json=[{"syncedLyrics": "[00:01.00]hello", "plainLyrics": "hello"}])
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    def count(self, host):
        return sum(1 for r in self.requests if r.url.host == host)


class FakeResolver:
    """Replaces resolve_stream_url (the slow yt-dlp step) and counts how often it runs."""

    def __init__(self):
        self.calls = 0
        self.version = 0

    async def __call__(self, track_id, explore=False):
        self.calls += 1
        self.version += 1
        return f"https://cdn.test/{track_id}/v{self.version}?expire=9999999999"


@pytest.fixture
def net():
    return FakeNet()


@pytest.fixture
def resolver(monkeypatch):
    r = FakeResolver()
    monkeypatch.setattr(main, "resolve_stream_url", r)
    return r


@pytest.fixture
def client(net, resolver, monkeypatch):
    # depends on `resolver` so background warm-ups never call the real yt-dlp
    # Fresh caches and call counters for every test
    main._search_cache.clear()
    main._stream_cache.clear()
    main._home_cache.clear()
    main._warming.clear()
    main._warm_times.clear()
    main._mode_stats.clear()
    main._radio_cache.clear()
    main._for_you_cache.clear()
    main._auto_dl_queue.clear()
    main._browse_cache.clear()
    monkeypatch.setattr(main, "_preferred_attempt", None)
    monkeypatch.setattr(main, "_bot_block_until", 0.0)
    monkeypatch.setattr(main, "_background_lookups", 0)
    FakeYTMusic.calls.clear()
    monkeypatch.setattr(main, "HAS_SAAVN", False)
    # the test client isn't 127.0.0.1; treat it as this computer unless a test says it's a phone
    monkeypatch.setattr(main, "_is_local_client", lambda req: req.headers.get("x-test-remote") != "1")
    main._login_failures.clear()
    monkeypatch.setattr(main, "ytm", FakeYTMusic())
    main._http_client = httpx.AsyncClient(transport=httpx.MockTransport(net.handler), follow_redirects=True)
    with sqlite_reset():
        with TestClient(main.app) as c:
            c.headers.update({"Origin": OWN_ORIGIN})
            yield c


class sqlite_reset:
    """Empty every table between tests."""

    def __enter__(self):
        import sqlite3
        with sqlite3.connect(main.DB_PATH) as conn:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            for t in tables:
                if not t.startswith("sqlite_"):
                    conn.execute(f"DELETE FROM {t}")

    def __exit__(self, *exc):
        return False
