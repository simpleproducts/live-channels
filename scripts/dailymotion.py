"""Dailymotion live check for channels with a "dailymotionId" (a live video id), through the key-less legacy API.

    GET https://api.dailymotion.com/video/<id>?fields=onair,mode,access_error   (Referer: https://getskywall.app/)

Live means mode == "live", onair is true and access_error is null. access_error codes:
  DM003                off air: kept, not live
  DM016, DM007         embedding refused / geo-blocked: like a YouTube video that can't be embedded
  DM001, DM002, DM005  gone (an HTTP 404 too)
Every checked channel gets a managed "dailymotionLive": true|false. On a channel with no YouTube id, "embeddable" is
Dailymotion's: false (refused, geo-blocked or gone) leaves the channel out of docs/, like a YouTube video that can't
be embedded, and a later live check sets it back to true. On a channel that also has a YouTube id, "live" and
"embeddable" stay YouTube's and only "dailymotionLive" changes. A failed request keeps the previous values.
The API caches its answers for about 15 minutes.

Used by build.py (full build) and refresh_live.py (hourly). Run on its own to refresh sources/:
    python3 -I scripts/dailymotion.py
"""
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.dailymotion.com/video/%s?fields=onair,mode,access_error"
HEADERS = {"User-Agent": "LiveChannelsCatalog/1.0 (https://github.com/simpleproducts/live-channels)",
           "Referer": "https://getskywall.app/", "Accept": "application/json"}
NOEMBED = {"DM016", "DM007"}
GONE = {"DM001", "DM002", "DM005"}


PLAYER_LIB = "https://geo.dailymotion.com/libs/player/%s.js"


def player_alive(pid):
    """True when Dailymotion serves this Player id's configuration, False when it doesn't (an unknown id gets a
    generic library without one), None when the request failed. Apps play Dailymotion lives through it
    (docs/index.json "dailymotionPlayer"): Dailymotion refuses embeds without a Player id."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(PLAYER_LIB % pid, headers=HEADERS), timeout=20) as r:
                return '"autostart_mode"' in r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return False
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(2 * (attempt + 1))
    return None


def fetch(vid):
    """Parsed API answer, {"gone": True} on a 404, or None when the request failed."""
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(API % vid, headers=HEADERS), timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"gone": True}
            time.sleep(5 * (attempt + 1) if e.code == 429 else 2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None


def evaluate(data):
    """-> "live" | "off" | "noembed" | "gone" for an API answer."""
    if data.get("gone"):
        return "gone"
    err = data.get("access_error")
    code = err.get("code") if isinstance(err, dict) else err
    if code in GONE:
        return "gone"
    if code in NOEMBED:
        return "noembed"
    if code:
        return "off"  # DM003 (off air), or any other reason it can't be watched now
    return "live" if data.get("mode") == "live" and data.get("onair") is True else "off"


def check(vid):
    """-> "live" | "off" | "noembed" | "gone", or None when Dailymotion could not be reached."""
    data = fetch(vid)
    return evaluate(data) if isinstance(data, dict) else None


def apply(ch, state):
    """Update a source channel. Returns True when something changed."""
    if state is None:  # request failed: keep what we had, so a network blip doesn't flap the channel
        return False
    keys = ("dailymotionLive", "embeddable")
    before = tuple(ch.get(k) for k in keys)
    ch["dailymotionLive"] = state == "live"
    if not ch.get("youtubeChannelId"):
        if state == "live":
            ch["embeddable"] = True
        elif state in ("noembed", "gone"):
            ch["embeddable"] = False
    return before != tuple(ch.get(k) for k in keys)


def refresh_sources(sources, workers=4):
    """sources: {filename: source dict}. Checks every channel with a dailymotionId, in place; returns the changed files."""
    jobs = [(name, ch) for name, s in sources.items() for ch in s.get("channels", []) if ch.get("dailymotionId")]
    if not jobs:
        return set()
    with ThreadPoolExecutor(workers) as ex:
        states = list(ex.map(lambda j: check(j[1]["dailymotionId"]), jobs))
    files = set()
    for (name, ch), state in zip(jobs, states):
        if state in ("noembed", "gone"):
            print("  dailymotion %s/%s (%s): %s" % (sources[name]["code"], ch["id"], ch["dailymotionId"],
                  "embedding refused or geo-blocked" if state == "noembed" else "video gone, replace or remove the id"),
                  file=sys.stderr)
        if apply(ch, state):
            files.add(name)
    count = {s: states.count(s) for s in ("live", "off", "noembed", "gone", None)}
    print("dailymotion: %d channels, %d live, %d off air, %d not embeddable, %d gone, %d failed, %d files updated"
          % (len(jobs), count["live"], count["off"], count["noembed"], count["gone"], count[None], len(files)),
          file=sys.stderr)
    return files


def main():
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from common import read_source, source_files, write_source
    sources = {n: read_source(n) for n in source_files()}
    for name in sorted(refresh_sources(sources)):
        write_source(sources[name])


if __name__ == "__main__":
    main()
