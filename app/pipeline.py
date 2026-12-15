"""Topic → Claude scenes → timeline → render → edit loop → export."""
import asyncio
import json
import logging
import random
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from . import activity, audio, brands, claude, compose, context, db, design, editor, formats, layers, motion, references, playbooks, render, settings, tts, usage
from .config import DATA_DIR, VIDEOS_DIR

log = logging.getLogger("pipeline")

# One render at a time; ffmpeg already uses all cores. Claude Motion runs one at a time too.
_render_lock = asyncio.Semaphore(1)
_motion_lock = asyncio.Semaphore(1)

# Live stage label per project while Claude Motion works ("Animating scene 3 of 7").
STAGES: dict[str, str] = {}


def default_engine() -> str:
    return "motion" if motion.status()["code"] in ("ready", "install") else "classic"


def _reporter(pid: str):
    def report(value: int, label: str):
        STAGES[pid] = label
        db.update_project(pid, progress=int(value))
    return report


def _save_version(pid: str, out: Path, tl: dict, note: str, model: str | None = None, effort: str | None = None,
                  edited: bool = False) -> dict:
    p = db.get_project(pid)
    extra = _extra(p)
    version = (p.get("version") or 0) + 1
    extra["versions"].append({"version": version, "file": out.name, "note": note, "at": time.time(),
                              "model": model, "effort": effort, **({"edited": True} if edited else {})})
    db.update_project(pid, timeline=tl, video_path=str(out), version=version, extra=extra,
                      status="ready", progress=100, error=None, publish_result=None)
    return db.get_project(pid)


async def _motion_version(pid: str, note: str, instruction: str | None = None, model: str | None = None,
                          effort: str | None = None) -> dict:
    p = db.get_project(pid)
    model, effort = usage.choose("motion", model or p["request"].get("model"), effort or p["request"].get("effort"))
    out = VIDEOS_DIR / f"{pid}_v{(p.get('version') or 0) + 1}.mp4"
    db.update_project(pid, status="queued", progress=0)
    async with _motion_lock:
        activity.start(pid)
        db.update_project(pid, status="designing", progress=1)
        try:
            report = _reporter(pid)
            if instruction:
                tl = await motion.edit(pid, p["request"], instruction, out, report, model, effort)
            else:
                tl = await motion.create(pid, p["request"], out, report, model, effort)
        finally:
            STAGES.pop(pid, None)
    tl["format"] = p["request"].get("format", "shorts")
    tl["brand_id"] = p["request"].get("brand_id")
    await render.thumbnail(out)
    return _save_version(pid, out, tl, note, model, effort)


async def prepare_request(pid: str) -> dict:
    """Apply the video's project (workspace) settings and, when the topic or project names a website and no
    brand kit was chosen, build/reuse a brand kit from that website."""
    p = db.get_project(pid)
    req = dict(p["request"])
    changed = False
    ws = db.get_workspace(p["workspace_id"]) if p.get("workspace_id") else None
    if ws and not req.get("_workspace_applied"):
        d = ws["data"]
        if not req.get("brand_id") and d.get("brand_id") and brands.get(d["brand_id"]):
            req["brand_id"] = d["brand_id"]
        if d.get("notes"):
            req["notes"] = f"Project instructions: {d['notes']}\n{req.get('notes', '')}".strip()
        own = {m["id"] for m in req.get("context") or []}
        req["context"] = [m for m in d.get("context") or [] if m["id"] not in own] + list(req.get("context") or [])
        req["website"] = req.get("website") or d.get("website") or ""
        if d.get("series"):
            _apply_series(p, req, ws)
        req["_workspace_applied"] = True
        changed = True
    if req.get("github_repo") and not req.get("_github_applied"):
        await _apply_github(pid, req)
        changed = True
    if not req.get("brand_id"):
        domain = brands.find_domain(req.get("website") or "") or brands.find_domain(req.get("topic", ""))
        if domain:
            brand = brands.find_by_website(domain)
            if brand:
                activity.add(pid, f"Using the {brand['name']} brand kit for {domain}")
            else:
                activity.add(pid, f"No brand kit for {domain} yet — building one from the website")
                STAGES[pid] = f"Reading {domain}"
                try:
                    brand = await brands.import_website(domain, report=lambda t: activity.add(pid, t))
                except Exception as e:
                    log.warning("website import failed for %s", domain, exc_info=True)
                    activity.add(pid, f"Couldn't read {domain} ({e.__class__.__name__}) — continuing without its design", "warn")
                    brand = None
            if brand:
                req["brand_id"] = brand["id"]
                changed = True
    if changed:
        db.update_project(pid, request=req)
    return req


def _apply_series(p: dict, req: dict, ws: dict):
    """A project that makes a series: the video is its next episode. It gets its number, knows what the earlier
    episodes covered and what comes next, and keeps the series' voice and music."""
    d = ws["data"]
    earlier = sorted((x for x in db.list_projects(limit=500, workspace_id=ws["id"])
                      if x["id"] != p["id"] and x["created_at"] < p["created_at"]), key=lambda x: x["created_at"])
    n = len(earlier) + 1
    look = d.get("series_look") or {}
    for k in ("voice", "voice_rate", "style_id"):  # the first episode's choices hold for the series
        if look.get(k) and not (k == "style_id" and req.get("engine") != "motion"):
            req[k] = look[k]
    if look.get("music") and not req.get("music") and (audio.MUSIC_DIR / Path(look["music"]).name).exists():
        req["music"] = look["music"]
    nxt = next((i["title"] for i in d.get("ideas") or [] if i.get("status") == "new"), "")
    lines = [f'This video is episode {n} of the series "{ws["name"]}" — an episode, not an ad or a promo.',
             "- Open on this episode's question, tension or most surprising fact in the first seconds: no greeting, "
             "no channel introduction.",
             f'- Title: start it with the episode number in the video\'s language (e.g. "Tập {n}: …" in Vietnamese, '
             f'"Episode {n}: …" in English).',
             "- Build toward a payoff and pay off the opening question before the end.",
             "- End with one line that teases the next episode" + (f' ("{nxt}")' if nxt else "")
             + ", then at most a short invitation to follow the series — no sales pitch.",
             "- Stay consistent with the earlier episodes: same terms and names, never contradict them, don't repeat "
             "what they covered."]
    if earlier:
        lines.append("Earlier episodes (oldest first):")
        for k, x in enumerate(earlier[-12:], n - min(12, len(earlier))):
            meta = x.get("script") or {}
            title = meta.get("title") or x["request"].get("topic", "").split("\n")[0][:100]
            lines.append(f"- Episode {k}: {title}" + (f" — {str(meta['description'])[:200]}" if meta.get("description") else ""))
        if n > 1:
            lines.append("- Right after the opening, one short line may recall the previous episode when it helps; never "
                         "retell it.")
    req["series"] = {"episode": n, "name": ws["name"]}
    req["notes"] = (req.get("notes", "") + "\n\n" + "\n".join(lines)).strip()
    if not look:  # this is the first episode: its voice and look become the series'
        db.save_workspace(ws["id"], ws["name"], {**d, "series_look": {k: req.get(k) for k in ("voice", "voice_rate", "style_id")
                                                                         if req.get(k)}}, ws["created_at"])


