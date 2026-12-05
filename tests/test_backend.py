"""Backend tests. Run from the repo root:  python -m pytest -q"""
import time

from conftest import FakeYTMusic, main

REAL_IS_LOCAL = main._is_local_client  # saved before the test client fixture replaces it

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


# ---------- recommendations: radio, For You, endless listening ----------

def test_radio_returns_similar_songs_without_the_seed(client):
    tracks = client.get("/api/radio/ytm_seed").json()["tracks"]
    assert tracks and all(t["id"] != "ytm_seed" for t in tracks)
    assert tracks[0]["id"] == "ytm_seedr1" and tracks[0]["thumbnail"].endswith("w544-h544")
    FakeYTMusic.calls.clear()
    client.get("/api/radio/ytm_seed")
    assert FakeYTMusic.calls == [], "radio results are cached"


def test_radio_works_for_songs_that_are_not_from_youtube(client):
    tracks = client.get("/api/radio/saavn_123", params={"title": "Kesariya", "artist": "Arijit Singh"}).json()["tracks"]
    assert FakeYTMusic.calls[0] == "Kesariya Arijit Singh", "matched on YouTube Music by title and artist"
    assert tracks and tracks[0]["id"].startswith("ytm_")


def _log_play(conn, tid, title, artist, times=1):
    for _ in range(times):
        conn.execute("INSERT INTO play_log (track_id, title, artist, thumbnail) VALUES (?, ?, ?, '')", (tid, title, artist))


def test_for_you_mixes_radio_from_most_played_and_liked(client):
    import sqlite3
    with sqlite3.connect(main.DB_PATH) as conn:
        _log_play(conn, "ytm_top", "Top Song", "Karan Aujla", times=5)
        conn.execute("INSERT INTO favorites (id, source, title, artist, thumbnail) VALUES ('ytm_fav', 'ytm', 'Fav', 'Arijit Singh', '')")
    data = client.get("/api/for-you").json()
    assert set(data["seeds"]) == {"ytm_top", "ytm_fav"}
    ids = [t["id"] for t in data["tracks"]]
    assert ids[:2] == ["ytm_topr1", "ytm_favr1"], "takes turns between the seed songs"
    assert "ytm_top" not in ids and "ytm_fav" not in ids
    assert data["subtitle"] == "Based on Karan Aujla and Arijit Singh"


def test_for_you_skips_songs_you_just_heard(client):
    import sqlite3
    with sqlite3.connect(main.DB_PATH) as conn:
        _log_play(conn, "ytm_top", "Top Song", "Karan Aujla", times=3)
        _log_play(conn, "ytm_topr1", "Just heard", "Someone")
    ids = [t["id"] for t in client.get("/api/for-you").json()["tracks"]]
    assert "ytm_topr1" not in ids


def test_for_you_explains_itself_when_there_is_no_history(client):
    data = client.get("/api/for-you").json()
    assert data["tracks"] == [] and "like a few songs" in data["subtitle"]


# ---------- automatic downloads of liked songs ----------

def _wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.02)
    return cond()


def test_auto_download_catches_up_on_liked_songs(client, monkeypatch):
    import sqlite3
    done = []
    async def fake_download(tid, title, artist, album="", duration=0, thumbnail=""):
        done.append(tid)
    monkeypatch.setattr(main, "_download", fake_download)
    monkeypatch.setattr(main, "AUTO_DL_PAUSE", 0)
    with sqlite3.connect(main.DB_PATH) as conn:
        for i in range(3):
            conn.execute("INSERT INTO favorites (id, source, title, artist, thumbnail) VALUES (?, 'ytm', ?, 'A', '')", (f"ytm_l{i}", f"L{i}"))
    assert client.get("/api/auto-download").json()["liked_not_downloaded"] == 3
    st = client.post("/api/auto-download", json={"enabled": True}).json()
    assert st["enabled"] is True
    assert _wait(lambda: len(done) == 3), done


