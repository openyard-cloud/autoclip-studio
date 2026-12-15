"""Dubbing: a finished video in another language — its voice, captions and on-screen texts — without making the
picture again. Each dub is a version of the project ("v1 · EN") that downloads on its own, with its own cover,
caption, hashtags and layers.

Two small Claude calls per dub, on the lightest model at low effort: one translates the narration and every
on-screen text together (asked to keep the tone and about the same spoken length, so the timing holds), and one
writes the post copy (title, caption, hashtags) in the new language. Then, without Claude:

- the voice is recorded scene by scene with the chosen voice (ElevenLabs, edge-tts or a local voice);
- Quick: the timeline is rendered again with the new words — same clips, music and sound effects, each scene as long
  as its new line;
- Claude Motion: the picture stays. A scene whose new line runs past its end is first sped up a little (at most
  MAX_SPEED) and then held longer with the Design tab's pause mechanism (everything after it moves on) — words are
  never cut. Captions are re-timed from the new voice. On-screen texts are replaced the Design tab's way, then
  HyperFrames' check compares the dub with the original: a translated text it finds running off the video or out of
  its box is made smaller like the Fit button does and checked again; what remains is reported on the version;
- a font without the new language's letters (Thai, Japanese…) is swapped for a Google font that has them.

The helpers for languages, Claude's answer, timing, captions and glyph coverage are pure so the tests cover them
without Claude, a voice, HyperFrames or ffmpeg.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import shutil
import unicodedata
from pathlib import Path

import httpx
from PIL import ImageFont

from . import claude, design, formats, motion, render, templates, tts
from .config import DATA_DIR, FONT_PATH

log = logging.getLogger("dub")

MODEL = "haiku"  # both calls are small, structured tasks
CALLS = 2  # Claude calls per dub: the translation and the post copy
MAX_SPEED = 1.1  # a new line may be read at most 10% faster to fit its scene
TAIL = 0.2  # seconds kept after a line before the scene ends (less when the original had less)
MAX_TEXT = 500  # an on-screen text (the Design tab's limit)
FIT_FLOOR = 0.7  # Fit makes a text at most this much smaller
SHRINK = 0.85  # Fit for a text that runs over without having got much longer
FONTS_DIR = DATA_DIR / "fonts"

LANGUAGES = list(render.DEFAULT_VOICES)  # the languages a video can be dubbed into
_SCRIPTS = {"Thai": "thai", "Japanese": "japanese", "Korean": "korean", "Chinese": "chinese", "Hindi": "devanagari"}
# A Google font per script, for a dub whose fonts lack its letters (css2 family spec: every weight, they are variable).
SCRIPT_FONTS = {
    "thai": ("Noto Sans Thai", "Noto+Sans+Thai:wght@400;500;600;700;800;900"),
    "japanese": ("Noto Sans JP", "Noto+Sans+JP:wght@400;500;600;700;800;900"),
    "korean": ("Noto Sans KR", "Noto+Sans+KR:wght@400;500;600;700;800;900"),
    "chinese": ("Noto Sans SC", "Noto+Sans+SC:wght@400;500;600;700;800;900"),
    "devanagari": ("Noto Sans Devanagari", "Noto+Sans+Devanagari:wght@400;500;600;700;800;900"),
}
# Google fonts of the Design tab's list (design.FONTS: all Latin with Vietnamese) that also have another script.
_ALSO = {"thai": {"Mali", "Chakra Petch"}, "devanagari": {"Baloo 2"}}


def script(language: str) -> str:
    return _SCRIPTS.get(language, "latin")


def code(language: str) -> str:
    return render.LANGUAGE_LOCALES[language]


def language_of(lang_code: str) -> str | None:
    return next((n for n in LANGUAGES if render.LANGUAGE_LOCALES.get(n) == lang_code), None)


def spaced(language: str) -> bool:
    return language not in render.SPACELESS


# ------------------------------------------------------------------ fonts: do they have the new letters?

_MISSING = "\U0010FFFD"  # a private-use character no font draws: what the font shows for a letter it lacks


def _letters(text: str) -> set[str]:
    return {c for c in text if ord(c) > 127 and unicodedata.category(c)[0] in "LM"}


def _glyph(font: ImageFont.FreeTypeFont, c: str) -> tuple:
    m = font.getmask(c)
    return m.size, bytes(m)


def font_covers(path: Path, text: str) -> bool | None:
    """Whether a font file draws every letter of `text` (plain ASCII always counts as drawn). None when the file
    can't be read."""
    letters = _letters(text)
    if not letters:
        return True
    try:
        font = ImageFont.truetype(str(path), 48, layout_engine=ImageFont.Layout.BASIC)
        missing = _glyph(font, _MISSING)
        return all(_glyph(font, c) != missing for c in letters)
    except Exception:
        return None