def remember_series_music(p: dict, music: str):
    """The first episode's music becomes the series' music."""
    ws = db.get_workspace(p["workspace_id"]) if p.get("workspace_id") else None
    if ws and ws["data"].get("series") and music and not (ws["data"].get("series_look") or {}).get("music"):
        d = ws["data"]
        db.save_workspace(ws["id"], ws["name"], {**d, "series_look": {**(d.get("series_look") or {}), "music": music}},
                          ws["created_at"])


def chapter_marks(tl: dict) -> str:
    """YouTube chapters for the description: "0:00 Title" per chapter, from the rendered scene times."""
    marks = [(s.get("start") or 0, s["chapter"]) for s in tl.get("scenes") or [] if s.get("chapter")]
    if len(marks) < 3:
        return ""
    marks[0] = (0, marks[0][1])  # YouTube needs the first chapter at 0:00
    fmt = lambda t: f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}" if t >= 3600 else f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731
    return "\n".join(f"{fmt(t)} {title}" for t, title in marks)


async def _apply_github(pid: str, req: dict):
    """A repository chosen for the video: its README, description and latest release become source material,
    and (without a brand kit chosen) its kit is reused or built from the repository."""
    repo = req["github_repo"]
    req["_github_applied"] = True
    STAGES[pid] = f"Reading {repo}"
    activity.add(pid, f"Reading {repo} on GitHub")
    try:
        material = await brands.github_material(repo)
        tmp = Path(tempfile.mkdtemp(dir=DATA_DIR))
        try:
            path = tmp / f"{repo.replace('/', '-')}-github.md"
            path.write_text(material["text"])
            meta = context.save(path, path.name)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        req["context"] = [*(req.get("context") or []), meta]
        activity.add(pid, f"Using {repo}: description, README and latest release as source material", "done")
    except Exception as e:
        log.warning("github material failed for %s", repo, exc_info=True)
        activity.add(pid, f"Couldn't read {repo} ({str(e)[:120] or e.__class__.__name__}) — continuing without it", "warn")
        return
    if req.get("brand_id"):
        return
    brand = brands.find_by_repo(repo)
    if brand:
        activity.add(pid, f"Using the {brand['name']} brand kit from {repo}")
    else:
        activity.add(pid, f"No brand kit for {repo} yet — building one from the repository")
        STAGES[pid] = f"Building a brand kit from {repo}"
        try:
            brand = await brands.import_github(repo)
        except Exception as e:
            log.warning("github brand import failed for %s", repo, exc_info=True)
            activity.add(pid, f"Couldn't build a brand kit from {repo} ({e.__class__.__name__}) — continuing without one", "warn")
    if brand:
        req["brand_id"] = brand["id"]


def is_motion(p: dict) -> bool:
    return (p.get("timeline") or {}).get("engine") == "motion" or p["request"].get("engine") == "motion"


def _extra(p: dict) -> dict:
    extra = p.get("extra") or {}
    for k, v in (("versions", []), ("history", []), ("reviews", {})):
        extra.setdefault(k, v)
    return extra


def _fail(pid: str, e: Exception, status: str = "failed"):
    log.exception("project %s failed", pid)
    db.update_project(pid, status=status, error=f"{e.__class__.__name__}: {e}"[:1000])


async def _render_version(pid: str, note: str) -> dict:
    """Render the project's current timeline as the next version."""
    p = db.get_project(pid)
    version = (p.get("version") or 0) + 1
    out = VIDEOS_DIR / f"{pid}_v{version}.mp4"
    async with _render_lock:
        db.update_project(pid, status="rendering", progress=0)
        tl = await render.render_timeline(
            pid, p["timeline"], out, lambda f: db.update_project(pid, progress=int(f * 100))
        )
    extra = _extra(p)
    extra["versions"].append({"version": version, "file": out.name, "note": note, "at": time.time()})
    db.update_project(pid, timeline=tl, video_path=str(out), version=version, extra=extra,
                      status="ready", progress=100, error=None, publish_result=None)
    return db.get_project(pid)


# ---------- the music alone: a new score or volume for a finished video, the picture untouched ----------

def own(v: dict) -> bool:
    """A version made from the project's own sources: not a timeline-editor export, not a copy in another format."""
    return not v.get("edited") and not v.get("of")


def _base_version(p: dict) -> dict | None:
    """The newest version made by Claude Motion or the Design tab (the timeline editor's exports don't match the
    project's audio clips)."""
    return next((v for v in reversed(_extra(p)["versions"]) if own(v)), None)


def music_info(p: dict) -> dict:
    """What the Music card shows: the current bed, its volume, whether Claude composed it and can revise it."""
    tl = p.get("timeline") or {}
    if tl.get("engine") == "classic":
        file = tl.get("music") or ""
        path = audio.MUSIC_DIR / Path(file).name if file and file != "none" else None
        return {"engine": "classic", "file": str(path) if path and path.exists() else "", "volume": tl.get("music_volume") or 0.12,
                "composed": compose.score_path(p["id"]).exists(), "mood": (p.get("script") or {}).get("music") or "",
                "edited": False}
    root = motion.project_root(p["id"])
    if not (root / "index.html").exists():
        return {"engine": "motion", "file": "", "volume": 0.12, "composed": False, "mood": "", "edited": False}
    tracks = layers.motion_audio(root)
    music = tracks["music"][0] if tracks["music"] else None
    base = _base_version(p)
    return {"engine": "motion", "file": str(music[0]) if music else "", "volume": music[2] if music else 0.12,
            "composed": compose.score_path(p["id"]).exists(), "mood": motion.music_mood(root, p["request"]),
            "edited": bool(base and base["version"] != p.get("version")), "base_version": base and base["version"]}


def _set_bed(root: Path, rel: str, volume: float, total: float):
    """Point index.html's music element (and audio_meta.json) at the new bed, so later renders keep it."""
    index = (root / "index.html").read_text(encoding="utf-8")
    el = re.search(r'<audio\s+id="el-bgm"[^>]*>', index, re.S)
    if el:
        new = re.sub(r'src="[^"]*"', f'src="{rel}"', el.group(0))
        new = re.sub(r'data-volume="[^"]*"', f'data-volume="{volume:.3f}"', new)
        index = index.replace(el.group(0), new)
    else:
        at = index.rindex("</audio>") + len("</audio>")
        index = index[:at] + (f'\n      <!-- BGM -->\n      <audio\n        id="el-bgm"\n        src="{rel}"\n        data-start="0"\n'
                              f'        data-duration="{total}"\n        data-track-index="11"\n        data-volume="{volume:.3f}"\n'
                              "      ></audio>") + index[at:]
    (root / "index.html").write_text(index, encoding="utf-8")
    meta_path = root / "audio_meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        meta["bgm"] = {**(meta.get("bgm") or {}), "path": rel, "source": "host", "volume": round(volume, 3)}
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2))


