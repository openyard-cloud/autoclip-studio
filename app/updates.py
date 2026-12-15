"""The "new version" notice. At most once a day, while the app is open, ask GitHub for AutoClip's newest release and
say so when it's newer than this copy. The answer and the time are kept in DATA_DIR, so restarts don't ask again.

Nothing about the user is sent: a plain, unauthenticated request with a short timeout. Offline or a GitHub error
keeps the last known answer and waits for the next day, never an error in the UI. Turned off in Connections → Updates.
"""
import asyncio
import json
import logging
import re
import time

import httpx

from . import __version__, changelog, settings
from .config import DATA_DIR

REPO = "openyard-cloud/autoclip-studio"
API = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
RELEASES = f"https://github.com/{REPO}/releases"
CACHE = DATA_DIR / "update-check.json"
EVERY = 24 * 3600  # seconds between checks
TIMEOUT = 5

log = logging.getLogger("autoclip.updates")
_lock = asyncio.Lock()  # two tabs opening at once ask GitHub once


def parse_version(tag) -> tuple[int, int, int] | None:
    """`v1.2.3` or `1.2.3` as numbers, so 0.10.0 sorts after 0.9.0. Anything else (pre-release suffixes too) is None."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(tag or "").strip())
    return tuple(int(n) for n in m.groups()) if m else None


def newer(version, than) -> bool:
    a, b = parse_version(version), parse_version(than)
    return bool(a and b and a > b)


def _link(url) -> str:
    """The release page, only ever a link into this repository on GitHub (the UI puts it in an <a href>)."""
    url = str(url or "")
    return url if url.startswith(RELEASES + "/") and not re.search(r'[\s"<>\']', url) else RELEASES


def pick_latest(releases) -> dict | None:
    """The highest published version among GitHub's releases: drafts, pre-releases and tags that aren't vX.Y.Z don't count."""
    best = None
    for r in releases if isinstance(releases, list) else []:
        if not isinstance(r, dict) or r.get("draft") or r.get("prerelease"):
            continue
        v = parse_version(r.get("tag_name"))
        if v and (best is None or v > best[0]):
            best = (v, r)
    if not best:
        return None
    v, r = best
    return {"version": ".".join(map(str, v)), "url": _link(r.get("html_url")),
            "points": changelog.points(r.get("body") or ""), "published_at": r.get("published_at")}


def _clean(latest) -> dict | None:
    """A cached release, if it still has the shape the UI expects (the file may be old or edited by hand)."""
    if not isinstance(latest, dict) or not parse_version(latest.get("version")):
        return None
    pts = latest.get("points")
    return {"version": str(latest["version"]).removeprefix("v"), "url": _link(latest.get("url")),
            "points": [str(p) for p in pts][:6] if isinstance(pts, list) else [], "published_at": latest.get("published_at")}


def _read_cache() -> dict:
    try:
        data = json.loads(CACHE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_cache(data: dict):
    try:
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1))
        tmp.replace(CACHE)
    except OSError as e:
        log.info("update check: couldn't save %s: %s", CACHE, e)


async def _fetch():
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"AutoClipStudio/{__version__} (+https://github.com/{REPO})"}
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=headers) as c:
        r = await c.get(API)
        r.raise_for_status()
        return r.json()


async def check(now: float | None = None) -> dict:
    """The cached answer `{checked_at, latest}`, asked again from GitHub when it's a day old. Never raises."""
    now = time.time() if now is None else now
    async with _lock:
        cache = _read_cache()
        checked = cache.get("checked_at")
        if isinstance(checked, (int, float)) and 0 <= now - checked < EVERY:  # a clock set back asks again
            return {"checked_at": checked, "latest": _clean(cache.get("latest"))}
        try:
            cache = {"checked_at": now, "latest": pick_latest(await _fetch())}
        except Exception as e:  # offline, timeout, rate limit, bad JSON: keep what we knew, try tomorrow
            log.info("update check failed: %s", e)
            cache = {"checked_at": now, "latest": _clean(cache.get("latest")), "failed": True}
        _write_cache(cache)
        return cache


async def status(now: float | None = None) -> dict:
    """What the UI shows: this version, whether checking is on, and a newer release if there is one."""
    cfg = settings.get("updates")
    out = {"current": __version__, "enabled": bool(cfg["check"]), "checked_at": None, "latest": None,
           "update": False, "dismissed": False}
    if not out["enabled"]:
        return out
    cache = await check(now)
    latest = cache.get("latest")
    out["checked_at"] = cache.get("checked_at")
    if latest and newer(latest["version"], __version__):
        out |= {"latest": latest, "update": True, "dismissed": cfg["dismissed"] == latest["version"]}
    return out