def _face_file(root: Path, family: str) -> Path | None:
    """The local file of an @font-face for `family` in a Claude Motion project, if it has one."""
    name = re.escape(family)
    for f in design._files(root):
        src = f.read_text(encoding="utf-8")
        for face in design._FACE.findall(src):
            if re.search(rf"font-family\s*:\s*['\"]?{name}['\"]?\s*;", face):
                url = re.search(r"url\(\s*['\"]?([^'\")]+)", face)
                rel = design._root_path(url.group(1)) if url else None
                if rel and (root / rel).is_file():
                    return root / rel
    return None


def family_covers(root: Path | None, family: str, language: str, text: str) -> bool | None:
    """Whether a font has the letters `text` needs in `language`: its own file when the project has one, else what
    Google Fonts says about it. None when it's not known."""
    if root and (path := _face_file(root, family)):
        return font_covers(path, text)
    sc = script(language)
    if sc == "latin":
        return True if family in design.FONTS else None
    if family in _ALSO.get(sc, set()) or family == SCRIPT_FONTS[sc][0]:
        return True
    return False if family in design.FONTS or any(family == f for f, _ in SCRIPT_FONTS.values()) else None


def font_swaps(root: Path, language: str, text: str) -> list[dict]:
    """The fonts of a Claude Motion project that can't show `text` in `language`, each with the font to use instead.
    A font nobody knows about is kept for Latin letters (the browser draws a missing one in another font) and swapped
    for other scripts, where whole words would be missing."""
    sc = script(language)
    new, css = SCRIPT_FONTS.get(sc, (render.FONT_NAME, design.FONTS[render.FONT_NAME][1]))
    out = []
    for f in design.fonts(root):
        ok = family_covers(root, f["family"], language, text)
        if f["family"] != new and (ok is False or (ok is None and sc != "latin")):
            out.append({"old": f["family"], "new": new, "css": css})
    return out


async def fetch_font(family: str, weight: int = 700) -> Path:
    """A Google font as a TTF file (for Quick's captions), downloaded once into DATA_DIR/fonts."""
    dest = FONTS_DIR / f"{re.sub(r'[^A-Za-z0-9]', '', family)}-{weight}.ttf"
    if dest.exists():
        return dest
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
        # Without a browser's user agent, Google Fonts answers with one plain TrueType file.
        css = await c.get("https://fonts.googleapis.com/css2", params={"family": f"{family}:wght@{weight}"})
        css.raise_for_status()
        url = re.search(r"url\((https://[^)]+\.ttf)\)", css.text)
        if not url:
            raise RuntimeError(f"Google Fonts has no file for {family}")
        r = await c.get(url.group(1))
        r.raise_for_status()
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.rename(dest)
    return dest


async def caption_font(tl: dict, brand: dict | None, language: str, text: str) -> dict | None:
    """Quick: the caption font to use instead of the brand's (or the bundled one) when it lacks the new letters."""
    path = FONT_PATH
    if brand and brand.get("font"):
        from . import brands

        if (f := brands.asset_path(brand["id"], brand["font"]["file"])).exists():
            path = f
    if font_covers(path, text) is not False:
        return None
    sc = script(language)
    if sc == "latin":
        return {"family": render.FONT_NAME, "file": str(FONT_PATH)}
    family = SCRIPT_FONTS[sc][0]
    return {"family": family, "file": str(await fetch_font(family))}


# ------------------------------------------------------------------ Claude: the translation

SYSTEM = """You translate the narration and on-screen texts of a short video so it can be dubbed: a new voice reads
your narration over the same picture. Reply with JSON only."""

PROMPT = """Translate this video from {src} into {dst}.

- Write natural {dst} that people say, not word for word. Keep the tone, the meaning and the rhythm.
- The narration of each scene must take about as long to say as the original (its seconds are given), so the
  timing holds: about the same length, never much longer.
- On-screen texts (by index): translate each one, about as long as the original — it sits in the same box. Keep
  numbers, names, brands, symbols and emoji as they are; a text that is only a number, symbol or name stays the
  same. UPPERCASE stays UPPERCASE.

Scenes:
{scenes}

Reply with JSON: {{"scenes": [{{"id": "scene id", "narration": "in {dst}", "texts": {{"0": "in {dst}"}}}}]}}"""