async def change_music(pid: str, instruction: str, volume: float | None):
    """A new version with only the music changed: Claude revises the score (one small call) when there's an
    instruction, and/or the bed's volume changes. Claude Motion: the audio is remixed onto the newest Motion/Design
    picture with ffmpeg (seconds, nothing re-rendered); Quick: the timeline re-renders (about a minute)."""
    p = db.get_project(pid)
    req, tl = p["request"], dict(p.get("timeline") or {})
    info = music_info(p)
    db.update_project(pid, status="rendering", progress=5)
    STAGES[pid] = "Composing the music" if instruction else "Mixing the music"
    note = f"Music: {instruction.strip()[:80]}" if instruction else "Music volume"
    try:
        if info["engine"] == "classic":
            if instruction:
                activity.add(pid, "Claude is rewriting the music")
                starts = [float(s.get("start") or 0) for s in tl.get("scenes") or []]
                total = await render.media_duration(Path(p["video_path"]))
                code, wav = await compose.revise(pid, instruction, starts, total, info["mood"],
                                                 tl.get("voice") != tts.NO_VOICE, req.get("model"))
                item = await audio.music_add(wav, f"Composed for “{(p.get('script') or {}).get('title', '')[:60]}”",
                                             mood=info["mood"][:60], source="composed")
                shutil.rmtree(wav.parent, ignore_errors=True)
                compose.save_score(pid, code)
                tl["music"] = item["file"]
            if volume is not None:
                tl["music_volume"] = round(volume, 3)
            db.update_project(pid, timeline=tl)
            await _render_version(pid, note)
            activity.add(pid, "New music in a new version", "done")
            return
        root = motion.project_root(pid)
        base = _base_version(p)
        if not base or not (root / "index.html").exists():
            raise RuntimeError("This video has no Claude Motion version to change the music of")
        tracks = layers.motion_audio(root)
        voiced = bool(tracks["voice"]) and req.get("voice") != tts.NO_VOICE
        vol = volume if volume is not None else info["volume"]
        version = (p.get("version") or 0) + 1
        if instruction:
            activity.add(pid, "Claude is rewriting the music")
            code, wav = await compose.revise(pid, instruction, tracks["starts"], tracks["total"], info["mood"], voiced,
                                             req.get("model"))
            rel = f"assets/music/composed-v{version}.wav"
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(wav, root / rel)
            shutil.rmtree(wav.parent, ignore_errors=True)
            compose.save_score(pid, code)
            if not info["file"] and volume is None:
                vol = 0.12 * (1 if voiced else tts.MUSIC_BOOST)
        elif info["file"]:
            rel = str(Path(info["file"]).relative_to(root))
        else:
            raise RuntimeError("This video has no music yet — say what music it should have")
        db.update_project(pid, progress=70)
        STAGES[pid] = "Mixing the music"
        mix = root / "music" / "mix.wav"
        mix.parent.mkdir(exist_ok=True)
        await layers._mix(tracks["voice"] + tracks["sfx"] + [(root / rel, 0.0, vol)], tracks["total"], mix)
        out = VIDEOS_DIR / f"{pid}_v{version}.mp4"
        picture = VIDEOS_DIR / base["file"]
        length = await render.media_duration(picture)  # the picture sets the length; the audio is padded or cut to it
        await render._ffmpeg("-i", picture, "-i", mix, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                             "-af", f"apad=whole_dur={length:.3f},atrim=0:{length:.3f}", "-c:a", "aac", "-b:a", "192k",
                             "-movflags", "+faststart", out)
        mix.unlink(missing_ok=True)
        _set_bed(root, rel, vol, tracks["total"])
        await render.thumbnail(out)
        _save_version(pid, out, p["timeline"], note)
        activity.add(pid, f"New music in version {version} — the picture is unchanged", "done")
    except Exception as e:
        _fail(pid, e, status="ready")
    finally:
        STAGES.pop(pid, None)


async def run_project(pid: str):
    activity.clear(pid)
    activity.start(pid)
    if db.get_project(pid)["request"].get("template_id"):
        try:
            await make_episode(pid)
        except Exception as e:
            _fail(pid, e, status="ready" if db.get_project(pid).get("video_path") else "failed")
        finally:
            STAGES.pop(pid, None)
        return
    db.update_project(pid, status="designing" if db.get_project(pid)["request"].get("engine") == "motion" else "scripting",
                      progress=1)
    try:
        await prepare_request(pid)
    finally:
        STAGES.pop(pid, None)
    p = db.get_project(pid)
    req = p["request"]
    if req.get("engine") == "motion":
        try:
            await _motion_version(pid, "First cut")
        except Exception as e:
            _fail(pid, e, status="ready" if db.get_project(pid).get("video_path") else "failed")
            return
        if req.get("make_template"):
            await _save_as_template(pid)
        return
    try:
        if not p.get("timeline"):
            db.update_project(pid, status="scripting", progress=5)
            activity.add(pid, "Claude is writing the script")
            brand = brands.get(req.get("brand_id"))
            meta = await claude.write_script(
                topic=req["topic"], language=req.get("language", "English"),
                duration=int(req.get("duration", 45)), style=req.get("style", ""),
                notes="\n\n".join(filter(None, [
                    req.get("notes", ""), playbooks.script_notes(req.get("playbook_id")),
                    references.script_notes(req.get("reference_id"), float(req.get("duration", 45)), req.get("voice") or ""),
                    f'Open the voice-over with exactly this hook (first scene): "{req["hook"]}"' if req.get("hook") else "",
                    "No voice-over: viewers read each scene's text as on-screen captions, so write short, punchy "
                    "lines (at most 10 words each)." if req.get("voice") == tts.NO_VOICE else ""])),
                brand_context=brands.prompt_context(brand),
                source=source_material(req), project_id=pid, model=req.get("model"), effort=req.get("effort"),
                episode=bool(req.get("series")),
            )
            tl = render.new_timeline(meta, req, brand)
            mood = str(meta.get("music") or "") or tl.get("music_mood") or req.get("style", "")
            m = None
            if not tl["music"] and audio.composes("", brand):
                activity.add(pid, "Claude is composing the music")
                try:
                    m = await compose.for_quick({**meta, "music": mood}, req, pid)
                except Exception as e:
                    activity.add(pid, f"Couldn't compose the music ({str(e)[:120]}); using the library", "warn")
                m = {"file": m["file"]} if m else None
            if not tl["music"] and (m or (m := await audio.pick_auto("", brand, pid, mood, float(req.get("duration", 45))))) \
                    and m.get("file"):  # a new track for this video: the timeline names it, so edits keep it
                tl["music"] = m["file"]
                if (c := audio.credit(m["file"])):
                    meta["description"] = f"{meta.get('description', '')}\n\n{c}".strip()
                activity.add(pid, f"Music: {next((x['name'] for x in audio.music_list() if x['file'] == m['file']), '')}"
                             " — added to the library", "done")
            db.update_project(pid, script=meta, timeline=tl)
            if req.get("series") and tl.get("music") and tl["music"] != "none":
                remember_series_music(p, tl["music"])
            activity.add(pid, f"Script ready: “{meta['title']}” — {len(meta['scenes'])} scenes", "say")
        await _render_version(pid, "First cut")
        p = db.get_project(pid)
        if (marks := chapter_marks(p.get("timeline") or {})) and "0:00 " not in (p["script"].get("description") or ""):
            db.update_project(pid, script={**p["script"], "description": f"{p['script'].get('description', '')}\n\n{marks}".strip()})
    except Exception as e:
        _fail(pid, e)


