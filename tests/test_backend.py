"""Backend tests. Run from the repo root:  python -m pytest -q"""
import time

from conftest import FakeYTMusic, main

REAL_RESOLVE = main.resolve_stream_url  # saved before any test replaces it


# ---------- basics & input validation ----------

def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_search_rejects_bad_input(client):
    assert client.get("/api/search?q=").status_code == 422
    assert client.get("/api/search?q=a&limit=999").status_code == 422
    assert client.get("/api/search?q=a&source=evil").status_code == 422


def test_artist_names_are_deduplicated():
    assert main.join_artists("Aditya Rikhari, Aditya Rikhari, Aditya Rikhari") == "Aditya Rikhari"
    assert main.join_artists(["KR$NA", "Seedhe Maut", "kr$na"]) == "KR$NA, Seedhe Maut"
    assert main.join_artists("") == "Unknown"


# ---------- caching (speed) ----------

def test_search_is_cached(client):
    first = client.get("/api/search?q=Arijit&source=ytm").json()
    second = client.get("/api/search?q=arijit &source=ytm").json()  # same query, different case/space
    assert first["count"] == 3
    assert second["results"] == first["results"]
    assert FakeYTMusic.calls == ["Arijit"], "the second search should come from the cache"
    assert first["results"][0]["artist"] == "Artist A, Artist B"


def test_search_downloaded_flag_is_always_fresh(client, monkeypatch):
    client.get("/api/search?q=x&source=ytm")
    monkeypatch.setattr(main, "get_local_file", lambda tid: main.Path("/fake") if tid == "ytm_vid0" else None)
    res = client.get("/api/search?q=x&source=ytm").json()["results"]
    assert res[0]["downloaded"] is True and res[1]["downloaded"] is False


def test_home_is_cached_and_language_is_whitelisted(client):
    a = client.get("/api/home?lang=Hindi").json()
    calls_after_first = len(FakeYTMusic.calls)
    b = client.get("/api/home?lang=Hindi").json()
    assert len(FakeYTMusic.calls) == calls_after_first == 3, "second load must not search again"
    assert a["shelves"] == b["shelves"]
    assert client.get("/api/home?lang=<script>").json()["hero"]["title"] == "English Hits"


def test_stream_resolves_once_for_many_requests(client, resolver, net):
    r1 = client.get("/api/stream/ytm_abc")
    r2 = client.get("/api/stream/ytm_abc", headers={"Range": "bytes=500-"})  # a seek
    r3 = client.get("/api/stream/ytm_abc")
    assert r1.status_code == 200 and len(r1.content) == 1000
    assert r2.status_code == 206 and len(r2.content) == 500
    assert r2.headers["content-range"] == "bytes 500-999/1000"
    assert r3.status_code == 200
    assert resolver.calls == 1, "yt-dlp should run once, not on every request/seek"
    cdn = [r for r in net.requests if r.url.host == "cdn.test"]
    assert all(r.headers.get("range") for r in cdn), "upstream requests must always carry a Range header"
    assert "content-range" not in r1.headers  # browser didn't ask for a range -> plain 200 answer


def test_expired_stream_url_is_resolved_again(client, resolver, net):
    client.get("/api/stream/ytm_abc")
    net.cdn_status["https://cdn.test/ytm_abc/v1?expire=9999999999"] = 403  # URL got revoked
    r = client.get("/api/stream/ytm_abc")
    assert r.status_code == 200
    assert resolver.calls == 2


def test_prefetch_makes_the_next_play_instant(client, resolver):
    assert client.post("/api/prefetch/ytm_next").json()["status"] == "queued"
    for _ in range(50):  # wait for the background task
        if main._stream_cache.get("ytm_next"):
            break
        time.sleep(0.02)
    assert client.post("/api/prefetch/ytm_next").json()["status"] == "ready"
    client.get("/api/stream/ytm_next")
    assert resolver.calls == 1


def test_stream_url_ttl_follows_expire_param():
    now = time.time()
    assert 3 * 3600 < main._stream_url_ttl(f"https://x/videoplayback?expire={int(now + 4 * 3600)}&a=1") < 4 * 3600
    assert main._stream_url_ttl(f"https://x/?expire={int(now + 99 * 3600)}") == 5 * 3600  # capped
    assert main._stream_url_ttl("https://saavn.test/song.mp4") == 30 * 60  # no expiry info


