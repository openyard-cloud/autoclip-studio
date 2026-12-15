"""Sharing templates: the `.autoclip-template` file (export and import) and the gallery bundled in the repo.

The file is a zip:

- `manifest.json`  what it is: format and format version, the AutoClip version that made it, name, summary,
                   language, video format, licence and credit;
- `template.json`  the template — its scenes (Fixed / Fill in / Redraw), text slots, sheet columns and the quality
                   check of the template that episodes are compared with — without what only means something on the
                   computer that made it (its video, brand kit, music library file, cloned voice);
- `project/…`      its HyperFrames project: frames, the voice of its fixed scenes, images and fonts;
- `preview.jpg`    a still, and `preview.mp4` when it is small.

Importing never trusts the file: it is size-limited (and checked while unpacking, so a zip that lies about its sizes
is caught), every path has to stay inside the folder it is unpacked into, only the file types a template uses are
allowed, and the template has to match its project. It lands in DATA_DIR's templates folder, ready to use, with no
Claude call.

A template is code (HTML and JavaScript, run by HyperFrames' headless Chrome and the preview player): import files
from people you trust. The gallery's templates (`examples/templates/`, each with a small poster) are added to the
repo by pull request, so they are reviewed first.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import time
import uuid
import zipfile
import zlib
from pathlib import Path

from . import __version__, design, motion, render, sheets, templates
from .config import ROOT

FORMAT = "autoclip-template"
FORMAT_VERSION = 1
SUFFIX = ".autoclip-template"
GALLERY_DIR = ROOT / "examples" / "templates"
MAX_FILE = 300 * 1024 * 1024  # the file itself
MAX_TOTAL = 800 * 1024 * 1024  # everything in it, unpacked
MAX_ENTRY = 300 * 1024 * 1024
MAX_ENTRIES = 3000
MAX_RATIO = 200  # unpacked / packed size of one file above which it is a zip bomb
MAX_JSON = 2 * 1024 * 1024
PREVIEW_MAX = 30 * 1024 * 1024
ALLOWED = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".md", ".txt", ".svg", ".png", ".jpg", ".jpeg", ".webp",
           ".gif", ".avif", ".wav", ".mp3", ".m4a", ".aac", ".ogg", ".mp4", ".webm", ".mov", ".woff", ".woff2", ".ttf",
           ".otf", ".vtt", ".srt"}
TOP = {"manifest.json", "template.json", "preview.jpg", "preview.mp4"}
SKIP_DIRS = {".autoclip", ".claude", "renders", "artifacts", "node_modules", "source", "capture", ".git"}
SKIP_FILES = {"agent.log", "BRIEF.md", ".DS_Store"}  # BRIEF.md has the first video's instructions
FORMATS = ("shorts", "tiktok", "youtube", "square")
_EDGE_VOICE = re.compile(r"^[a-z]{2,3}-[A-Z]{2,4}(-[A-Za-z]+)?-\w+Neural$")
_KEEP = ("name", "summary", "episode_prompt", "format", "language", "voice", "voice_rate", "sfx", "duration", "example",
         "scenes", "baseline", "columns")


def slug(name: str) -> str:
    """A file name for a template: “Món ngon · 3 bước” → mon-ngon-3-buoc."""
    words = re.split(r"[\W_]+", " ".join(sheets.norm(w) for w in name.split()))
    return "-".join(w for w in words if w)[:60].strip("-") or "template"


# ------------------------------------------------------------------ export

def _project_files(root: Path):
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root)
        if f.is_symlink() or not f.is_file() or any(p in SKIP_DIRS for p in rel.parts[:-1]) or rel.name in SKIP_FILES:
            continue
        if rel.parts[0] == ".hyperframes" and f.suffix == ".json":  # HyperFrames' own state (with this computer's paths)
            continue
        if f.suffix.lower() in ALLOWED:
            yield f, rel.as_posix()


def manifest(t: dict, licence: str = "", credit: str = "", url: str = "") -> dict:
    return {"format": FORMAT, "format_version": FORMAT_VERSION, "autoclip_version": __version__,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "name": t["name"],
            "summary": t.get("summary", ""), "language": t["language"], "video_format": t["format"],
            "duration": t.get("duration"), "scenes": len(t["scenes"]), "licence": licence.strip()[:120],
            "credit": credit.strip()[:200], "url": url.strip()[:300]}


async def export(tid: str, licence: str = "", credit: str = "", url: str = "") -> Path:
    """The template as a `.autoclip-template` file (written next to it, replaced on each export)."""
    t = templates.get(tid)
    if not t or t["status"] != "ready":
        raise ValueError("Only a ready template can be exported")
    d = templates._dir(tid)
    still = templates.cover(tid)
    if not still.exists() and templates.preview(tid).exists():
        still = await render.thumbnail(templates.preview(tid))
    out = d / "export" / f"{slug(t['name'])}{SUFFIX}"
    out.parent.mkdir(exist_ok=True)
    tmp = out.with_suffix(".tmp")
    portable = {k: t.get(k) for k in _KEEP if k in t}
    portable["voice"] = t.get("voice") if _EDGE_VOICE.match(t.get("voice") or "") else ""
    portable["columns"] = sheets.columns(t)
    portable["music"] = "none" if t.get("music") == "none" else ""  # a library file is this computer's; the bed in
    # the project (assets/music) travels with it
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(t, licence, credit, url), ensure_ascii=False, indent=2))
        z.writestr("template.json", json.dumps(portable, ensure_ascii=False, indent=2))
        for f, rel in _project_files(templates.project(tid)):
            z.write(f, f"project/{rel}")
        if still.exists():
            z.write(still, "preview.jpg")
        if templates.preview(tid).exists() and templates.preview(tid).stat().st_size <= PREVIEW_MAX:
            z.write(templates.preview(tid), "preview.mp4", compress_type=zipfile.ZIP_STORED)
    tmp.replace(out)
    t["share"] = {"licence": licence.strip()[:120], "credit": credit.strip()[:200], "url": url.strip()[:300]}
    templates._save(t)
    return out


# ------------------------------------------------------------------ import

def _safe_name(name: str) -> str:
    """A path inside the zip, or ValueError: relative, forward slashes, no `..`, no drive letter, nothing odd."""
    if (not name or "\\" in name or "\0" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name)
            or any(p in ("", ".", "..") for p in name.rstrip("/").split("/"))):
        raise ValueError(f"The file has an unsafe path: {name[:80]}")
    return name


def check_zip(z: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """The files to unpack, after the limits, paths and file types are checked."""
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ValueError(f"The file holds {len(infos)} files; {MAX_ENTRIES} at most")
    total, files = 0, []
    for info in infos:
        name = _safe_name(info.filename)
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError(f"The file holds a link, which isn't allowed: {name[:80]}")
        if info.is_dir():
            continue
        if name not in TOP and not name.startswith("project/"):
            raise ValueError(f"Unexpected file in the template: {name[:80]}")
        if name.startswith("project/") and Path(name).suffix.lower() not in ALLOWED:
            raise ValueError(f"A template can't hold this type of file: {name[:80]}")
        if info.file_size > MAX_ENTRY:
            raise ValueError(f"A file in the template is too big: {name[:80]}")
        if info.file_size > 1024 * 1024 and info.file_size > MAX_RATIO * max(1, info.compress_size):
            raise ValueError("The file unpacks to far more than its size (a zip bomb?)")
        total += info.file_size
        if total > MAX_TOTAL:
            raise ValueError("The template is too big once unpacked (800 MB at most)")
        files.append(info)
    names = {i.filename for i in files}
    for need in ("manifest.json", "template.json", "project/index.html", "project/STORYBOARD.md"):
        if need not in names:
            raise ValueError(f"This isn't an AutoClip template: {need} is missing")
    return files


def _read_json(z: zipfile.ZipFile, name: str) -> dict:
    with z.open(name) as f:
        raw = f.read(MAX_JSON + 1)
    if len(raw) > MAX_JSON:
        raise ValueError(f"{name} is too big")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ValueError(f"{name} can't be read")
    if not isinstance(data, dict):
        raise ValueError(f"{name} can't be read")
    return data


def read_manifest(z: zipfile.ZipFile) -> dict:
    m = _read_json(z, "manifest.json")
    if m.get("format") != FORMAT:
        raise ValueError("This isn't an AutoClip template")
    if not isinstance(m.get("format_version"), int) or m["format_version"] > FORMAT_VERSION:
        raise ValueError("This template was made by a newer AutoClip — update AutoClip to open it")
    return m


def _unpack(z: zipfile.ZipFile, files: list[zipfile.ZipInfo], dest: Path):
    """Unpack, counting the bytes really written: a zip whose headers lie about sizes stops at the limits."""
    base, total = dest.resolve(), 0
    for info in files:
        target = (base / info.filename).resolve()
        if not target.is_relative_to(base):
            raise ValueError(f"The file has an unsafe path: {info.filename[:80]}")
        target.parent.mkdir(parents=True, exist_ok=True)
        written = 0
        try:
            with z.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(1024 * 1024):
                    written += len(chunk)
                    total += len(chunk)
                    if written > info.file_size or total > MAX_TOTAL:
                        raise ValueError("The file unpacks to more than it says (a zip bomb?)")
                    out.write(chunk)
        except (zipfile.BadZipFile, zlib.error, EOFError):  # zipfile stops at the size the header says; the CRC fails
            raise ValueError(f"The file is damaged: {info.filename[:80]}")


def _text(v, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit]


def clean(data: dict, root: Path) -> dict:
    """The template in a file, checked against its project; ValueError when they don't match."""
    try:
        found = {s["id"]: s for s in design.scenes(root)}
    except Exception:
        raise ValueError("The template's project can't be read")
    raw = data.get("scenes")
    if not isinstance(raw, list) or not raw:
        raise ValueError("The template has no scenes")
    scenes = []
    for n, s in enumerate(raw, 1):
        if not isinstance(s, dict) or s.get("id") not in found or s.get("kind") not in templates.KINDS:
            raise ValueError(f"Scene {n} of the template isn't in its project")
        f = found[s["id"]]
        slots = []
        for sl in s.get("slots") or []:
            i = sl.get("index") if isinstance(sl, dict) else None
            if not isinstance(i, int) or not 0 <= i < len(f["texts"]):
                raise ValueError(f"Scene {n} of the template has a text its project doesn't have")
            orig = f["texts"][i]
            slots.append({"index": i, "label": _text(sl.get("label") or orig, 60), "original": orig,
                          "max_chars": max(1, min(500, int(sl.get("max_chars") or len(orig) + 4))),
                          "case": "upper" if sl.get("case") == "upper" else "as-is"})
        media = []
        for m in s.get("media") or []:
            i = m.get("index") if isinstance(m, dict) else None
            if not isinstance(i, int) or not 0 <= i < len(f["media"]):
                raise ValueError(f"Scene {n} of the template has an image its project doesn't have")
            media.append({"index": i, "label": _text(m.get("label"), 60)})
        narration = _text(s.get("narration"), 2000)
        voice_s = s.get("voice_s")
        scenes.append({"id": s["id"], "frame": n, "src": f["src"], "kind": s["kind"],
                       "purpose": _text(s.get("purpose"), 300), "narration": narration, "words": len(narration.split()),
                       "voice_s": float(voice_s) if isinstance(voice_s, (int, float)) else None,
                       "slots": slots if s["kind"] != "fixed" else [], "media": media if s["kind"] != "fixed" else []})
    rate = data.get("voice_rate")
    t = {"name": _text(data.get("name"), 80) or "Template", "summary": _text(data.get("summary"), 300),
         "episode_prompt": _text(data.get("episode_prompt"), 200), "example": _text(data.get("example"), 300),
         "format": data.get("format") if data.get("format") in FORMATS else "shorts",
         "language": _text(data.get("language"), 40) or "English",
         "voice": data.get("voice") if _EDGE_VOICE.match(str(data.get("voice") or "")) else "",
         "voice_rate": float(rate) if isinstance(rate, (int, float)) and 0.5 <= rate <= 2 else 1.0,
         "sfx": data.get("sfx") is not False, "music": "none" if data.get("music") == "none" else "", "brand_id": None,
         "duration": design.state(root)["duration"], "scenes": scenes,
         "baseline": [{"key": str(i["key"])[:500], **{k: i.get(k) for k in ("kind", "severity", "text", "message", "time")}}
                      for i in data.get("baseline") or [] if isinstance(i, dict) and i.get("key")][:500]}
    try:
        t["columns"] = sheets.clean_columns(t, data["columns"]) if data.get("columns") else sheets.default_columns(t)
    except (ValueError, TypeError):
        t["columns"] = sheets.default_columns(t)
    return t