def source_material(req: dict) -> str:
    return context.prompt_block(
        [m["id"] for m in req.get("context") or []],
        "Source material attached by the user (base the video on it and keep its facts accurate)",
    )


# Running jobs per video, so a delete can stop them.
_jobs: dict[str, set] = {}


def spawn(pid: str, coro):
    task = asyncio.get_running_loop().create_task(coro)
    _jobs.setdefault(pid, set()).add(task)
    task.add_done_callback(lambda t: _jobs.get(pid, set()).discard(t))
    return task


async def cancel(pid: str):
    """Stop everything running for this video (Claude agent, renders)."""
    tasks = list(_jobs.pop(pid, set()))
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.wait(tasks, timeout=15)
    STAGES.pop(pid, None)


def start(pid: str):
    spawn(pid, run_project(pid))


# ---------- editing ----------

def apply_edit(tl: dict, meta: dict, edit: dict) -> tuple[dict, dict]:
    brand = brands.get(tl.get("brand_id"))
    old = {s["id"]: s for s in tl["scenes"]}
    scenes = []
    for e in edit.get("scenes") or []:
        prev = old.get(e.get("id") or "")
        text = (e.get("text") or (prev or {}).get("text") or "").strip()
        if not text:
            continue
        search = e.get("search") or (prev or {}).get("search", "")
        keep_clip = prev and not e.get("new_footage") and search == prev["search"]
        brand_clip = brands.clip_for_scene(brand, e.get("asset"))
        scenes.append({
            "id": prev["id"] if prev else f"s{uuid.uuid4().hex[:6]}",
            "text": text, "search": search,
            "clip": brand_clip or (prev.get("clip") if keep_clip else None),
            "clip_start": prev.get("clip_start", 0) if keep_clip and not brand_clip else 0,
        })
    if scenes:
        tl["scenes"] = scenes
    if isinstance(edit.get("captions"), dict):
        tl["captions"] = {**tl["captions"], **edit["captions"]}
    if edit.get("voice_rate"):
        tl["voice_rate"] = max(0.5, min(2.0, float(edit["voice_rate"])))
    if "motion" in edit:
        tl["motion"] = bool(edit["motion"])
    meta = dict(meta)
    if edit.get("title"):
        meta["title"] = edit["title"]
    meta["script"] = " ".join(s["text"] for s in tl["scenes"])
    return tl, meta


async def ai_edit(pid: str, instruction: str, source: str = "prompt", model: str | None = None,
                  effort: str | None = None):
    p = db.get_project(pid)
    activity.start(pid)
    if is_motion(p):
        try:
            extra = _extra(p)
            extra["history"].append({"at": time.time(), "source": source, "instruction": instruction[:2000],
                                     "summary": instruction.splitlines()[0][:160] if source == "prompt" else "Applied review comments"})
            db.update_project(pid, extra=extra, error=None)
            await _motion_version(pid, extra["history"][-1]["summary"], instruction, model, effort)
        except Exception as e:
            _fail(pid, e, status="ready" if p.get("video_path") else "failed")
        return
    try:
        db.update_project(pid, status="editing", progress=0, error=None)
        edit = await claude.edit_timeline(
            p["timeline"], p["script"], p["request"].get("language", "English"), instruction,
            brand_context=brands.prompt_context(brands.get(p["timeline"].get("brand_id"))),
            source=source_material(p["request"]), project_id=pid,
            model=model or p["request"].get("model"), effort=effort or p["request"].get("effort"),
        )
        tl, meta = apply_edit(p["timeline"], p["script"], edit)
        extra = _extra(p)
        summary = edit.get("summary") or instruction[:120]
        extra["history"].append({"at": time.time(), "source": source, "instruction": instruction[:2000],
                                 "summary": summary})
        db.update_project(pid, timeline=tl, script=meta, extra=extra)
        await _render_version(pid, summary)
    except Exception as e:
        _fail(pid, e, status="ready" if p.get("video_path") else "failed")


async def manual_edit(pid: str, timeline: dict, title: str | None = None):
    """Timeline edited by hand in the UI (scene text, clip swap, captions...)."""
    p = db.get_project(pid)
    activity.start(pid)
    old = {s["id"]: s for s in p["timeline"]["scenes"]}
    for s in timeline["scenes"]:
        s.setdefault("id", f"s{uuid.uuid4().hex[:6]}")
        if (s.get("clip") or {}).get("brand_clip"):  # picked from the brand library in the UI
            s["clip"] = brands.clip_for_scene(brands.get(s["clip"].get("brand_id")), s["clip"]["brand_clip"])
        prev = old.get(s["id"])
        if prev and s.get("search") != prev.get("search") and s.get("clip") == prev.get("clip"):
            s["clip"] = None  # new search phrase → fetch new footage
    meta = dict(p["script"])
    if title:
        meta["title"] = title
    meta["script"] = " ".join(s["text"] for s in timeline["scenes"])
    extra = _extra(p)
    extra["history"].append({"at": time.time(), "source": "manual", "summary": "Manual edit"})
    db.update_project(pid, timeline=timeline, script=meta, extra=extra)
    try:
        await _render_version(pid, "Manual edit")
    except Exception as e:
        _fail(pid, e, status="ready")


# ---------- templates: new episodes of a Claude Motion format (templates.py) ----------

async def _save_as_template(pid: str):
    """"Save it as a template when it's ready": the first version becomes a template (and its project's series
    template when the project has none)."""
    from . import templates
    p = db.get_project(pid)
    ref = references.get(p["request"].get("reference_id")) if p["request"].get("reference_id") else None
    try:
        t = templates.start(p, (ref or {}).get("name") or "")
        activity.add(pid, f"Saved as the template “{t['name']}”; Claude is reading its scenes", "done")
        if p.get("workspace_id") and (ws := db.get_workspace(p["workspace_id"])) and not ws["data"].get("template_id"):
            db.save_workspace(ws["id"], ws["name"], {**ws["data"], "template_id": t["id"]}, ws["created_at"])
        await templates.analyze(t["id"])
    except Exception as e:
        log.warning("saving %s as a template failed", pid, exc_info=True)
        activity.add(pid, f"Couldn't save it as a template: {e}", "warn")
        if "t" in locals() and (cur := templates.get(t["id"])):
            cur.update(status="failed", error=f"{e.__class__.__name__}: {e}"[:500])
            templates._save(cur)


_episode_writers = asyncio.Semaphore(2)  # Claude writes two episodes at a time; renders take turns (_motion_lock)