def prompt(lines: list[dict], src: str, dst: str) -> str:
    scenes = [{"id": s["id"], **({"seconds": s["seconds"]} if s.get("seconds") else {}), "narration": s["narration"],
               **({"texts": {str(i): t for i, t in enumerate(s["texts"])}} if s["texts"] else {})} for s in lines]
    return PROMPT.format(src=src, dst=dst, scenes=json.dumps(scenes, ensure_ascii=False, indent=1))


def _clean(text, original: str) -> str:
    text = " ".join(str(text or "").split())[:MAX_TEXT].strip()
    quotes = "\"'“”‘’«»「」"
    if len(text) >= 2 and text[0] in quotes and text[-1] in quotes and original[:1] not in quotes:
        text = text[1:-1].strip()
    letters = [c for c in original if c.isalpha()]
    if letters and all(c.isupper() for c in letters) and len(letters) > 1:
        text = text.upper()
    return text


def parse(data: dict, lines: list[dict]) -> tuple[dict, list[str]]:
    """Claude's answer → {scene id: {"narration": str, "texts": {index: str}}} for every scene, and what it missed (a
    text it left out keeps the original). A scene with narration whose translation is missing is an error: the dub
    can't speak the original language."""
    got = {str(s.get("id")): s for s in (data.get("scenes") if isinstance(data, dict) else None) or []
           if isinstance(s, dict)}
    out, missed = {}, []
    for k, s in enumerate(lines, 1):
        e = got.get(str(s["id"])) or {}
        narration = _clean(e.get("narration"), s["narration"]) if s["narration"].strip() else ""
        if s["narration"].strip() and not narration:
            raise ValueError(f"Claude's translation has no narration for scene {k}")
        texts = e.get("texts") if isinstance(e.get("texts"), dict) else {}
        if isinstance(e.get("texts"), list):
            texts = dict(enumerate(e["texts"]))
        clean = {}
        for i, original in enumerate(s["texts"]):
            v = _clean(texts.get(str(i), texts.get(i)), original)
            if not v:
                missed.append(f"scene {k} text {i}")
                v = original
            clean[i] = v
        out[s["id"]] = {"narration": narration, "texts": clean}
    return out, missed


async def translate(lines: list[dict], src: str, dst: str, pid: str, model: str | None = None) -> tuple[dict, list[str]]:
    """One small Claude call: the narration and the on-screen texts of every scene, together."""
    data = await claude.ask_json(prompt(lines, src, dst), SYSTEM, kind="dub", project_id=pid, model=model or MODEL,
                                 effort="low")
    return parse(data, lines)


async def post_copy(pid: str, title: str, narration: str, language: str, extra: str, model: str | None = None) -> dict:
    """One small Claude call (the Export tab's "Write with Claude"): title, caption and hashtags in the dub's language."""
    post = await claude.write_post(title, narration, language, extra, project_id=pid, model=model or MODEL)
    return {k: post[k] for k in ("title", "description", "hashtags", "youtube_tags", "thumbnail_text") if post.get(k)}


# ------------------------------------------------------------------ timing

def fit_voice(voice: float, room: float) -> dict:
    """How a new line of `voice` seconds fits the `room` its scene has for it: read up to MAX_SPEED faster, then the
    scene is held longer by `extend` seconds. Never shorter, never cut."""
    if room <= 0.05 or voice <= room + 1e-3:
        return {"speed": 1.0, "extend": 0.0}
    speed = round(min(MAX_SPEED, voice / room), 3)
    extend = round(voice / speed - room, 2)
    return {"speed": speed, "extend": extend if extend >= 0.01 else 0.0}


# ------------------------------------------------------------------ captions

def caption_style(groups: list[dict]) -> tuple[int, int]:
    """How many words and characters the original's caption groups hold at most, so the dub's look the same."""
    if not groups:
        return 3, 18
    words = max(len(g.get("words") or str(g.get("text", "")).split()) for g in groups)
    chars = max(len(str(g.get("text") or "")) for g in groups)
    return max(2, min(6, words)), max(12, min(40, chars))