def test_liking_a_song_downloads_it_when_enabled(client, monkeypatch):
    done = []
    async def fake_download(tid, *a, **k):
        done.append(tid)
    monkeypatch.setattr(main, "_download", fake_download)
    monkeypatch.setattr(main, "AUTO_DL_PAUSE", 0)
    client.post("/api/auto-download", json={"enabled": True})
    client.post("/api/favorites/toggle", json={"id": "ytm_new", "title": "New", "artist": "A"})
    assert _wait(lambda: done == ["ytm_new"]), done
    client.post("/api/auto-download", json={"enabled": False})
    client.post("/api/favorites/toggle", json={"id": "ytm_new2", "title": "New 2", "artist": "A"})
    time.sleep(0.2)
    assert done == ["ytm_new"], "nothing downloads once it's switched off"


def test_downloads_embed_cover_art():
    import inspect
    src = inspect.getsource(main._download)
    assert '"writethumbnail": True' in src and "EmbedThumbnail" in src


def test_a_single_play_does_not_steer_for_you(client):
    import sqlite3
    with sqlite3.connect(main.DB_PATH) as conn:
        _log_play(conn, "ytm_top", "Top Song", "Karan Aujla", times=3)
        _log_play(conn, "ytm_once", "Played once", "Someone")
    assert client.get("/api/for-you").json()["seeds"] == ["ytm_top"]


# ---------- playlists: order, rename, import ----------

def _new_playlist(client, name="Mix"):
    return client.post("/api/playlists", json={"name": name}).json()["id"]


def _pl(client, pid):
    return next(p for p in client.get("/api/playlists").json()["playlists"] if p["id"] == pid)


def test_playlist_keeps_the_order_songs_were_added_and_can_be_reordered(client):
    pid = _new_playlist(client)
    for i in range(3):
        client.post(f"/api/playlists/{pid}/tracks", json={"id": f"ytm_{i}", "title": f"S{i}", "artist": "A"})
    assert [t["id"] for t in _pl(client, pid)["tracks"]] == ["ytm_0", "ytm_1", "ytm_2"]
    assert client.post(f"/api/playlists/{pid}/order", json={"track_ids": ["ytm_2", "ytm_0", "ytm_1"]}).status_code == 200
    assert [t["id"] for t in _pl(client, pid)["tracks"]] == ["ytm_2", "ytm_0", "ytm_1"]
    assert client.post(f"/api/playlists/{pid}/order", json={"track_ids": ["ytm_2"]}).status_code == 400


def test_adding_a_song_twice_keeps_one_copy(client):
    pid = _new_playlist(client)
    t = {"id": "ytm_x", "title": "X", "artist": "A"}
    client.post(f"/api/playlists/{pid}/tracks", json=t)
    assert client.post(f"/api/playlists/{pid}/tracks", json=t).json()["status"] == "already_in_playlist"
    assert _pl(client, pid)["count"] == 1


def test_rename_playlist(client):
    pid = _new_playlist(client, "Old")
    assert client.post(f"/api/playlists/{pid}/rename", json={"name": "  New name "}).json()["name"] == "New name"
    assert _pl(client, pid)["name"] == "New name"
    assert client.post(f"/api/playlists/{pid}/rename", json={"name": " "}).status_code == 400
    assert client.post("/api/playlists/9999/rename", json={"name": "x"}).status_code == 404


def test_import_playlist_from_a_youtube_music_link(client):
    res = client.post("/api/playlists/import", json={"url": "https://music.youtube.com/playlist?list=PLabc123"}).json()
    assert res["name"] == "Road trip" and res["added"] == 4, "unavailable songs are skipped"
    assert [t["title"] for t in _pl(client, res["id"])["tracks"]] == ["Trip 0", "Trip 1", "Trip 2", "Trip 3"]


def test_import_rejects_bad_links_and_private_playlists(client):
    assert client.post("/api/playlists/import", json={"url": "https://evil.example/?list=PL1"}).status_code == 400
    assert client.post("/api/playlists/import", json={"url": "not a link"}).status_code == 400
    assert client.post("/api/playlists/import", json={"url": "https://youtube.com/playlist?list=PLprivate"}).status_code == 502