async def make_episode(pid: str):
    from . import sheets, templates
    p = db.get_project(pid)
    req = p["request"]
    db.update_project(pid, status="queued", progress=1)
    STAGES[pid] = "Preparing the template"
    t = await templates.wait_ready(req["template_id"])
    brand = brands.get(req.get("brand_id"))
    report = _reporter(pid)
    row = req.get("row")  # a row of the template's sheet of episodes (sheets.py): its texts, images and narrations
    if row and not sheets.needs_claude(t, row):
        data = templates.from_row(t, row)
        activity.add(pid, f"Episode of “{t['name']}” from row {req.get('sheet_row', 0) + 1} of the sheet — "
                          "every text and narration is in it, so no Claude call")
    else:
        async with _episode_writers:
            db.update_project(pid, status="scripting", progress=5)
            STAGES[pid] = "Writing the episode"
            activity.add(pid, f"Claude is writing this episode of “{t['name']}”")
            ws = db.get_workspace(p["workspace_id"]) if p.get("workspace_id") else None
            data = await templates.write_episode(t, req["topic"], pid, (ws or {}).get("data", {}).get("notes", "") if ws else "",
                                                 given=row)
    if row:
        data = {**data, "media": row.get("media") or {}, "subject": row.get("subject") or {}}
    title = str(data.get("title") or req["topic"])[:100]
    script = {**(p.get("script") or {}), "title": title,
              "script": " ".join(str(s.get("narration") or "") for s in data.get("scenes", []) if isinstance(s, dict))}
    db.update_project(pid, script=script)
    activity.add(pid, f"Episode written: “{title}”", "say")
    out = VIDEOS_DIR / f"{pid}_v{(p.get('version') or 0) + 1}.mp4"
    instruction = templates.redraw_instruction(t, data) if req.get("template_mode") == "redraw" else None
    model = effort = None
    db.update_project(pid, status="queued", progress=20)
    STAGES[pid] = "Waiting for the videos before it"  # renders take turns
    async with _motion_lock:
        db.update_project(pid, status="rendering", progress=22)
        root = await templates.build(t, pid, data, req, brand, report, render.project_dir(pid) / "sheet")
        if instruction:
            db.update_project(pid, status="designing")
            activity.add(pid, "Claude is redrawing the scenes that belong to this topic")
            model, effort = usage.choose("motion", req.get("model"), req.get("effort"))
            tl = await motion.edit(pid, req, instruction, out, report, model, effort)
        else:
            tl = await motion.render_edits(pid, req, out, report, low=60)
        report(96, "Checking the video")
        try:
            found = templates.check_issues(t, await motion.check(root), data, root)
        except Exception:
            log.warning("episode check failed for %s", pid, exc_info=True)
            found = None
    tl["format"] = req.get("format", "shorts")
    tl["brand_id"] = req.get("brand_id")
    await render.thumbnail(out)
    extra = _extra(db.get_project(pid))
    extra["template"] = {"id": t["id"], "name": t["name"]}
    extra["quality"] = {"issues": found, "at": time.time(), "version": (p.get("version") or 0) + 1}
    db.update_project(pid, extra=extra)
    _save_version(pid, out, tl, f"From the template “{t['name']}”", model, effort)
    if found:
        activity.add(pid, f"The quality check found {len(found)} thing(s) to look at in the Design tab", "warn")
    activity.add(pid, "Episode ready", "done")


# ---------- design: direct edits to a Claude Motion video, rendered without Claude ----------

async def render_design(pid: str):
    p = db.get_project(pid)
    out = VIDEOS_DIR / f"{pid}_v{(p.get('version') or 0) + 1}.mp4"
    activity.start(pid)
    activity.add(pid, "Rendering your design changes — no Claude run")
    db.update_project(pid, status="rendering", progress=2)
    try:
        async with _motion_lock:
            tl = await motion.render_edits(pid, p["request"], out, _reporter(pid))
    finally:
        STAGES.pop(pid, None)
    design.keep(motion.project_root(pid))
    tl["format"] = p["request"].get("format", "shorts")
    tl["brand_id"] = p["request"].get("brand_id")
    await render.thumbnail(out)
    _save_version(pid, out, tl, "Design edits")
    activity.add(pid, "Version ready", "done")


# ---------- timeline editor: CapCut-style edits on top of a version ----------

def edit_base(p: dict) -> dict | None:
    """The version the editor works on: the one the saved edit started from, else the latest non-edited version."""
    vs = _extra(p)["versions"]
    saved = _extra(p).get("edit") or {}
    if saved.get("base") and (VIDEOS_DIR / saved["base"]["file"]).exists():
        return saved["base"]
    for v in reversed(vs):
        if own(v) and (VIDEOS_DIR / v["file"]).exists():
            return {"version": v["version"], "file": v["file"]}
    return None


async def export_edit(pid: str):
    p = db.get_project(pid)
    saved = _extra(p).get("edit") or {}
    base = edit_base(p)
    if not base or not saved.get("clips"):
        raise ValueError("Nothing to export")
    out = VIDEOS_DIR / f"{pid}_v{(p.get('version') or 0) + 1}.mp4"
    brand = brands.get((p.get("timeline") or {}).get("brand_id"))
    font = brands.asset_path(brand["id"], brand["font"]["file"]) if brand and brand.get("font") else None
    activity.start(pid)
    activity.add(pid, f"Exporting the edit of version {base['version']}")
    db.update_project(pid, status="rendering", progress=10)
    async with _render_lock:
        await editor.export(VIDEOS_DIR / base["file"], saved, out, render.project_dir(pid) / "edit",
                            family=brand["font"]["family"] if font and font.exists() else None,
                            font=font if font and font.exists() else None)
    await render.thumbnail(out)
    return _save_version(pid, out, p["timeline"], f"Edited (from v{base['version']})", edited=True)


def layers_base(p: dict) -> dict | None:
    """The version layers are made from: the latest one made by Claude or the Design tab (not an Edit-tab export),
    since the project's sources describe that one."""
    for v in reversed(_extra(p)["versions"]):
        if own(v) and (VIDEOS_DIR / v["file"]).exists():
            return {"version": v["version"], "file": v["file"]}
    return None


async def export_layers(pid: str, fmt: str | None = None, lang: str | None = None):
    """The latest (non-edited) version as separate layers for other editors → extra["layers"]; with `fmt`, its copy
    in that format (with `lang`, its dub in that language) → that version's "layers"."""
    from . import layers
    p = db.get_project(pid)
    variant = _variant(p, fmt) if fmt else _dub(p, lang) if lang else None
    base = variant or layers_base(p)
    if not base:
        raise ValueError("Render the video first")
    activity.start(pid)
    activity.add(pid, f"Exporting the layers of version {base['version']}" + (f" · {variant_label(variant)}" if variant else ""))
    db.update_project(pid, status="rendering", progress=2)
    report = _reporter(pid)
    try:
        async with (_motion_lock if is_motion(p) else _render_lock):
            if variant:
                root = (formats_root(pid, fmt) if fmt else dubs_root(pid, lang)) if is_motion(p) else None
                out = await layers.export({**p, "timeline": variant.get("timeline") or p["timeline"]}, base, report,
                                          root=root, suffix=f"_{fmt or lang}")
            else:
                out = await layers.export(p, base, report)
    finally:
        STAGES.pop(pid, None)
    extra = _extra(db.get_project(pid))
    info = {"version": base["version"], "file": out.name, "size": out.stat().st_size, "at": time.time()}
    if variant:
        for v in extra["versions"]:
            if v["file"] == variant["file"]:
                v["layers"] = info
    else:
        extra["layers"] = info
    db.update_project(pid, extra=extra, status="ready", progress=100, error=None)
    activity.add(pid, "Layers ready", "done")


# ---------- other formats: the same video at 9:16, 16:9 or 1:1, each a version of the project (formats.py) ----------

# What a running formats job is making, for the UI's steps: {pid: {"formats": [...], "at": index}}.
FORMAT_JOBS: dict[str, dict] = {}


