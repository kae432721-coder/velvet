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
    assert client.get("/api/home?lang=<script>").json()["hero"]["title"] == "English hits"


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


def _fake_ydl_factory(behaviour, calls):
    """behaviour: mode name -> ("ok", seconds) | ("fail", msg)"""
    class FakeYDL:
        def __init__(self, client, fast):
            self.name = main._mode_name(client, fast)

        def extract_info(self, url, download=False):
            calls.append(self.name)
            kind, val = behaviour.get(self.name, ("fail", "unsupported"))
            if kind == "fail":
                raise RuntimeError(val)
            time.sleep(val)
            return {"url": f"https://cdn.test/{self.name.replace(' ', '_')}?expire=9999999999", "http_headers": {}}
    return lambda client, fast: FakeYDL(client, fast)


class _OkProbe:
    def get(self, url, headers=None):
        class R:
            status_code = 206
        return R()


def _tuning_reset(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_PREF_FILE", tmp_path / "pref.json")
    monkeypatch.setattr(main, "_preferred_attempt", None)
    monkeypatch.setattr(main, "_mode_stats", {})
    monkeypatch.setattr(main, "_bot_block_until", 0.0)
    monkeypatch.setattr(main, "_probe_client", lambda: _OkProbe())
    monkeypatch.setattr(main, "FAST_LOOKUPS", True)  # these tests cover the fast-mode logic


def test_fast_modes_are_off_by_default(monkeypatch):
    monkeypatch.setattr(main, "FAST_LOOKUPS", False)
    assert all(not fast for _, fast in main._all_modes())
    assert len(main._all_modes()) == 3


def test_default_fast_mode_is_never_used(monkeypatch):
    monkeypatch.setattr(main, "FAST_LOOKUPS", True)
    assert (None, True) not in main._all_modes()
    assert (None, False) in main._all_modes() and (["mweb"], True) in main._all_modes()


def test_saved_fast_mode_is_ignored_when_fast_is_off(monkeypatch):
    monkeypatch.setattr(main, "FAST_LOOKUPS", False)
    monkeypatch.setattr(main, "_preferred_attempt", (["mweb"], True))
    monkeypatch.setattr(main, "_mode_stats", {})
    assert main._resolve_attempt_order()[0] == (None, False)


def test_fast_lookup_falls_back_to_full(monkeypatch, tmp_path):
    import asyncio
    _tuning_reset(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(main, "_ydl", _fake_ydl_factory({"default full": ("ok", 0)}, calls))
    monkeypatch.setattr(main, "_preferred_attempt", (["mweb"], True))
    url = asyncio.run(REAL_RESOLVE("ytm_xyz"))
    assert url.endswith("default_full?expire=9999999999")
    assert calls[0] == "mweb fast" and "default full" in calls
    assert main._preferred_attempt == (None, False), "the failing main mode is replaced"


def test_bot_check_drops_mode_and_pauses_warmups(monkeypatch, tmp_path):
    import asyncio
    _tuning_reset(monkeypatch, tmp_path)
    calls = []
    behaviour = {"mweb fast": ("fail", "Sign in to confirm you're not a bot"), "default full": ("ok", 0)}
    monkeypatch.setattr(main, "_ydl", _fake_ydl_factory(behaviour, calls))
    monkeypatch.setattr(main, "_preferred_attempt", (["mweb"], True))
    asyncio.run(REAL_RESOLVE("ytm_1"))
    assert not main._mode_usable((["mweb"], True)), "one bot check is enough to drop a mode"
    assert main._bot_block_until > time.time() + 60
    assert not main._warm_allowed(), "background warm-ups pause after a bot check"


def test_experiments_only_happen_in_background(monkeypatch, tmp_path):
    import asyncio
    _tuning_reset(monkeypatch, tmp_path)
    calls = []
    behaviour = {"default full": ("ok", 0.05), "mweb fast": ("ok", 0.0), "mweb full": ("ok", 0.03)}
    monkeypatch.setattr(main, "_ydl", _fake_ydl_factory(behaviour, calls))
    monkeypatch.setattr(main, "_preferred_attempt", (None, False))
    main._mode_stats["default full"] = {"ok": 5, "fail": 0, "avg_ms": 50.0}
    asyncio.run(REAL_RESOLVE("ytm_click"))            # a click: never experiments
    assert calls == ["default full"]
    calls.clear()
    asyncio.run(REAL_RESOLVE("ytm_bg", explore=True))  # background: tries an untested fast mode first
    assert calls == ["mweb fast"]
    assert main._preferred_attempt == (["mweb"], True), "clearly faster mode becomes the main mode"


def test_slower_mode_does_not_take_over(monkeypatch, tmp_path):
    _tuning_reset(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "_preferred_attempt", (None, False))
    main._mode_stats["default full"] = {"ok": 5, "fail": 0, "avg_ms": 4000.0}
    main._note_mode((["mweb"], False), ok=True, ms=3900.0)  # only 2.5 % faster
    main._maybe_switch_preferred((["mweb"], False))
    assert main._preferred_attempt == (None, False)


def test_tuning_survives_restart(monkeypatch, tmp_path):
    _tuning_reset(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "_preferred_attempt", (["android_vr"], True))
    main._mode_stats["mweb fast"] = {"ok": 0, "fail": 2, "avg_ms": None, "last_fail": time.time()}
    main._save_tuning()
    pref, modes = main._load_tuning()
    assert pref == (["android_vr"], True) and modes["mweb fast"]["fail"] == 2


def test_dropped_mode_is_retried_after_a_day(monkeypatch, tmp_path):
    _tuning_reset(monkeypatch, tmp_path)
    main._mode_stats["mweb fast"] = {"ok": 0, "fail": 2, "avg_ms": None, "last_fail": time.time() - 25 * 3600}
    assert main._mode_usable((["mweb"], True))


def test_warmup_budget_limits_requests(client, resolver, monkeypatch):
    monkeypatch.setattr(main, "_WARM_BUDGET", 2)
    for i in range(5):
        client.post(f"/api/prefetch/ytm_b{i}")
    assert wait_until(lambda: resolver.calls == 2)
    time.sleep(0.2)
    assert resolver.calls == 2


def test_ydl_options():
    fast = main._ydl_options(["mweb"], True)
    full = main._ydl_options(None, False)
    assert fast["extractor_args"]["youtube"]["player_skip"] == ["webpage", "configs"]
    assert fast["extractor_args"]["youtube"]["player_client"] == ["mweb"]
    assert "extractor_args" not in full, "full mode keeps yt-dlp's normal, most robust behaviour"


def test_health_reports_lookup_stats(client):
    stats = client.get("/api/health").json()["stream_lookups"]
    assert {"done", "avg_ms", "last_mode", "main_mode", "modes", "warmups_paused_s", "cached_urls"} <= stats.keys()


# ---------- Home: "All" mix, titles, folder opening ----------

def test_all_mix_combines_every_language(client):
    data = client.get("/api/home?lang=All").json()
    searched = set(FakeYTMusic.calls)
    for lang in ("English", "Hindi", "Punjabi", "Haryanvi"):
        assert any(lang in q for q in searched), f"{lang} charts should be part of the mix"
    assert data["hero"]["title"] == "Top hits in every language"
    assert len({t["id"] for t in data["hero"]["tracks"]}) == len(data["hero"]["tracks"]), "no duplicates"


def test_interleave_takes_turns_between_languages():
    a = [{"id": "a1"}, {"id": "a2"}]
    b = [{"id": "b1"}, {"id": "a1"}, {"id": "b2"}]
    assert [t["id"] for t in main._interleave([a, b], 10)] == ["a1", "b1", "a2", "b2"]
    assert len(main._interleave([a, b], 3)) == 3


def test_home_titles_are_sentence_case(client):
    shelves = client.get("/api/home?lang=Hindi").json()["shelves"]
    assert [s["title"] for s in shelves] == ["Bollywood romance", "Trending in Hindi"]


def test_downloaded_flag_does_not_leak_into_cache(client, monkeypatch):
    client.get("/api/home?lang=English")
    monkeypatch.setattr(main, "get_local_file", lambda tid: main.Path("/x"))
    assert client.get("/api/home?lang=English").json()["hero"]["tracks"][0]["downloaded"] is True
    monkeypatch.setattr(main, "get_local_file", lambda tid: None)
    assert client.get("/api/home?lang=English").json()["hero"]["tracks"][0]["downloaded"] is False


def test_open_folder_only_opens_velvet_locations(client, monkeypatch):
    opened = []
    monkeypatch.setattr(main, "_reveal_in_file_manager", lambda target, select=False: opened.append((str(target), select)))
    assert client.post("/api/open-folder").json()["status"] == "opened"
    assert opened[-1] == (str(main.MUSIC_DIR), False)
    assert client.post("/api/open-folder?track_id=ytm_not_downloaded").status_code == 404
    assert client.post("/api/open-folder", headers={"Origin": "https://evil.example"}).status_code == 403


# ---------- safety & downloads housekeeping ----------

def test_requests_for_other_hosts_are_refused(client):
    """DNS rebinding: a website pointing its own domain at 127.0.0.1 must not reach the API."""
    assert client.get("/api/health", headers={"Host": "evil.example:8000"}).status_code == 400
    assert client.get("/api/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "localhost:8000"}).status_code == 200


def test_image_proxy_only_fetches_album_art(client):
    for bad in ("http://192.168.1.1/admin", "https://evil.example/x.png", "file:///etc/passwd",
                "https://i.ytimg.com.evil.example/x.jpg", "http://i.ytimg.com/vi/x/hq.jpg"):
        assert client.get("/api/image-proxy", params={"url": bad}).status_code == 400, bad
    assert main._is_allowed_image_url("https://i.ytimg.com/vi/abc/hqdefault.jpg")
    assert main._is_allowed_image_url("https://lh3.googleusercontent.com/abc=w544-h544")
    assert main._is_allowed_image_url("https://c.saavncdn.com/123/cover.jpg")


def _add_download(conn, tid, source, path, thumb=""):
    conn.execute("INSERT OR REPLACE INTO downloads (id, source, title, artist, album, duration, thumbnail, filepath) "
                 "VALUES (?, ?, 'T', 'A', '', 0, ?, ?)", (tid, source, thumb, str(path)))


def test_duplicate_downloads_are_merged(client, tmp_path):
    import sqlite3
    song = tmp_path / "Song.m4a"; song.write_bytes(b"x")
    with sqlite3.connect(main.DB_PATH) as conn:
        _add_download(conn, "ytm_abc", "ytm", song, "https://i.ytimg.com/vi/abc/hq.jpg")
        _add_download(conn, "local_123", "local", song)
    rows = client.get("/api/downloads").json()["downloads"]
    assert [r["id"] for r in rows] == ["ytm_abc"], "the copy without a cover is hidden"
    main.remove_duplicate_downloads()
    with sqlite3.connect(main.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 1
    assert song.exists(), "cleaning duplicates never deletes the file"


def test_folder_scan_skips_songs_velvet_already_has(client, tmp_path):
    import sqlite3
    song = tmp_path / "Song.m4a"; song.write_bytes(b"x")
    new = tmp_path / "Other.mp3"; new.write_bytes(b"x")
    with sqlite3.connect(main.DB_PATH) as conn:
        _add_download(conn, "ytm_abc", "ytm", song, "https://i.ytimg.com/vi/abc/hq.jpg")
    res = client.post("/api/scan-local", json={"path": str(tmp_path)}).json()
    assert res["files_indexed"] == 1 and res["already_known"] == 1


def test_local_song_without_artwork_gets_a_cover_from_youtube_music(client, tmp_path):
    import sqlite3
    song = tmp_path / "Night Changes.m4a"; song.write_bytes(b"not really audio")
    with sqlite3.connect(main.DB_PATH) as conn:
        _add_download(conn, "local_nc", "local", song)
    listed = client.get("/api/downloads").json()["downloads"][0]
    assert listed["thumbnail"] == "/api/local_cover/local_nc"
    r = client.get("/api/local_cover/local_nc", follow_redirects=False)
    assert r.status_code == 302 and "w544-h544" in r.headers["location"]
    FakeYTMusic.calls.clear()
    client.get("/api/local_cover/local_nc", follow_redirects=False)
    assert FakeYTMusic.calls == [], "the cover is looked up once, then remembered"


def test_deleting_a_song_removes_every_entry_for_that_file(client, tmp_path):
    import sqlite3
    song = tmp_path / "Song.m4a"; song.write_bytes(b"x")
    with sqlite3.connect(main.DB_PATH) as conn:
        _add_download(conn, "ytm_abc", "ytm", song)
        _add_download(conn, "local_123", "local", song)
    client.delete("/api/downloads/ytm_abc")
    with sqlite3.connect(main.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 0
    assert not song.exists()