def test_playlist_link_parsing():
    f = main._playlist_id_from_link
    assert f("https://www.youtube.com/watch?v=abc&list=PLxyz_1-2") == "PLxyz_1-2"
    assert f("https://youtu.be/abc?list=OLAK5uy_123") == "OLAK5uy_123"
    assert f("VLPLabcdef") == "PLabcdef"
    assert f("https://youtube.com.evil.example/playlist?list=PL1") is None


def test_existing_playlists_keep_their_old_order_after_upgrade(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE playlist_tracks (playlist_id INTEGER, track_id TEXT, source TEXT, title TEXT, artist TEXT, "
                     "thumbnail TEXT, added_at TIMESTAMP, PRIMARY KEY (playlist_id, track_id))")
        conn.execute("INSERT INTO playlist_tracks VALUES (1, 'old', 'ytm', 'Old', 'A', '', '2025-01-01')")
        conn.execute("INSERT INTO playlist_tracks VALUES (1, 'new', 'ytm', 'New', 'A', '', '2025-06-01')")
    monkeypatch.setattr(main, "DB_PATH", db)
    main.migrate_playlist_positions()
    with sqlite3.connect(db) as conn:
        assert [r[0] for r in conn.execute("SELECT track_id FROM playlist_tracks ORDER BY position")] == ["new", "old"]


# ---------- artists, albums, lyrics fallback ----------

def test_search_artists_and_albums(client):
    a = client.get("/api/search/artists?q=diljit").json()["results"]
    assert a == [{"id": "UCartist1", "name": "Diljit", "thumbnail": "https://lh3.test/a=w544-h544"}]
    al = client.get("/api/search/albums?q=ghost").json()["results"][0]
    assert al["id"] == "MPREalbum1" and al["artist"] == "Artist A" and al["year"] == "2024"


def test_artist_page_has_songs_and_albums(client):
    page = client.get("/api/artist/UCartist1").json()
    assert page["name"] == "Artist One" and page["songs"][0]["id"] == "ytm_as1"
    assert [x["title"] for x in page["albums"]] == ["First Album", "Single"]


def test_album_tracks_use_the_album_cover(client):
    page = client.get("/api/album/MPREa").json()
    assert len(page["tracks"]) == 3
    assert all(t["thumbnail"] == "https://lh3.test/cover=w544-h544" for t in page["tracks"])
    assert page["tracks"][0]["album"] == "First Album"


def test_artist_by_name_uses_the_first_artist(client):
    client.get("/api/artist-by-name", params={"name": "Karan Aujla, Ikky & Friend"})
    assert FakeYTMusic.calls[-1] == "Karan Aujla"


def test_lyrics_fall_back_to_youtube_music_with_timestamps(client, net):
    data = client.get("/api/lyrics", params={"title": "Nothing", "artist": "X", "track_id": "ytm_abc"}).json()
    assert net.count("lrclib.net") == 1, "lrclib is still asked first"
    assert data["synced"] is True
    assert data["lyrics"].splitlines() == ["[00:01.00]Pehli line", "[01:05.50]Doosri line"]
    assert "radio:abc" in FakeYTMusic.calls, "a YouTube song id is used directly, without searching"


def test_lyrics_from_lrclib_are_preferred(client, net):
    data = client.get("/api/lyrics", params={"title": "Has Lyrics", "artist": "X"}).json()
    assert data["lyrics"] == "[00:01.00]hello"
    assert not any(c.startswith("lyrics:") for c in FakeYTMusic.calls)


# ---------- phone mode ----------
PHONE = {"x-test-remote": "1"}


def test_other_devices_are_refused_when_phone_mode_is_off(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", False)
    assert client.get("/api/health", headers=PHONE).status_code == 403
    assert client.get("/api/health").status_code == 200, "this computer still works"


def test_phone_must_log_in(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", True)
    assert client.get("/api/health", headers=PHONE).status_code == 401
    r = client.get("/", headers=PHONE, follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login.html"
    assert client.post("/api/login", json={"password": "whatever"}, headers=PHONE).status_code == 403, "no password set yet"


def test_phone_logs_in_with_the_password_set_on_the_computer(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", True)
    assert client.post("/api/lan/password", json={"password": "short"}).status_code == 400
    assert client.post("/api/lan/password", json={"password": "velvet-at-home"}).status_code == 200
    assert client.post("/api/login", json={"password": "wrong-one"}, headers=PHONE).status_code == 401
    r = client.post("/api/login", json={"password": "velvet-at-home"}, headers=PHONE)
    assert r.status_code == 200 and "velvet_session" in r.cookies
    assert client.get("/api/health", headers=PHONE).status_code == 200
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()


def test_computer_only_actions_are_blocked_from_phones(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", True)
    client.post("/api/lan/password", json={"password": "velvet-at-home"})
    client.post("/api/login", json={"password": "velvet-at-home"}, headers=PHONE)
    for method, path in (("post", "/api/lan/password"), ("delete", "/api/lan/sessions"),
                         ("post", "/api/open-folder"), ("post", "/api/scan-local")):
        assert getattr(client, method)(path, headers=PHONE).status_code == 403, path


def test_too_many_wrong_passwords_are_slowed_down(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", True)
    client.post("/api/lan/password", json={"password": "velvet-at-home"})
    for _ in range(5):
        client.post("/api/login", json={"password": "guess"}, headers=PHONE)
    assert client.post("/api/login", json={"password": "velvet-at-home"}, headers=PHONE).status_code == 429


def test_changing_the_password_signs_out_phones(client, monkeypatch):
    monkeypatch.setattr(main, "LAN_MODE", True)
    client.post("/api/lan/password", json={"password": "velvet-at-home"})
    client.post("/api/login", json={"password": "velvet-at-home"}, headers=PHONE)
    assert client.get("/api/health", headers=PHONE).status_code == 200
    client.post("/api/lan/password", json={"password": "a-new-password"})
    assert client.get("/api/health", headers=PHONE).status_code == 401


def test_passwords_are_stored_hashed():
    stored = main._hash_password("velvet-at-home")
    assert "velvet-at-home" not in stored and stored.startswith("pbkdf2$")
    assert main._check_password("velvet-at-home", stored) and not main._check_password("nope", stored)


def test_requests_relayed_by_tunnels_are_not_trusted_as_local():
    """ngrok / Cloudflare Tunnel run on this computer, so their visitors also come from 127.0.0.1."""
    import types
    def req(ip, **headers):
        return types.SimpleNamespace(client=types.SimpleNamespace(host=ip), headers={k.lower(): v for k, v in headers.items()})
    assert REAL_IS_LOCAL(req("127.0.0.1"))
    assert REAL_IS_LOCAL(req("::1"))
    assert not REAL_IS_LOCAL(req("192.168.1.20"))
    assert not REAL_IS_LOCAL(req("127.0.0.1", **{"X-Forwarded-For": "203.0.113.9"}))
    assert not REAL_IS_LOCAL(req("127.0.0.1", **{"CF-Connecting-IP": "203.0.113.9"}))
    assert not REAL_IS_LOCAL(req("127.0.0.1", **{"Forwarded": "for=203.0.113.9"}))


def test_tunnelled_visitors_are_refused_when_phone_mode_is_off(client, monkeypatch):
    monkeypatch.setattr(main, "_is_local_client", REAL_IS_LOCAL)
    monkeypatch.setattr(main, "LAN_MODE", False)
    r = client.get("/api/health", headers={"X-Forwarded-For": "203.0.113.9"})
    assert r.status_code == 403


def test_new_installs_keep_the_library_outside_the_app_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "APP_DIR", tmp_path / "app")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setattr(main.Path, "home", staticmethod(lambda: tmp_path / "home"))
    db = main._default_db_path()
    assert "app" not in db.parts and db.name == "velvet.db" and db.parent.name == "Velvet"


def test_existing_installs_keep_their_database(tmp_path, monkeypatch):
    (tmp_path / "velvet.db").write_bytes(b"")
    monkeypatch.setattr(main, "APP_DIR", tmp_path)
    assert main._default_db_path() == tmp_path / "velvet.db"