def formats_root(pid: str, fmt: str) -> Path:
    """The Claude Motion project copied and laid out for another format."""
    return render.project_dir(pid) / "formats" / fmt


def _variant(p: dict, fmt: str) -> dict | None:
    """The project's newest copy in `fmt`."""
    return next((v for v in reversed(_extra(p)["versions"]) if v.get("of") and v.get("format") == fmt
                 and (VIDEOS_DIR / v["file"]).exists()), None)


def main_format(p: dict) -> str:
    return formats.normalize((p.get("timeline") or {}).get("format") or p["request"].get("format"))


def formats_plan(p: dict) -> dict:
    """What making the other formats would do, before anything runs: per format, which Claude Motion scenes read
    well fitted and which would need a small Claude call to be laid out again."""
    base = layers_base(p)
    motion_root = motion.project_root(p["id"]) if is_motion(p) else None
    out = []
    for fmt in formats.others(main_format(p)):
        item = {"format": fmt, "label": formats.LABELS[fmt], "scenes": len((p.get("timeline") or {}).get("scenes") or []),
                "relayout": [], "version": None}
        if motion_root and (motion_root / "index.html").exists():
            scenes = formats.plan(motion_root, fmt)
            item["scenes"] = len(scenes)
            item["relayout"] = [{"n": s["n"], "reasons": s["reasons"]} for s in scenes if s["reasons"]]
        if (v := _variant(p, fmt)):
            item["version"] = {"version": v["version"], "file": v["file"], "current": bool(base and v["of"] == base["version"])}
        out.append(item)
    return {"engine": "motion" if is_motion(p) else "classic", "format": main_format(p),
            "base": base and base["version"], "formats": out}


async def make_formats(pid: str, fmts: list[str], relayout: bool = False):
    """Make the video in other formats, one after the other; each becomes a version "v<N> · <format>" of the latest
    version made from the project's sources. A format that fails is reported and the others go on."""
    p = db.get_project(pid)
    base = layers_base(p)
    if not base:
        raise ValueError("Render the video first")
    fmts = [f for f in formats.ORDER if f in fmts and f != main_format(p)]
    activity.start(pid)
    FORMAT_JOBS[pid] = {"formats": fmts, "at": 0}
    db.update_project(pid, status="rendering", progress=1, error=None)
    failed, baseline = [], None
    try:
        for i, fmt in enumerate(fmts):
            FORMAT_JOBS[pid]["at"] = i

            def report(value: int, label: str, i=i):
                STAGES[pid] = label
                db.update_project(pid, progress=max(1, int((i + value / 100) / len(fmts) * 100)))

            activity.add(pid, f"Making the {formats.LABELS[fmt]} version of version {base['version']}")
            try:
                if is_motion(p) and baseline is None:
                    report(2, "Checking the original layout")
                    async with _motion_lock:
                        baseline = await _check_keys(pid)
                await (_motion_format if is_motion(p) else _quick_format)(pid, fmt, base, relayout, baseline, report)
                activity.add(pid, f"The {formats.LABELS[fmt]} version is ready", "done")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.exception("format %s of %s failed", fmt, pid)
                failed.append(f"{formats.LABELS[fmt]}: {e.__class__.__name__}: {e}"[:300])
                activity.add(pid, f"Couldn't make the {formats.LABELS[fmt]} version: {str(e)[:200]}", "warn")
    finally:
        FORMAT_JOBS.pop(pid, None)
        STAGES.pop(pid, None)
        db.update_project(pid, status="ready", progress=100,
                          error=("Some formats couldn't be made — " + " · ".join(failed))[:1000] if failed else None)


async def _check_keys(pid: str) -> set[str]:
    """The quality-check findings the original already has, so a format only reports what its layout brought in."""
    copy = render.project_dir(pid) / "formats" / "_baseline"
    try:
        design.baseline_copy(motion.project_root(pid), copy)
        return {i["key"] for i in design.issues(await motion.check(copy))}
    except Exception:
        log.warning("baseline check for formats failed", exc_info=True)
        return set()
    finally:
        shutil.rmtree(copy, ignore_errors=True)