def regroup(lines: list[dict], max_words: int = 3, max_chars: int = 18, spaced: bool = True) -> list[dict]:
    """Caption groups from the new voice: `lines` are [{"frame", "start" (the voice's start in the video), "words":
    [[start, end, word], …] (from the voice's start)}]. A group holds at most `max_words` and `max_chars` (unless a
    single word is longer) and closes after punctuation."""
    sep = " " if spaced else ""
    if not spaced:
        max_chars = max(6, max_chars // 2)
    groups = []

    def close(frame: int, cur: list):
        i = len(groups)
        groups.append({"id": f"group-{i}", "frame": frame, "start": cur[0][0], "end": cur[-1][1],
                       "text": sep.join(w for _, _, w in cur),
                       "words": [{"id": f"word-{i}-{k}", "text": w, "start": a, "end": b} for k, (a, b, w) in enumerate(cur)]})

    for line in lines:
        cur = []
        for a, b, w in line["words"]:
            if cur and len(sep.join([*(x[2] for x in cur), w])) > max_chars:
                close(line["frame"], cur)
                cur = []
            cur.append((round(line["start"] + a, 3), round(line["start"] + b, 3), w))
            if len(cur) >= max_words or re.search(r"[.!?,;:…。、！？]$", w):
                close(line["frame"], cur)
                cur = []
        if cur:
            close(line["frame"], cur)
    return groups


def write_captions(root: Path, groups: list[dict], is_spaced: bool = True):
    """The dub's caption groups into caption_groups.json and the captions composition."""
    path, cap = design._caption_files(root)
    if path.exists():
        data = json.loads(path.read_text())
        data["groups"] = groups
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    if not cap.exists():
        return
    src = cap.read_text(encoding="utf-8")
    plain = [{k: g[k] for k in ("id", "start", "end", "text", "words")} for g in groups]
    src = re.sub(r"(var GROUPS\s*=\s*)(\[.*?\])(\s*;)",
                 lambda m: m.group(1) + json.dumps(plain, ensure_ascii=False, separators=(",", ":")) + m.group(3),
                 src, count=1, flags=re.S)
    if not is_spaced:  # no space after each word in a language written without them
        src = src.replace('w.text + " "', "w.text")
    cap.write_text(src, encoding="utf-8")


# ------------------------------------------------------------------ on-screen texts and Fit

def text_width(text: str) -> float:
    """A text's width in Latin letters: CJK and Hangul count about double, combining marks (Thai vowels) nothing."""
    w = 0.0
    for c in text:
        if unicodedata.combining(c) or unicodedata.category(c) == "Mn":
            continue
        w += 1.8 if unicodedata.east_asian_width(c) in ("W", "F") else 1.0
    return w


def fitted_size(size: float, old: str, new: str, floor: float) -> float | None:
    """The font size that fits a translated text in the box the original filled (None: it fits as it is). A short
    text (a line) shrinks with its width; a longer one wraps, so it shrinks with the square root."""
    a, b = text_width(old), text_width(new)
    if not a or b <= a * 1.15:
        return None
    ratio = a / b if len(old.split()) <= 3 else (a / b) ** 0.5
    return round(max(floor, size * max(FIT_FLOOR, ratio)), 1)


_RULE = re.compile(r"([^{}<>]+)\{([^{}]*)\}")


def css_font_size(src: str, i: int) -> float | None:
    """The font size (px) of a scene's text `i`: its tag's inline style, else the last CSS rule for its class or id."""
    slots = design._slots(src)
    if not 0 <= i < len(slots):
        return None
    at = slots[i]["tag"][0]
    tag = src[at:src.index(">", at) + 1]
    px = r"font-size\s*:\s*(\d+(?:\.\d+)?)px"
    if (m := re.search(r'\sstyle="[^"]*?' + px, tag)):
        return float(m.group(1))
    a = design._attrs(tag)
    names = [f".{c}" for c in (a.get("class") or "").split()] + ([f"#{a['id']}"] if a.get("id") else [])
    size = None
    for style in re.findall(r"<style\b[^>]*>(.*?)</style\s*>", src, re.S | re.I):
        for sel, body in _RULE.findall(re.sub(r"/\*.*?\*/", "", style, flags=re.S)):
            last = [s.strip().split()[-1] for s in sel.split(",") if s.strip()]
            if (m := re.search(px, body)) and any(re.search(re.escape(n) + r"(?![\w-])", x) for x in last for n in names):
                size = float(m.group(1))
    return size


def apply_texts(root: Path, result: dict) -> list[dict]:
    """The translated on-screen texts into a Claude Motion project, the Design tab's way. → what changed."""
    changed = []
    for s in design.scenes(root):
        r = result.get(s["id"])
        if not r:
            continue
        path = root / s["src"]
        src = path.read_text(encoding="utf-8")
        for i in sorted(r["texts"], reverse=True):  # later texts first: the earlier ones keep their place
            if i < len(s["texts"]) and r["texts"][i] != s["texts"][i]:
                src = design.set_text(src, i, r["texts"][i])
                changed.append({"scene": s["id"], "index": i, "old": s["texts"][i], "new": r["texts"][i]})
        path.write_text(src, encoding="utf-8")
    return changed


def fit_texts(root: Path, changed: list[dict]) -> list[dict]:
    """Fit, for the translated texts the check found too big: each made smaller (an inline font-size, as the Design
    tab's Fit button does) by how much longer it got, or by SHRINK when it didn't get much longer, never below the
    size `formats` holds readable. → the texts made smaller."""
    w, h = formats.canvas(root)
    floor = round(min(w, h) * formats.MIN_TEXT, 1)
    scenes = {s["id"]: s for s in design.scenes(root)}
    done = []
    for c in changed:
        s = scenes.get(c["scene"])
        if not s:
            continue
        size = css_font_size((root / s["src"]).read_text(encoding="utf-8"), c["index"])
        if not size:
            continue
        new = fitted_size(size, c["old"], c["new"], floor) or round(max(floor, size * SHRINK), 1)
        if new and new < size - 0.5:
            design.fit_text(root, c["scene"], c["index"], new)
            done.append({**c, "size": new})
    return done


def flagged(changed: list[dict], issues: list[dict]) -> list[dict]:
    """The changed texts the check says run off the video, out of their box or under something (errors and
    warnings: an "info" is a text sliding out in a transition)."""
    words = [str(i.get("text") or "").strip().lower() for i in issues
             if i["kind"] == "layout" and i.get("text") and i.get("severity") in ("error", "warning")]
    return [c for c in changed if any(w and w in c["new"].lower() for w in words)]


def translated_keys(keys: set[str], changed: list[dict]) -> set[str]:
    """The original's check findings as the dub's would name them: a finding is keyed by its text, so the same
    finding on a translated text (a title sliding out in the same transition) isn't new."""
    out = set(keys)
    for k in keys:
        for c in changed:
            if c["old"] and c["old"] in k:
                out.add(k.replace(c["old"], c["new"]))
    return out


# ------------------------------------------------------------------ the scenes to translate

def motion_lines(root: Path) -> list[dict]:
    meta = json.loads((root / "audio_meta.json").read_text()) if (root / "audio_meta.json").exists() else {}
    voices = {v["frame"]: v for v in meta.get("voices", [])}
    out = []
    for n, s in enumerate(design.scenes(root), 1):
        v = voices.get(n) or {}
        out.append({"id": s["id"], "seconds": round(float(v.get("duration_s") or (s["end"] - s["start"])), 1),
                    "narration": str(v.get("text") or ""), "texts": s["texts"]})
    return out


def quick_lines(tl: dict) -> list[dict]:
    return [{"id": s["id"], "seconds": round(s["end"] - s["start"], 1) if s.get("end") is not None else None,
             "narration": s["text"], "texts": [s["chapter"]] if s.get("chapter") else []} for s in tl.get("scenes") or []]


def quick_timeline(tl: dict, result: dict, language: str, voice: str) -> dict:
    """The Quick timeline in the new language: same clips, music, sound and look; new words, voice and chapters."""
    tl = copy.deepcopy(tl)
    tl["language"] = language
    tl.pop("caption_font", None)
    if tl.get("voice") != tts.NO_VOICE:
        tl["voice"] = voice or render.DEFAULT_VOICES.get(language, render.DEFAULT_VOICES["English"])
    for s in tl["scenes"]:
        r = result.get(s["id"])
        if r:
            s["text"] = r["narration"] or s["text"]
            if s.get("chapter") and r["texts"].get(0):
                s["chapter"] = r["texts"][0]
    return tl


# ------------------------------------------------------------------ Claude Motion: the new voice in the old picture

def _frames(index: str) -> list[tuple[dict, dict | None]]:
    """Each scene's element in index.html with its voice element."""
    els = [(tag, design._attrs(a)) for tag, a in design._EL.findall(index)]
    voices = {a.get("id"): a for tag, a in els if tag == "audio"}
    return [(a, voices.get(f"{a.get('id')}-voice")) for tag, a in els
            if tag == "div" and "frames/" in a.get("data-composition-src", "")]


def _set_duration(index: str, el_id: str, seconds: float) -> str:
    return re.sub(rf'(<audio\s+id="{re.escape(el_id)}"[^>]*?data-duration=")[^"]*(")',
                  lambda m: m.group(1) + design._num(seconds) + m.group(2), index, count=1, flags=re.S)


async def retime(root: Path, language: str) -> dict:
    """After the new lines are recorded (audio_meta.json): fit each into its scene — a little faster, then held
    longer — then the voice elements, captions and storyboard follow. → {"faster": [scene n], "longer": [{n, s}]}."""
    meta_path = root / "audio_meta.json"
    meta = json.loads(meta_path.read_text())
    voices = {v["frame"]: v for v in meta.get("voices", [])}
    index = (root / "index.html").read_text(encoding="utf-8")
    frames, scenes = _frames(index), design.scenes(root)
    fits, faster = [], []
    for n, (s, (_, vel)) in enumerate(zip(scenes, frames), 1):
        v = voices.get(n)
        if not v:
            fits.append({"speed": 1.0, "extend": 0.0})
            continue
        start = float(vel["data-start"]) if vel else s["start"]
        f = fit_voice(float(v["duration_s"]), s["end"] - start - min(TAIL, s["hold"]))
        if f["speed"] > 1:
            wav = root / v["path"]
            tmp = wav.with_name(wav.stem + ".fast.wav")
            await render._ffmpeg("-i", wav, "-af", f"atempo={f['speed']:.3f}", tmp)
            tmp.replace(wav)
            v["duration_s"] = round(await render.media_duration(wav), 3)
            v["words"] = [{**w, "start": round(w["start"] / f["speed"], 3), "end": round(w["end"] / f["speed"], 3)}
                          for w in v.get("words") or []]
            faster.append(n)
        fits.append(f)
    for s, f in reversed(list(zip(scenes, fits))):  # last first: an earlier scene's boundary stays where it was
        if f["extend"]:
            design.extend(root, s, f["extend"])
    index = (root / "index.html").read_text(encoding="utf-8")
    lines = []
    for n, (_, vel) in enumerate(_frames(index), 1):
        v = voices.get(n)
        if not v or not vel:
            continue
        index = _set_duration(index, vel["id"], v["duration_s"])
        words = [[w["start"], w["end"], w["text"]] for w in v.get("words") or []]
        if spaced(language):  # edge-tts drops punctuation; the captions take it back from the line
            words = render.attach_punctuation(words, v.get("text") or "")
        lines.append({"frame": n, "start": float(vel["data-start"]), "words": words})
    (root / "index.html").write_text(index, encoding="utf-8")
    groups_path, _ = design._caption_files(root)
    old = json.loads(groups_path.read_text()).get("groups", []) if groups_path.exists() else []
    max_words, max_chars = caption_style(old)
    write_captions(root, regroup(lines, max_words, max_chars, spaced(language)), spaced(language))
    meta["voices"] = sorted(voices.values(), key=lambda v: v["frame"])
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    if (root / "STORYBOARD.md").exists():
        final = design.scenes(root)
        templates._set_story(root, {n: round(s["end"] - s["start"], 2) for n, s in enumerate(final, 1)},
                             {n: v["text"] for n, v in voices.items() if v.get("text")})
    return {"faster": faster, "longer": [{"n": n, "s": f["extend"]} for n, f in enumerate(fits, 1) if f["extend"]]}


async def make_motion(pid: str, src_root: Path, dest: Path, result: dict, req: dict, brand: dict | None) -> dict:
    """Copy a Claude Motion project into `dest` and dub it (not rendered yet): texts, fonts, voice, timing, captions.
    `req` carries the dub's language, voice and rate. → {"changed", "fonts", "faster", "longer"}; the check and Fit
    come after (they need HyperFrames)."""
    shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_root, dest, symlinks=True, ignore=formats._SKIP)
    design.keep(dest)
    language = req["language"]
    changed = apply_texts(dest, result)
    text = " ".join([r["narration"] for r in result.values()] + [t for r in result.values() for t in r["texts"].values()])
    swaps = font_swaps(dest, language, text)
    for sw in swaps:
        design.swap_font(dest, sw["old"], sw["new"], sw["css"])
    lines = [{"frame": n, "text": result[s["id"]]["narration"]} for n, s in enumerate(design.scenes(dest), 1)
             if result.get(s["id"], {}).get("narration")]
    await motion.record_voice(pid, dest, {**req, "music": "none"}, brand, lines)  # the music bed stays as it was
    timing = await retime(dest, language)
    design.keep(dest)
    return {"changed": changed, "fonts": [{"old": s["old"], "new": s["new"]} for s in swaps], **timing}
