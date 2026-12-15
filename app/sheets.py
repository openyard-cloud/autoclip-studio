"""Sheets of episodes: a template's series as a table, one row per episode.

A template's Fill in parts become named columns: each on-screen text slot (a text or a number), each image that
changes per episode, each scene's narration and, for a Redraw scene, the subject to redraw; the "Topic" column says
what the episode is about. The sheet is pasted from Google Sheets or Excel (tab-separated) or uploaded as a CSV file,
its header row names its columns, and they are matched to the template's columns by name.

A row whose narrations are all in the sheet is built without any Claude call: its texts, images and narration go
straight into a copy of the template's project. When a narration is missing, Claude writes it (the same one small
call as an episode typed as a single line, which is a sheet with one column: the topic) and keeps what the sheet
gives. Image cells are a link (downloaded into DATA_DIR, with size and type limits) or the name of an uploaded file.
"""
from __future__ import annotations

import csv
import difflib
import hashlib
import io
import ipaddress
import json
import re
import socket
import unicodedata
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image

from . import design, templates

MAX_ROWS = templates.MAX_EPISODES  # one sheet is one batch
MAX_COLUMNS = 40
MAX_CELL = 4000  # characters
MAX_SHEET = 1_000_000  # characters of pasted text / bytes of an uploaded CSV
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_TYPES = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif"}
KINDS = ("text", "number", "image")
SHARP = 0.9  # an image at least this share of its place, in both directions, looks sharp (as in the Design tab)
_NUMBER = re.compile(r"^[^\d\-+]{0,4}[-+]?\d[\d\s.,'’]*(\.\d+)?\s*[^\d]{0,12}$")


class CellError(ValueError):
    """A problem with a cell the UI can translate: `key` is the English message (and translation key), `vars` fill it."""

    def __init__(self, key: str, **vars):
        self.key, self.vars = key, {k: str(v) for k, v in vars.items()}
        super().__init__(key.format(**self.vars))


# ------------------------------------------------------------------ reading a sheet

def parse(text: str) -> dict:
    """Pasted cells (tab-separated) or a CSV file → {"header": [names], "rows": [[cells]]}.

    Quoted cells may hold the delimiter, quotes and line breaks (what Google Sheets and Excel copy for a cell with
    several lines). A byte order mark is dropped. A single column whose first line isn't a column name of the
    template is a plain list (see `suggest_mapping`), so the header is kept as given here.
    """
    if len(text) > MAX_SHEET:
        raise ValueError("The sheet is too big (1 MB at most)")
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("The sheet is empty")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    try:
        table = [[c.strip() for c in r] for r in reader]
    except csv.Error as e:
        raise ValueError(f"The sheet can't be read: {e}")
    table = [r for r in table if any(r)]
    width = max(len(r) for r in table)
    if width > MAX_COLUMNS:
        raise ValueError(f"The sheet has {width} columns; {MAX_COLUMNS} at most")
    header, rows = _names(table[0] + [""] * (width - len(table[0]))), [r + [""] * (width - len(r)) for r in table[1:]]
    if len(rows) > MAX_ROWS:
        raise ValueError(f"The sheet has {len(rows)} rows; at most {MAX_ROWS} episodes in one batch — split it")
    if any(len(c) > MAX_CELL for r in rows for c in r):
        raise ValueError(f"A cell is longer than {MAX_CELL} characters")
    return {"header": header, "rows": rows}


def _delimiter(text: str) -> str:
    """Tab when the first line has one (outside quotes), else whichever of , and ; it has more of."""
    first, quoted = [], False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        elif ch == "\n" and not quoted:
            break
        elif not quoted:
            first.append(ch)
    line = "".join(first)
    if "\t" in line:
        return "\t"
    return ";" if line.count(";") > line.count(",") else ","


def _names(cells: list[str]) -> list[str]:
    out = []
    for i, c in enumerate(cells):
        name = " ".join(c.split())[:60] or f"Column {i + 1}"
        base, n = name, 2
        while name in out:
            name, n = f"{base} {n}", n + 1
        out.append(name)
    return out