async def _motion_format(pid: str, fmt: str, base: dict, relayout: bool, baseline: set[str], report):
    p = db.get_project(pid)
    req = {**p["request"], "format": fmt}
    root = formats_root(pid, fmt)
    out = VIDEOS_DIR / f"{pid}_v{base['version']}_{fmt}.mp4"
    async with _motion_lock:
        done = await formats.make_motion(pid, motion.project_root(pid), root, fmt, relayout, baseline, report)
        await motion.render_edits(pid, req, out, lambda v, label: report(45 + v * 55 // 100, label), low=0, root=root)
    await render.thumbnail(out)
    shutil.rmtree(root / "renders", ignore_errors=True)  # the version keeps the video; the project stays for layers
    _save_variant(pid, out, base, fmt, {k: done[k] for k in ("relaid", "unreadable", "calls", "issues")})


async def _quick_format(pid: str, fmt: str, base: dict, relayout: bool, baseline, report):
    p = db.get_project(pid)
    out = VIDEOS_DIR / f"{pid}_v{base['version']}_{fmt}.mp4"
    async with _render_lock:
        tl = await formats.quick_timeline(pid, p["timeline"], fmt, report)
        report(30, "Rendering")
        tl = await render.render_timeline(pid, tl, out, lambda f: report(30 + int(f * 70), "Rendering"))
    await render.thumbnail(out)
    _save_variant(pid, out, base, fmt, {"timeline": tl})


def _save_variant(pid: str, out: Path, base: dict, fmt: str, info: dict):
    """The format's video as a version of the project, next to `base` ("v<N> · 16:9"); an earlier copy of the same
    version in that format is replaced. The project's own version, timeline and video stay as they are."""
    _save_derived(pid, out, base, {"format": fmt}, f"{formats.LABELS[fmt]} version of v{base['version']}", info)


def _save_derived(pid: str, out: Path, base: dict, key: dict, note: str, info: dict):
    """A video made from `base` (another format, a dub) as a version next to it, told apart by `key`; an earlier one
    with the same key is replaced."""
    p = db.get_project(pid)
    extra = _extra(p)
    old = [v for v in extra["versions"] if v.get("of") == base["version"] and all(v.get(k) == x for k, x in key.items())]
    for v in old:  # same file name: its strip, covers and layers belong to the old render
        for f in [f"{Path(v['file']).stem}_strip.jpg", *(c["file"] for c in (v.get("covers") or {}).get("items") or []),
                  (v.get("layers") or {}).get("file")]:
            if f:
                (VIDEOS_DIR / f).unlink(missing_ok=True)
    extra["versions"] = [v for v in extra["versions"] if v not in old] + [
        {"version": base["version"], "file": out.name, **key, "of": base["version"], "note": note, "at": time.time(),
         **info}]
    db.update_project(pid, extra=extra)


def variant_label(v: dict) -> str:
    """"16:9" for a copy in another format, "EN" for a dub."""
    return v["dub"].upper() if v.get("dub") else formats.LABELS.get(v.get("format"), "")


# ---------- dubs: the same video in another language, each a version of the project (dub.py) ----------

# What a running dub is making, for the UI's steps: {pid: {"language": name, "at": step}}.
DUB_JOBS: dict[str, dict] = {}


def dubs_root(pid: str, lang: str) -> Path:
    """The Claude Motion project copied and dubbed into a language (its code: "en")."""
    return render.project_dir(pid) / "dubs" / lang


def _translation_file(pid: str, lang: str) -> Path:
    return render.project_dir(pid) / "dubs" / f"{lang}.translation.json"


def _kept_translation(pid: str, lang: str, key: dict) -> tuple[dict, list[str]] | None:
    """The translation of a dub that failed after it (the voice, the render), when the same texts are dubbed again:
    trying again doesn't pay for the same Claude call twice."""
    try:
        kept = json.loads(_translation_file(pid, lang).read_text())
    except (OSError, ValueError):
        return None
    if kept.get("key") != key:
        return None
    result = {sid: {"narration": r["narration"], "texts": {int(i): t for i, t in r["texts"].items()}}
              for sid, r in kept["result"].items()}
    return result, kept.get("missed") or []


def _keep_translation(pid: str, lang: str, key: dict, result: dict, missed: list[str]):
    path = _translation_file(pid, lang)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": key, "result": result, "missed": missed}, ensure_ascii=False))


def _dub(p: dict, lang: str | None) -> dict | None:
    """The project's newest dub in a language (its code)."""
    return next((v for v in reversed(_extra(p)["versions"]) if v.get("of") and v.get("dub") == lang
                 and (VIDEOS_DIR / v["file"]).exists()), None)


def dubs_plan(p: dict) -> dict:
    """What the Dub card offers: the languages (with the font a dub would switch to) and the dubs already made."""
    from . import dub
    base = layers_base(p)
    source = p["request"].get("language") or "English"
    out = []
    for name in dub.LANGUAGES:
        if name == source:
            continue
        code = dub.code(name)
        item = {"language": name, "code": code, "font": dub.SCRIPT_FONTS.get(dub.script(name), (None,))[0],
                "spaced": dub.spaced(name), "version": None}
        if (v := _dub(p, code)):
            item["version"] = {"version": v["version"], "file": v["file"], "current": bool(base and v["of"] == base["version"])}
        out.append(item)
    return {"engine": "motion" if is_motion(p) else "classic", "language": source, "base": base and base["version"],
            "silent": (p.get("timeline") or {}).get("voice") == tts.NO_VOICE or p["request"].get("voice") == tts.NO_VOICE,
            "calls": dub.CALLS, "model": dub.MODEL, "languages": out}


async def make_dub(pid: str, language: str, voice: str = "", model: str | None = None):
    """Dub the latest version made from the project's sources into `language` → a version "v<N> · EN" next to it.
    Two small Claude calls: the translation, then the post copy."""
    from . import dub
    p = db.get_project(pid)
    base = layers_base(p)
    lang = dub.code(language)
    DUB_JOBS[pid] = {"language": language, "at": 0}
    activity.start(pid)
    db.update_project(pid, status="rendering", progress=1, error=None)

    def step(at: int, value: int, label: str):
        DUB_JOBS[pid]["at"] = at
        STAGES[pid] = label
        db.update_project(pid, progress=max(1, int(value)))

    try:
        if not base:
            raise ValueError("Render the video first")
        source = p["request"].get("language") or "English"
        motion_dub = is_motion(p)
        lines = dub.motion_lines(motion.project_root(pid)) if motion_dub else dub.quick_lines(p["timeline"])
        step(0, 3, "Claude is translating")
        key = json.loads(json.dumps({"lines": lines, "from": source, "to": language, "model": model or dub.MODEL}))
        if (kept := _kept_translation(pid, lang, key)):
            result, missed = kept
            activity.add(pid, f"Using the {language} translation from the last try (no new Claude call)")
        else:
            activity.add(pid, f"Claude is translating the narration and on-screen texts into {language}")
            result, missed = await dub.translate(lines, source, language, pid, model)
            _keep_translation(pid, lang, key, result, missed)  # until the dub is made
        if missed:
            activity.add(pid, f"Kept {len(missed)} text(s) as they were: Claude left them out", "warn")
        info = {"language": language, "voice": voice, "calls": dub.CALLS}
        out = VIDEOS_DIR / f"{pid}_v{base['version']}_{lang}.mp4"
        brand = brands.get((p.get("timeline") or {}).get("brand_id") or p["request"].get("brand_id"))
        if motion_dub:
            info.update(await _motion_dub(pid, p, base, result, language, voice, brand, out, step))
        else:
            info.update(await _quick_dub(pid, p, result, language, voice, brand, out, step))
        out.with_suffix(".jpg").unlink(missing_ok=True)  # a dub made again: its thumbnail is of the new render
        await render.thumbnail(out)
        step(4, 96, "Claude is writing the caption")
        narration = " ".join(r["narration"] for r in result.values() if r["narration"])
        extra = brands.prompt_context(brand)[:1500] if brand else ""
        try:
            info["post"] = await dub.post_copy(pid, (p.get("script") or {}).get("title") or p["request"]["topic"][:90],
                                               narration, language, extra, model)
            if (c := audio.credit(_music_name(p))) and c not in info["post"].get("description", ""):
                info["post"]["description"] = f"{info['post'].get('description', '')}\n\n{c}".strip()
        except Exception as e:  # the dub is made; the caption can be written again from the Export tab
            log.warning("dub post copy failed for %s", pid, exc_info=True)
            activity.add(pid, f"Couldn't write the caption in {language}: {str(e)[:160]}", "warn")
        _save_derived(pid, out, base, {"dub": lang}, f"Dub of v{base['version']}", info)
        _translation_file(pid, lang).unlink(missing_ok=True)  # made: dubbing it again asks Claude for a new one
        activity.add(pid, f"The {language} dub is ready", "done")
        db.update_project(pid, status="ready", progress=100, error=None)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.exception("dub %s of %s failed", language, pid)
        activity.add(pid, f"Couldn't dub it into {language}: {str(e)[:200]}", "warn")
        db.update_project(pid, status="ready", progress=100, error=f"Dub ({language}): {e.__class__.__name__}: {e}"[:1000])
    finally:
        DUB_JOBS.pop(pid, None)
        STAGES.pop(pid, None)


def _music_name(p: dict) -> str | None:
    if (p.get("timeline") or {}).get("engine") == "classic":
        return (p.get("timeline") or {}).get("music") or None
    try:
        meta = json.loads((motion.project_root(p["id"]) / "audio_meta.json").read_text())
        return Path((meta.get("bgm") or {}).get("path") or "").name or None
    except (OSError, ValueError):
        return None


async def _quick_dub(pid: str, p: dict, result: dict, language: str, voice: str, brand: dict | None, out: Path,
                     step) -> dict:
    from . import dub
    tl = dub.quick_timeline(p["timeline"], result, language, voice)
    text = " ".join(f"{s['text']} {s.get('chapter', '')}" for s in tl["scenes"])
    info = {}
    if (font := await dub.caption_font(tl, brand, language, text)):
        tl["caption_font"] = font
        info["fonts"] = [{"new": font["family"]}]
        activity.add(pid, f"Captions in {font['family']}: the video's font has no {language} letters")
    step(1, 8, "Recording the voice-over")
    async with _render_lock:
        db.update_project(pid, status="rendering")
        tl = await render.render_timeline(pid, tl, out, lambda f: step(1 if f < 0.15 else 3, 8 + f * 86, "Rendering"))
    return {**info, "timeline": tl}


async def _motion_dub(pid: str, p: dict, base: dict, result: dict, language: str, voice: str, brand: dict | None,
                      out: Path, step) -> dict:
    from . import dub
    root = dubs_root(pid, dub.code(language))
    req = {**p["request"], "language": language, "voice": voice}
    async with _motion_lock:
        step(1, 8, "Recording the voice-over")
        done = await dub.make_motion(pid, motion.project_root(pid), root, result, req, brand)
        for f in done["fonts"]:
            activity.add(pid, f"{f['new']} instead of {f['old']}: it has no {language} letters")
        if done["longer"]:
            activity.add(pid, "Held longer so every word is said: " + ", ".join(
                f"scene {x['n']} +{x['s']:.1f}s" for x in done["longer"]))
        step(2, 30, "Checking the texts")
        issues, fitted = [], []
        try:
            baseline = dub.translated_keys(await _check_keys(pid), done["changed"])
            found = design.diff_issues(design.issues(await motion.check(root)), baseline)
            if (fitted := dub.fit_texts(root, dub.flagged(done["changed"], found))):  # Fit them, and look again
                design.keep(root)
                found = design.diff_issues(design.issues(await motion.check(root)), baseline)
            issues = found
        except Exception:
            log.warning("dub check failed for %s", pid, exc_info=True)
        step(3, 45, "Rendering with HyperFrames")
        await motion.render_edits(pid, req, out, lambda v, label: step(3, 45 + v * 50 // 100, label), low=0, root=root)
    shutil.rmtree(root / "renders", ignore_errors=True)  # the version keeps the video; the project stays for layers
    if issues:
        activity.add(pid, f"The check found {len(issues)} thing(s) to look at in the {language} dub", "warn")
    return {"fonts": done["fonts"], "faster": done["faster"], "longer": done["longer"],
            "fitted": len(fitted), "issues": issues}


# ---------- review: comments on the render, applied by Claude ----------

def review_comments(p: dict, version: int | None = None) -> list[dict]:
    """Comments on one version (default: the current one). Each version keeps its own round of comments."""
    return _extra(p)["reviews"].get(str(version or p.get("version") or 0), [])


def _scene_at(scenes: list[dict], t: float) -> int | None:
    for i, s in enumerate(scenes, 1):
        if s.get("start") is not None and s["start"] <= t < (s.get("end") or 0) + 0.01:
            return i
    return len(scenes) if scenes and t >= (scenes[-1].get("end") or 0) else None


def _where(c: dict, scenes: list[dict]) -> str:
    if c.get("t") is None:
        return "Whole video"
    a = _scene_at(scenes, c["t"])
    if c.get("t2") is not None:
        b = _scene_at(scenes, c["t2"])
        sc = (f"Scene {a}" if a == b else f"Scenes {a}–{b}") if a else "Time"
        return f"{sc} · {c['t']:.1f}s–{c['t2']:.1f}s"
    return f"{'Scene ' + str(a) if a else 'Time'} · {c['t']:.1f}s"


async def apply_review(pid: str, model: str | None = None, effort: str | None = None) -> int:
    """Hand the current round's comments to Claude as one edit. Returns how many were sent."""
    p = db.get_project(pid)
    extra = _extra(p)
    round_ = extra["reviews"].get(str(p.get("version") or 0), [])
    todo = [c for c in round_ if not c.get("sent")]
    if not todo:
        raise ValueError("Add a comment first")
    scenes = (p.get("timeline") or {}).get("scenes") or []
    root = motion.project_root(pid) if is_motion(p) else None
    lines = []
    for i, c in enumerate(todo, 1):
        where = _where(c, scenes)
        if c.get("x") is not None:
            spot = f"pinned at {c['x'] * 100:.0f}% across, {c['y'] * 100:.0f}% down"
            if root and c.get("t") is not None:
                # Claude Motion's agent can look at the frame: draw the pin on it.
                img = root / "review" / f"{c['id']}.jpg"
                img.parent.mkdir(exist_ok=True)
                try:
                    await render._ffmpeg("-ss", f"{c['t']:.3f}", "-i", p["video_path"], "-frames:v", "1", "-vf",
                                         f"drawbox=x=iw*{c['x']:.4f}-28:y=ih*{c['y']:.4f}-28:w=56:h=56:color=red@0.95:t=6",
                                         img)
                    spot += f" — open review/{img.name} to see the spot (red square)"
                except Exception:
                    log.warning("could not extract review frame", exc_info=True)
            where += f", {spot}"
        lines.append(f"{i}. [{where}] {c['text']}")
    instruction = (f"Apply these review comments on version {p.get('version')}. Each says where in the video it "
                   "applies (scene number, seconds from the start). Change only what they ask; keep everything else.\n"
                   + "\n".join(lines))
    for c in todo:
        c["sent"] = True
    db.update_project(pid, extra=extra)
    spawn(pid, ai_edit(pid, instruction, source="review", model=model, effort=effort))
    return len(todo)


# ---------- Autopilot: niche → ideas → videos on a schedule ----------

async def autopilot_loop():
    while True:
        try:
            cfg = db.get_setting("autopilot", {})
            if cfg.get("enabled") and cfg.get("niche"):
                interval = max(1, float(cfg.get("every_hours", 24))) * 3600
                last = float(db.get_setting("autopilot_last_run", 0))
                if time.time() - last >= interval:
                    db.set_setting("autopilot_last_run", time.time())
                    if not settings.get("claude")["source"]:
                        db.set_setting("autopilot_last_error", "Skipped: Claude is not connected")
                    else:
                        db.set_setting("autopilot_last_error", None)
                        await _autopilot_run(cfg)
        except Exception as e:
            log.exception("autopilot tick failed")
            db.set_setting("autopilot_last_error", f"{e.__class__.__name__}: {e}"[:500])
        await asyncio.sleep(60)


async def _autopilot_run(cfg: dict):
    count = int(cfg.get("videos_per_run", 1))
    ideas = await claude.suggest_ideas(cfg["niche"], cfg.get("language", "English"), count=count + 3)
    used = set(db.get_setting("autopilot_used_topics", []))
    fresh = [i for i in ideas if i.get("topic") and i["topic"] not in used] or ideas
    random.shuffle(fresh)
    for idea in fresh[:count]:
        used.add(idea["topic"])
        p = db.create_project({
            "topic": f'{idea["topic"]} — hook: {idea.get("hook", "")}',
            "language": cfg.get("language", "English"),
            "duration": cfg.get("duration", 45),
            "format": cfg.get("format", "shorts"),
            "style": cfg.get("style", ""),
            "voice": cfg.get("voice", ""),
            "brand_id": cfg.get("brand_id"),
            "engine": cfg.get("engine") or default_engine(),
            "source": "autopilot",
        })
        await asyncio.wait([spawn(p["id"], run_project(p["id"]))])  # a delete may cancel it
    db.set_setting("autopilot_used_topics", list(used)[-500:])