def import_bytes(data: bytes, origin: dict | None = None) -> dict:
    """Import a `.autoclip-template` file into DATA_DIR: a ready template (no Claude call)."""
    if len(data) > MAX_FILE:
        raise ValueError("That file is too big (300 MB at most)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("This isn't an AutoClip template")
    with z:
        files = check_zip(z)
        m = read_manifest(z)
        tid = uuid.uuid4().hex[:12]
        templates.TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        tmp = templates.TEMPLATES_DIR / f".import-{tid}"
        try:
            _unpack(z, files, tmp)
            t = clean(json.loads((tmp / "template.json").read_text(encoding="utf-8")), tmp / "project")
            if (tmp / "preview.jpg").exists():
                (tmp / "preview.jpg").rename(tmp / "cover.jpg")
            (tmp / "template.json").unlink()
            (tmp / "manifest.json").unlink()
            t.update(id=tid, status="ready", error=None, source=None, created_at=time.time(),
                     imported={"name": _text(m.get("name"), 80), "licence": _text(m.get("licence"), 120),
                               "credit": _text(m.get("credit"), 200), "url": _text(m.get("url"), 300),
                               "autoclip_version": _text(m.get("autoclip_version"), 40), **(origin or {})})
            tmp.rename(templates.TEMPLATES_DIR / tid)
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    motion.link_skills(templates.project(tid))
    templates._save(t)
    return t


# ------------------------------------------------------------------ gallery

def _gallery_file(gid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", gid or ""):
        raise ValueError("Unknown gallery template")
    f = GALLERY_DIR / f"{gid}{SUFFIX}"
    if not f.is_file():
        raise ValueError("Unknown gallery template")
    return f


def gallery() -> list[dict]:
    """The templates bundled in `examples/templates/`, with whether one is already among yours."""
    have = {t.get("imported", {}).get("gallery"): t["id"] for t in templates.list_all() if t.get("imported")}
    out = []
    for f in sorted(GALLERY_DIR.glob(f"*{SUFFIX}")):
        gid = f.name[:-len(SUFFIX)]
        try:
            with zipfile.ZipFile(f) as z:
                m = read_manifest(z)
                t = _read_json(z, "template.json")
        except (ValueError, zipfile.BadZipFile, KeyError):
            continue
        out.append({"id": gid, "name": _text(m.get("name"), 80), "summary": _text(m.get("summary"), 300),
                    "language": m.get("language"), "format": m.get("video_format"), "duration": m.get("duration"),
                    "scenes": m.get("scenes"), "licence": _text(m.get("licence"), 120), "credit": _text(m.get("credit"), 200),
                    "columns": [_text(c.get("name"), 40) for c in t.get("columns") or [] if isinstance(c, dict)][:20],
                    "poster": (GALLERY_DIR / f"{gid}.jpg").is_file(), "template_id": have.get(gid)})
    return out


def gallery_poster(gid: str) -> Path:
    f = _gallery_file(gid).with_name(f"{gid}.jpg")
    if not f.is_file():
        raise ValueError("No poster")
    return f


def use(gid: str) -> dict:
    """“Use this template”: import a gallery template (again, when the first copy was deleted)."""
    return import_bytes(_gallery_file(gid).read_bytes(), {"gallery": gid})