def norm(name: str) -> str:
    """A column name for matching: no accents, case, spaces or punctuation (“Tên món” ≈ “ten mon” ≈ “TEN_MON”)."""
    s = unicodedata.normalize("NFKD", name.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[\W_]+", "", "".join(c for c in s if not unicodedata.combining(c)).casefold())


# ------------------------------------------------------------------ a template's columns

def targets(t: dict) -> dict[str, dict]:
    """Every part of a template a column can fill, by key: "topic", "text:<scene>:<i>", "media:<scene>:<i>",
    "narration:<scene>", "subject:<scene>" (Redraw scenes)."""
    out = {"topic": {"what": "topic", "kinds": ("text",)}}
    for s in t.get("scenes") or []:
        if s["kind"] == "fixed":
            continue
        for sl in s["slots"]:
            out[f"text:{s['id']}:{sl['index']}"] = {"what": "text", "scene": s, "slot": sl, "kinds": ("text", "number")}
        for m in s.get("media") or []:
            out[f"media:{s['id']}:{m['index']}"] = {"what": "media", "scene": s, "index": m["index"], "kinds": ("image",)}
        out[f"narration:{s['id']}"] = {"what": "narration", "scene": s, "kinds": ("text",)}
        if s["kind"] == "redraw":
            out[f"subject:{s['id']}"] = {"what": "subject", "scene": s, "kinds": ("text",)}
    return out


def default_columns(t: dict) -> list[dict]:
    """One column per Fill in part, named after it (the labels Claude gave the slots when the template was made)."""
    cols, names = [], []

    def add(name: str, kind: str, to: str, **extra):
        base, n = (" ".join(name.split())[:40] or "Column"), 2
        name = base
        while norm(name) in names:
            name, n = f"{base} {n}", n + 1
        names.append(norm(name))
        cols.append({"name": name, "kind": kind, "to": to, **extra})

    add("Topic", "text", "topic")
    for s in t.get("scenes") or []:
        if s["kind"] == "fixed":
            continue
        for sl in s["slots"]:
            add(sl["label"] or f"Text {s['frame']}.{sl['index'] + 1}", "number" if is_number(sl["original"]) else "text",
                f"text:{s['id']}:{sl['index']}")
        for m in s.get("media") or []:
            add(m.get("label") or f"Image {s['frame']}", "image", f"media:{s['id']}:{m['index']}", everywhere=True)
    for s in t.get("scenes") or []:
        if s["kind"] != "fixed":
            add(f"Narration {s['frame']}", "text", f"narration:{s['id']}")
        if s["kind"] == "redraw":
            add(f"Subject {s['frame']}", "text", f"subject:{s['id']}")
    return cols


def columns(t: dict) -> list[dict]:
    return t.get("columns") or default_columns(t)


def clean_columns(t: dict, cols: list[dict]) -> list[dict]:
    """The columns the user set (names, kinds, what each fills), checked against the template."""
    valid, out, seen = targets(t), [], set()
    for c in cols:
        if not isinstance(c, dict):
            raise ValueError("Each column needs a name and what it fills")
        name = " ".join(str(c.get("name") or "").split())[:40]
        to, kind = str(c.get("to") or ""), str(c.get("kind") or "text")
        if not name:
            raise ValueError("Every column needs a name")
        if norm(name) in seen:
            raise ValueError(f"Two columns are called “{name}”")
        if to not in valid:
            raise ValueError(f"The column “{name}” fills a part this template doesn't have")
        if to in [o["to"] for o in out]:
            raise ValueError(f"Two columns fill the same part (“{name}”)")
        if kind not in valid[to]["kinds"]:
            kind = valid[to]["kinds"][0]
        seen.add(norm(name))
        out.append({"name": name, "kind": kind, "to": to, **({"everywhere": bool(c.get("everywhere"))} if kind == "image" else {})})
    if len(out) > MAX_COLUMNS:
        raise ValueError(f"{MAX_COLUMNS} columns at most")
    return out


def is_number(text: str) -> bool:
    """A number as people type it in a sheet: 42, 1,234.5, 6 779 km, $3.50, 12%, -4 °C."""
    return bool(_NUMBER.match(text.strip())) and any(c.isdigit() for c in text)


def required(t: dict, col: dict) -> bool:
    """A text or number column in the sheet must be filled in every row (a column left out of the sheet is written by
    Claude); an empty narration Claude writes, an empty image or subject stays as in the template."""
    return targets(t).get(col["to"], {}).get("what") == "text"


def suggest_mapping(cols: list[dict], header: list[str], current: dict | None = None) -> dict[str, str]:
    """Which sheet column fills each template column: the same name first (ignoring accents, case and spaces), then
    one name inside the other, then the closest name. A column the user already matched keeps its match."""
    current = {k: v for k, v in (current or {}).items() if v in header}
    out, used = {}, set(current.values())
    keys = {h: norm(h) for h in header}
    for c in cols:
        if c["name"] in current:
            out[c["name"]] = current[c["name"]]
            continue
        n, free = norm(c["name"]), [h for h in header if h not in used]
        pick = next((h for h in free if keys[h] == n), None)
        if not pick and len(n) >= 3:
            pick = next((h for h in free if len(keys[h]) >= 3 and (n in keys[h] or keys[h] in n)), None)
        if not pick:
            close = difflib.get_close_matches(n, [keys[h] for h in free], n=1, cutoff=0.75)
            pick = next((h for h in free if close and keys[h] == close[0]), None)
        out[c["name"]] = pick or ""
        if pick:
            used.add(pick)
    return out


def as_list(sheet: dict, cols: list[dict]) -> dict:
    """A single column that names no template column is a list of topics, one per line (the header is a row too)."""
    header = sheet["header"]
    if len(header) == 1 and not any(norm(header[0]) == norm(c["name"]) for c in cols):
        topic = next((c["name"] for c in cols if c["to"] == "topic"), "Topic")
        return {"header": [topic], "rows": [[header[0]], *sheet["rows"]][:MAX_ROWS]}
    return sheet


# ------------------------------------------------------------------ checking a row

def _problem(column: str, level: str, message: str, **extra) -> dict:
    return {"column": column, "level": level, "message": message, **extra}


def sheet_problems(t: dict, cols: list[dict], mapping: dict, header: list[str]) -> list[dict]:
    """What is wrong with the whole sheet: a column that must be filled but has no column of the sheet."""
    out = []
    for c in cols:
        h = mapping.get(c["name"]) or ""
        if h and h not in header:
            out.append(_problem(c["name"], "error", "The sheet has no column “{name}”", vars={"name": h}))
    if not any(mapping.get(c["name"]) in header for c in cols if c["to"] in ("topic",) or c["to"].startswith("text:")):
        out.append(_problem("", "error", "Pick at least the column that says what each episode is about"))
    return out


def cells(cols: list[dict], mapping: dict, header: list[str], row: list[str]) -> dict[str, str]:
    """A row's value for each template column ("" when it has no column in the sheet)."""
    at = {h: i for i, h in enumerate(header)}
    return {c["name"]: (row[at[mapping[c["name"]]]] if mapping.get(c["name"]) in at and at[mapping[c["name"]]] < len(row)
                        else "").strip() for c in cols}


def check_row(t: dict, cols: list[dict], mapping: dict, header: list[str], row: list[str], tid: str,
              fetch: bool = False) -> list[dict]:
    """A row's problems, per column: errors stop the row from being made, warnings are worth a look. A text too long
    for its slot comes with `fit`, the text cut to fit (what the episode would show)."""
    valid, values, out = targets(t), cells(cols, mapping, header, row), []
    for c in cols:
        v, target = values[c["name"]], valid.get(c["to"])
        if not target or not mapping.get(c["name"]):
            continue
        if not v:
            if required(t, c):
                out.append(_problem(c["name"], "error", "Missing"))
            continue
        if target["what"] == "text":
            sl = target["slot"]
            text = " ".join(v.split())
            if c["kind"] == "number" and not is_number(v):
                out.append(_problem(c["name"], "error", "Not a number"))
            elif len(text) > sl["max_chars"]:
                out.append(_problem(c["name"], "warn", "{n} characters; {max} fit", vars={"n": len(text), "max": sl["max_chars"]},
                                    fit=templates._fit(text, sl)))
        elif target["what"] == "narration":
            words, want = len(v.split()), target["scene"].get("words") or 0
            if want and not 0.5 * want <= words <= 1.6 * want:
                out.append(_problem(c["name"], "warn", "{n} words; about {m} fit the scene", vars={"n": words, "m": want}))
        elif target["what"] == "media":
            try:
                img = image(tid, v, fetch)
            except CellError as e:
                out.append(_problem(c["name"], "error", e.key, vars=e.vars))
                continue
            if img is None:
                out.append(_problem(c["name"], "info", "Downloaded when you check or make the row"))
                continue
            place = place_size(t, target["scene"], target["index"])
            if place and (img["width"] < place[0] * SHARP or img["height"] < place[1] * SHARP):
                out.append(_problem(c["name"], "warn", "This image is {w}×{h} but fills {W}×{H}, so it will look soft",
                                    vars={"w": img["width"], "h": img["height"], "W": place[0], "H": place[1]}))
    return out


def values(t: dict, cols: list[dict], mapping: dict, header: list[str], row: list[str], tid: str) -> dict:
    """What a row puts into an episode: {"topic", "title" (when the sheet has the Topic column), "texts": {scene: {i:
    text}}, "media": {scene: {i: {file, everywhere}}}, "narration": {scene: text}, "subject": {scene: text}}. Images
    must already be resolved."""
    valid, got = targets(t), cells(cols, mapping, header, row)
    out = {"topic": "", "texts": {}, "media": {}, "narration": {}, "subject": {}}
    first = ""
    for c in cols:
        v, target = got[c["name"]], valid.get(c["to"])
        if not v or not target:
            continue
        what, sid = target["what"], target.get("scene", {}).get("id")
        if what == "topic":
            out["topic"] = out["title"] = " ".join(v.split())[:500]
        elif what == "text":
            out["texts"].setdefault(sid, {})[str(target["slot"]["index"])] = " ".join(v.split())
            first = first or " ".join(v.split())
        elif what == "media":
            img = image(tid, v, fetch=False)
            if img:
                out["media"].setdefault(sid, {})[str(target["index"])] = {"file": img["file"], "everywhere": bool(c.get("everywhere"))}
        else:
            out[what][sid] = " ".join(v.split())
    out["topic"] = out["topic"] or first[:500]
    return out


def needs_claude(t: dict, vals: dict, mode: str = "fill") -> bool:
    """A row needs Claude when a scene's narration or one of its texts isn't in the sheet (a list of topics is a sheet
    with one column), or when its Redraw scenes are redrawn."""
    if mode == "redraw" and any(s["kind"] == "redraw" for s in t["scenes"]):
        return True
    return any(s["kind"] != "fixed" and (not vals["narration"].get(s["id"])
                                         or any(str(sl["index"]) not in (vals["texts"].get(s["id"]) or {}) for sl in s["slots"]))
               for s in t["scenes"])


# ------------------------------------------------------------------ images

def images_dir(tid: str) -> Path:
    return templates._dir(tid) / "sheet" / "images"


def _index(tid: str) -> dict:
    f = images_dir(tid) / "index.json"
    return json.loads(f.read_text()) if f.exists() else {"names": {}, "urls": {}}


def _save_index(tid: str, idx: dict):
    f = images_dir(tid) / "index.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(idx, ensure_ascii=False))


def inspect(data: bytes) -> dict:
    """An image's type and size, or ValueError when it isn't a PNG, JPEG, WebP or GIF within the limits."""
    if len(data) > MAX_IMAGE_BYTES:
        raise CellError("The image is too big (20 MB at most)")
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt, (w, h) = im.format, im.size
            if fmt in IMAGE_TYPES and w * h <= MAX_IMAGE_PIXELS:
                im.verify()
    except Exception:
        raise CellError("Not an image AutoClip can use (PNG, JPEG, WebP or GIF)")
    if fmt not in IMAGE_TYPES:
        raise CellError("Not an image AutoClip can use (PNG, JPEG, WebP or GIF)")
    if w * h > MAX_IMAGE_PIXELS:
        raise CellError("The image is too large ({w}×{h}); 40 megapixels at most", w=w, h=h)
    return {"ext": IMAGE_TYPES[fmt], "width": w, "height": h}


def _store(tid: str, data: bytes) -> dict:
    info = inspect(data)
    name = hashlib.sha1(data).hexdigest()[:16] + info["ext"]
    d = images_dir(tid)
    d.mkdir(parents=True, exist_ok=True)
    if not (d / name).exists():
        (d / name).write_bytes(data)
    return {"file": name, "width": info["width"], "height": info["height"]}


def add_upload(tid: str, filename: str, data: bytes) -> dict:
    """An uploaded image; a cell holding its file name uses it."""
    img = _store(tid, data)
    name = Path(filename or "image").name[:120]
    idx = _index(tid)
    idx["names"][name.casefold()] = img
    _save_index(tid, idx)
    return {"name": name, **img}


def image(tid: str, cell: str, fetch: bool = False) -> dict | None:
    """The stored image an image cell names: {file, width, height}. A link not downloaded yet is downloaded when
    `fetch`, else None. ValueError when it can't be used."""
    cell = cell.strip()
    idx = _index(tid)
    if re.match(r"^https?://", cell, re.I):
        if cell in idx["urls"]:
            return idx["urls"][cell]
        if not fetch:
            return None
        img = _store(tid, download(cell))
        idx = _index(tid)
        idx["urls"][cell] = img
        _save_index(tid, idx)
        return img
    if "://" in cell:
        raise CellError("Use an http(s) link or the name of an uploaded image")
    got = idx["names"].get(Path(cell.replace("\\", "/")).name.casefold())
    if not got:
        raise CellError("No uploaded image is called “{name}” — upload it", name=Path(cell).name[:80])
    return got


def image_path(tid: str, file: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16}\.(png|jpg|webp|gif)", file or ""):
        raise ValueError("Unknown image")
    return images_dir(tid) / file


def _public_host(host: str) -> bool:
    """Only addresses on the internet: never this computer or the local network (the app's own API included)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return bool(infos)


def download(url: str, max_redirects: int = 3) -> bytes:
    """An image from a link, at most 20 MB, following a few redirects, each checked again."""
    import httpx

    for _ in range(max_redirects + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise CellError("Use an http(s) link for an image")
        if not _public_host(parts.hostname):
            raise CellError("That image link points to this computer or a local network")
        try:
            with httpx.stream("GET", url, timeout=20, follow_redirects=False,
                              headers={"User-Agent": "AutoClip Studio", "Accept": "image/*"}) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code != 200:
                    raise CellError("The image link answered {code}", code=r.status_code)
                data = bytearray()
                for chunk in r.iter_bytes():
                    data += chunk
                    if len(data) > MAX_IMAGE_BYTES:
                        raise CellError("The image is too big (20 MB at most)")
                return bytes(data)
        except httpx.HTTPError as e:
            raise CellError("Couldn't download the image: {error}", error=e.__class__.__name__)
    raise CellError("The image link redirects too many times")


def place_size(t: dict, scene: dict, index: int) -> tuple[int, int] | None:
    """How big an image is in the video (pixels), best effort without a browser: the tag's width/height, else its
    CSS rule's, else the template's own picture (at most the video's size)."""
    root = templates.project(t["id"])
    try:
        src = (root / scene["src"]).read_text(encoding="utf-8")
        item = design._media(src)[index]
    except (OSError, IndexError, KeyError):
        return None
    raw = item["raw"]
    w, h = _px(raw, "width"), _px(raw, "height")
    if not (w and h):
        names = re.search(r'\sclass="([^"]*)"', raw)
        ident = re.search(r'\sid="([^"]*)"', raw)
        sels = [f".{c}" for c in (names.group(1).split() if names else [])] + ([f"#{ident.group(1)}"] if ident else [])
        for css in re.findall(r"<style\b[^>]*>(.*?)</style\s*>", src, re.S | re.I):
            for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                if any(re.search(rf"(^|[\s,>]){re.escape(s)}(?![\w-])", sel) for s in sels):
                    w = w or _px(body, "width")
                    h = h or _px(body, "height")
    if not (w and h) and item["kind"] == "image" and (rel := design._root_path(item["value"])):
        try:
            with Image.open(root / rel) as im:
                iw, ih = im.size
            st = design.state(root)
            k = min(1.0, st["width"] / iw, st["height"] / ih)
            w, h = w or round(iw * k), h or round(ih * k)
        except Exception:
            return None
    return (int(w), int(h)) if w and h else None


def _px(text: str, prop: str) -> float | None:
    m = re.search(rf'(?:^|[\s;"]){prop}\s*[:=]\s*"?(\d+(?:\.\d+)?)(px)?\b', text)
    return float(m.group(1)) if m else None


# ------------------------------------------------------------------ the sheet kept with a template

def load(tid: str) -> dict:
    f = templates._dir(tid) / "sheet" / "sheet.json"
    s = json.loads(f.read_text()) if f.exists() else {}
    return {"header": s.get("header") or [], "rows": s.get("rows") or [], "mapping": s.get("mapping") or {},
            "made": s.get("made") or {}}


def save(tid: str, s: dict):
    f = templates._dir(tid) / "sheet" / "sheet.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"sheet.{uuid.uuid4().hex[:8]}.tmp")  # two quick edits may save at once
    tmp.write_text(json.dumps({k: s[k] for k in ("header", "rows", "mapping", "made")}, ensure_ascii=False))
    tmp.replace(f)
