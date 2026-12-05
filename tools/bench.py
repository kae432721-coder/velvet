"""Measure how fast your running Velvet server answers.

Start Velvet first, then from the repo root:
    python tools/bench.py
    python tools/bench.py --base http://127.0.0.1:8000 --query "arijit singh"

Each slow endpoint is called twice: the 2nd call shows the effect of caching.
"""
import argparse
import time

import httpx


def timed(client, method, url, **kw):
    t = time.perf_counter()
    r = client.request(method, url, **kw)
    return r, (time.perf_counter() - t) * 1000


def ttfb(client, url, headers=None):
    """Time until the first audio bytes arrive (what you feel when you press play or seek)."""
    t = time.perf_counter()
    with client.stream("GET", url, headers=headers or {}) as r:
        for _ in r.iter_bytes(chunk_size=4096):
            break
        return r.status_code, (time.perf_counter() - t) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--query", default="arijit singh")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    rows = []

    with httpx.Client(timeout=60, headers={"Origin": base}) as c:
        for i in (1, 2):
            r, ms = timed(c, "GET", f"{base}/api/home?lang=Hindi")
            rows.append((f"home (Hindi) #{i}", r.status_code, ms))
        for i in (1, 2):
            r, ms = timed(c, "GET", f"{base}/api/search", params={"q": args.query, "source": "ytm", "limit": 15})
            rows.append((f"search #{i}", r.status_code, ms))
        tracks = r.json().get("results", [])
        if tracks:
            t = tracks[0]
            for i in (1, 2):
                r, ms = timed(c, "GET", f"{base}/api/lyrics", params={"title": t["title"], "artist": t["artist"]})
                rows.append((f"lyrics #{i}", r.status_code, ms))

            sid = t["id"]
            st, ms = ttfb(c, f"{base}/api/stream/{sid}")
            rows.append(("stream: press play (1st)", st, ms))
            st, ms = ttfb(c, f"{base}/api/stream/{sid}", {"Range": "bytes=500000-"})
            rows.append(("stream: seek (Range)", st, ms))
            st, ms = ttfb(c, f"{base}/api/stream/{sid}")
            rows.append(("stream: replay", st, ms))

            if len(tracks) > 1:
                nxt = tracks[1]["id"]
                r, _ = timed(c, "POST", f"{base}/api/prefetch/{nxt}")
                if r.status_code == 200:
                    print("Prefetching next track (waiting 15 s, like listening to the current song)...")
                    time.sleep(15)
                    st, ms = ttfb(c, f"{base}/api/stream/{nxt}")
                    rows.append(("stream: skip to prefetched", st, ms))
                else:
                    rows.append(("prefetch endpoint", r.status_code, 0))

        for name in ("stats", "favorites", "downloads"):
            r, ms = timed(c, "GET", f"{base}/api/{name}")
            rows.append((name, r.status_code, ms))

    print(f"\n{'endpoint':30} {'status':>6} {'time':>10}")
    print("-" * 48)
    for name, st, ms in rows:
        flag = "  <-- slow" if ms > 1500 else ""
        print(f"{name:30} {st:>6} {ms:>8.0f} ms{flag}")


if __name__ == "__main__":
    main()