def test_lyrics_are_cached(client, net):
    a = client.get("/api/lyrics?title=Has Lyrics&artist=X").json()
    b = client.get("/api/lyrics?title=Has Lyrics&artist=X").json()
    assert a == b and a["synced"] is True
    assert net.count("lrclib.net") == 1


def test_missing_lyrics_are_remembered_for_a_while(client, net):
    client.get("/api/lyrics?title=Nothing&artist=X")
    client.get("/api/lyrics?title=Nothing&artist=X")
    assert net.count("lrclib.net") == 1


# ---------- security ----------

def test_other_websites_cannot_change_data(client):
    track = {"id": "ytm_1", "title": "T", "artist": "A"}
    evil = client.post("/api/favorites/toggle", json=track, headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    own = client.post("/api/favorites/toggle", json=track)
    assert own.status_code == 200 and own.json()["favorited"] is True
    assert client.delete("/api/downloads/ytm_1", headers={"Origin": "https://evil.example"}).status_code == 403


def test_cors_does_not_allow_other_websites(client):
    r = client.get("/api/favorites", headers={"Origin": "https://evil.example"})
    assert r.headers.get("access-control-allow-origin") is None
    r = client.get("/api/favorites")
    assert r.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"


# ---------- warm-up & lookup tuning ----------

def wait_until(cond, timeout=2.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def test_search_gets_top_results_ready(client, resolver):
    client.get("/api/search?q=warm&source=ytm")
    assert wait_until(lambda: resolver.calls == 3)
    for i in range(3):
        assert main._stream_cache.get(f"ytm_vid{i}")


def test_background_searches_can_skip_warm_up(client, resolver):
    client.get("/api/search?q=quiet&source=ytm&warm=0")
    time.sleep(0.2)
    assert resolver.calls == 0


def test_home_gets_likely_tracks_ready(client, resolver):
    client.get("/api/home?lang=English")
    # the fake search returns the same 3 videos for every shelf, so 3 unique lookups
    assert wait_until(lambda: resolver.calls == 3)
    client.get("/api/home?lang=English")
    time.sleep(0.2)
    assert resolver.calls == 3, "already-ready tracks are not looked up again"


def test_lookup_order_prefers_last_working_mode(monkeypatch):
    monkeypatch.setattr(main, "_preferred_attempt", (["mweb"], True))
    monkeypatch.setattr(main, "_fast_failures", 0)
    order = main._resolve_attempt_order()
    assert order[0] == (["mweb"], True)
    assert (None, True) in order and (None, False) in order
    monkeypatch.setattr(main, "_fast_failures", main._FAST_MAX_FAILURES)
    assert all(not fast for _, fast in main._resolve_attempt_order()), "fast mode switches off after repeated failures"


def test_fast_lookup_falls_back_to_full(monkeypatch):
    """If the fast yt-dlp lookup fails, the full lookup still finds the stream."""
    import asyncio

    class FakeYDL:
        def __init__(self, fast):
            self.fast = fast

        def extract_info(self, url, download=False):
            if self.fast:
                raise RuntimeError("fast mode not supported for this video")
            return {"url": "https://cdn.test/full?expire=9999999999", "http_headers": {"User-Agent": "UA"}}

    class FakeProbe:
        def get(self, url, headers=None):
            class R:
                status_code = 206
            return R()

    monkeypatch.setattr(main, "_preferred_attempt", None)
    monkeypatch.setattr(main, "_fast_failures", 0)
    monkeypatch.setattr(main, "_ydl", lambda client, fast: FakeYDL(fast))
    monkeypatch.setattr(main, "_probe_client", lambda: FakeProbe())
    url = asyncio.run(REAL_RESOLVE("ytm_xyz"))
    assert url == "https://cdn.test/full?expire=9999999999"
    assert main._preferred_attempt == (None, False)
    assert main._fast_failures == 1


def test_ydl_options():
    fast = main._ydl_options(["mweb"], True)
    full = main._ydl_options(None, False)
    assert fast["extractor_args"]["youtube"]["player_skip"] == ["webpage", "configs"]
    assert fast["extractor_args"]["youtube"]["player_client"] == ["mweb"]
    assert "extractor_args" not in full, "full mode keeps yt-dlp's normal, most robust behaviour"


def test_health_reports_lookup_stats(client):
    stats = client.get("/api/health").json()["stream_lookups"]
    assert {"done", "avg_ms", "last_mode", "fast_mode_on", "cached_urls"} <= stats.keys()
