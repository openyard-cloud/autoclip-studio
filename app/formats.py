"""Other formats: a finished video made again at 9:16, 16:9 or 1:1 without making it again.

Each format becomes a version of the same project ("v3 · 16:9") that downloads on its own, with its own cover and
its own layers. Text, voice, music, captions and timing stay as they are.

- Quick: the timeline is rendered again at the new size. Each background clip is reframed around what matters in
  it — the region of the picture whose edges and colors stand out most — or around the centre when nothing does.
- Claude Motion: a copy of the HyperFrames project is laid out for the new canvas without Claude. Every scene is
  fitted whole into the new frame (scaled and centred on the video's ground color); the canvas, the captions and the
  transitions follow the new size. A scene that would end up too small to read, or that would leave most of the new
  frame empty, is listed before anything runs. When the user agrees, one small Claude call per such scene writes
  layout CSS for the new canvas (texts and animation untouched); HyperFrames' check then compares the result with
  the original video, and a scene whose new layout brought in problems goes back to the fitted one.

The pure helpers (sizes, fitting, readability, rewriting the HyperFrames files, the reframing focus) have no I/O so
the tests can cover them without HyperFrames, ffmpeg or Claude.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from . import activity, claude, design, render

log = logging.getLogger("formats")

SIZES = {"shorts": (1080, 1920), "youtube": (1920, 1080), "square": (1080, 1080)}
LABELS = {"shorts": "9:16", "youtube": "16:9", "square": "1:1"}
ORDER = ("shorts", "youtube", "square")

# A fitted scene must still read: the smallest text at least 2.2% of the frame's shorter side (24 px at 1080), the
# largest at least 4.5% (49 px), and the scene must cover at least 45% of the new frame — a 9:16 scene fitted into
# 16:9 covers 32%, a tall column in a wide frame.
MIN_TEXT, MIN_HEAD, MIN_FILL = 0.022, 0.045, 0.45
CAPTION_BAND = 0.1667  # the captions' band at the bottom of every Claude Motion frame (the workflow's own rule)
MAX_SCENE_CHARS = 60_000  # a bigger scene stays fitted rather than make a large Claude call
_SKIP = shutil.ignore_patterns(".autoclip", "renders", "artifacts", "agent.log", "node_modules", "_layer_*", "review",
                               ".hyperframes")


def normalize(fmt: str | None) -> str:
    return "shorts" if fmt in (None, "", "tiktok") else fmt


def others(fmt: str | None) -> list[str]:
    """The formats a video in `fmt` can be made in."""
    return [f for f in ORDER if f != normalize(fmt)]


def fit(src: tuple[int, int], dst: tuple[int, int]) -> dict:
    """Scale and offset that show the whole `src` canvas inside `dst`, centred."""
    (w0, h0), (w1, h1) = src, dst
    s = min(w1 / w0, h1 / h0)
    return {"scale": round(s, 4), "x": round((w1 - w0 * s) / 2), "y": round((h1 - h0 * s) / 2)}


# ------------------------------------------------------------------ readability of a fitted scene

_FONT_PX = re.compile(r"font-size\s*:\s*(\d+(?:\.\d+)?)px", re.I)
_JS_FONT_PX = re.compile(r"fontSize\s*:\s*[\"']?(\d+(?:\.\d+)?)(?:px)?[\"']?", re.I)


def font_sizes(src: str) -> list[float]:
    """The text sizes a scene sets in px (CSS rules, inline styles and GSAP fontSize tweens)."""
    sizes = [float(m.group(1)) for m in _FONT_PX.finditer(src)] + [float(m.group(1)) for m in _JS_FONT_PX.finditer(src)]
    return [x for x in sizes if x >= 8]


def readability(src: str, size: tuple[int, int], dst: tuple[int, int]) -> list[str]:
    """Why a scene fitted whole from `size` into `dst` wouldn't work: "small" (its text would be too small to read)
    and/or "empty" (it would leave most of the frame empty). [] when the fitted scene is fine."""
    s = fit(size, dst)["scale"]
    short = min(dst)
    reasons = []
    sizes = font_sizes(src)
    if sizes and (min(sizes) * s < MIN_TEXT * short or max(sizes) * s < MIN_HEAD * short):
        reasons.append("small")
    if size[0] * size[1] * s * s / (dst[0] * dst[1]) < MIN_FILL:
        reasons.append("empty")
    return reasons


def canvas(root: Path) -> tuple[int, int]:
    index = (root / "index.html").read_text(encoding="utf-8")
    w = re.search(r'data-width="(\d+)"', index)
    h = re.search(r'data-height="(\d+)"', index)
    return (int(w.group(1)) if w else 1080, int(h.group(1)) if h else 1920)


def plan(root: Path, fmt: str) -> list[dict]:
    """Per scene of a Claude Motion project: whether fitting it into `fmt` is enough."""
    size, dst = canvas(root), SIZES[fmt]
    out = []
    for n, s in enumerate(design.scenes(root), 1):
        path = root / s["src"]
        src = path.read_text(encoding="utf-8") if path.exists() else ""
        out.append({"id": s["id"], "n": n, "src": s["src"], "reasons": readability(src, size, dst) if src else []})
    return out


# ------------------------------------------------------------------ rewriting the HyperFrames project

def _swap_dims(text: str, src: tuple[int, int], dst: tuple[int, int]) -> str:
    text = re.sub(rf'data-width="{src[0]}"', f'data-width="{dst[0]}"', text)
    return re.sub(rf'data-height="{src[1]}"', f'data-height="{dst[1]}"', text)


def retarget_index(index: str, src: tuple[int, int], dst: tuple[int, int]) -> str:
    """index.html on the new canvas: its size, the viewport, and how far the slide transitions travel."""
    index = _swap_dims(index, src, dst)
    index = re.sub(r'(<meta\s+name="viewport"\s+content=")[^"]*(")', rf"\g<1>width={dst[0]}, height={dst[1]}\g<2>", index)
    head_end = index.find("</head>")
    head, rest = (index[:head_end], index[head_end:]) if head_end >= 0 else ("", index)
    head = re.sub(rf"(\bwidth\s*:\s*){src[0]}px", rf"\g<1>{dst[0]}px", head)
    head = re.sub(rf"(\bheight\s*:\s*){src[1]}px", rf"\g<1>{dst[1]}px", head)

    def travel(m: re.Match) -> str:
        axis, sign, value = m.group(2), m.group(3), float(m.group(4))
        full = src[0] if axis == "x" else src[1]
        if abs(value - full) > 0.5:
            return m.group(0)
        return f"{m.group(1)}{sign}{dst[0] if axis == 'x' else dst[1]}"

    rest = re.sub(r"<script>.*?</script>",
                  lambda s: re.sub(r"(\b([xy])\s*:\s*)(-?)(\d+(?:\.\d+)?)\b", travel, s.group(0)), rest, flags=re.S)
    return head + rest


def retarget_captions(html: str, src: tuple[int, int], dst: tuple[int, int]) -> str:
    """The captions composition on the new canvas: its size, and every px of its look scaled with the height (the
    workflow sizes the captions' band and type from the canvas height)."""
    html = _swap_dims(html, src, dst)
    k = dst[1] / src[1]

    def style(m: re.Match) -> str:
        return re.sub(r"(-?\d+(?:\.\d+)?)px", lambda x: f"{round(float(x.group(1)) * k)}px", m.group(0))

    return re.sub(r"<style\b.*?</style\s*>", style, html, flags=re.S | re.I)


_ROOT = re.compile(r"<(?!template\b)[\w-]+\b[^>]*\bdata-composition-id=\"[^\"]*\"[^>]*>", re.S)


def _with_style(frame: str, css: str) -> str:
    """A scene with one more style block, inside its <template> (the runtime only clones what is inside)."""
    block = f'<style data-autoclip-format>\n{css.strip()}\n</style>\n'
    frame = re.sub(r"<style data-autoclip-format>.*?</style>\n?", "", frame, flags=re.S)
    at = frame.rfind("</template>")
    return frame[:at] + block + frame[at:] if at >= 0 else frame + block


def fit_frame(frame: str, src: tuple[int, int], dst: tuple[int, int]) -> str:
    """The scene fitted whole into the new canvas: its root keeps the size it was designed at and is scaled and
    centred (individual `translate`/`scale` properties, so a GSAP tween on the root's transform still composes). Its
    full-bleed background layer turns transparent: that ground is painted on the whole canvas instead
    (paint_grounds), so it continues around the scene without a seam."""
    f = fit(src, dst)
    bg = ground(frame, src)
    frame = _ROOT.sub(lambda m: _swap_dims(m.group(0), src, dst), frame, count=1)
    css = (f"#root {{ width: {src[0]}px !important; height: {src[1]}px !important; "
           f"transform-origin: 0 0 !important; translate: {f['x']}px {f['y']}px; scale: {f['scale']}; }}")
    if bg:
        css += f"\n{bg['selector']} {{ background: transparent !important; }}"
    return _with_style(frame, css)


_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SIMPLE = re.compile(r"(?:#root\s+|#root\s*>\s*)?((?:[\w-]+)?(?:[.#][\w-]+)+)")
# `[id="x"]` and `[class~="x"]` mean `#x` and `.x`; Claude writes them for ids that don't make valid `#` selectors
_ATTR = re.compile(r"""\[\s*(id|class)\s*(~?=)\s*(["']?)([\w-]+)\3\s*\]""")


def _plain_selector(selector: str) -> str:
    def plain(m):
        kind, op, name = m.group(1), m.group(2), m.group(4)
        if kind == "id" and op == "=":
            return "#" + name
        return "." + name if kind == "class" and op == "~=" else m.group(0)
    return _ATTR.sub(plain, selector)


class _TopLevel(HTMLParser):
    """The class and id of each element directly inside a scene's root (where its background layers live)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth, self.root, self.found = 0, None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.root is None and "data-composition-id" in a and tag != "template":
            self.root = self.depth
        elif self.root is not None and self.depth == self.root + 1:
            self.found.append({"tag": tag, "id": a.get("id") or "", "class": (a.get("class") or "").split()})
        if tag not in design._VOID:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag not in design._VOID:
            self.depth -= 1
            if self.root is not None and self.depth <= self.root:
                self.root = -10  # past the root: stop collecting

    def handle_startendtag(self, tag, attrs):
        if self.root is not None and self.depth == self.root + 1:
            a = dict(attrs)
            self.found.append({"tag": tag, "id": a.get("id") or "", "class": (a.get("class") or "").split()})


def _matches_top(selector: str, top: list[dict]) -> bool:
    m = _SIMPLE.fullmatch(_plain_selector(selector.strip()))
    if not m:
        return False
    part = m.group(1)
    tag = re.match(r"[\w-]+", part)
    classes, ids = re.findall(r"\.([\w-]+)", part), re.findall(r"#([\w-]+)", part)
    return any((not tag or e["tag"] == tag.group(0)) and all(c in e["class"] for c in classes)
               and all(i == e["id"] for i in ids) for e in top)


def ground(frame: str, size: tuple[int, int]) -> dict | None:
    """A scene's full-bleed background layer — an element right inside its root that covers it, with a solid color
    or a gradient — as {"selector", "background"}. None when it has none, or its ground is a picture."""
    parser = _TopLevel()
    try:
        parser.feed(re.sub(r"<(script|style)\b.*?</\1\s*>", "", frame, flags=re.S | re.I))
    except Exception:
        return None
    for style in re.findall(r"<style\b[^>]*>(.*?)</style\s*>", frame, re.S | re.I):
        for sel, body in _RULE.findall(re.sub(r"/\*.*?\*/", "", style, flags=re.S)):
            decl = {k.strip().lower(): v.strip() for k, v in
                    (d.split(":", 1) for d in body.split(";") if ":" in d)}
            full = re.fullmatch(r"0(px)?", decl.get("inset", "")) or (
                decl.get("width") in ("100%", f"{size[0]}px") and decl.get("height") in ("100%", f"{size[1]}px"))
            bg = decl.get("background") or decl.get("background-image") or decl.get("background-color")
            if full and bg and "url(" not in bg and "var(" not in bg and _matches_top(sel, parser.found):
                return {"selector": sel.strip(), "background": bg.replace("!important", "").strip()}
    return None


def native_frame(frame: str, src: tuple[int, int], dst: tuple[int, int], css: str) -> str:
    """The scene laid out for the new canvas by `css` (written by Claude): the root is the new canvas."""
    frame = _ROOT.sub(lambda m: _swap_dims(m.group(0), src, dst), frame, count=1)
    return _with_style(frame, f"#root {{ width: {dst[0]}px !important; height: {dst[1]}px !important; }}\n{css}")


def paint_grounds(index: str, grounds: dict[str, str]) -> str:
    """Each fitted scene's ground painted on its whole slot of the canvas (the scene's host element in index.html), so
    the space around the fitted scene continues its background and moves with it in transitions."""
    if not grounds:
        return index
    css = "\n".join(f'      .scene[data-composition-id="{sid}"] {{ background: {bg}; }}' for sid, bg in grounds.items())
    return index.replace("</head>", f"    <style data-autoclip-format>\n{css}\n    </style>\n  </head>", 1)


def retarget_story(root: Path, dst: tuple[int, int]):
    """The storyboard and brief name the new canvas, so later steps (and Claude, if asked) know it."""
    sb = root / "STORYBOARD.md"
    if sb.exists():
        text = sb.read_text(encoding="utf-8")
        sb.write_text(re.sub(r"(?m)^(format\s*:\s*).*$", rf"\g<1>{dst[0]}x{dst[1]}", text, count=1), encoding="utf-8")
    brief = root / "BRIEF.md"
    if brief.exists():
        text = brief.read_text(encoding="utf-8")
        brief.write_text(re.sub(r"(?m)^(aspect\s*:\s*).*$", rf"\g<1>{dst[0]}x{dst[1]}", text, count=1), encoding="utf-8")


def clean_css(css: str) -> str | None:
    """Claude's layout CSS, or None when it isn't plain CSS for this scene."""
    css = (css or "").strip()
    if css.startswith("```"):
        css = re.sub(r"^```\w*\n?|\n?```$", "", css).strip()
    if not css or len(css) > 20_000 or css.count("{") != css.count("}"):
        return None
    if re.search(r"<|@import|expression\(|javascript:|url\(\s*['\"]?(https?:|//)", css, re.I):
        return None
    return css


def build(src_root: Path, dest: Path, fmt: str) -> list[dict]:
    """Copy a Claude Motion project into `dest`, laid out for `fmt` by fitting every scene. → plan(dest, fmt) as it
    was before fitting (the scenes that don't read well fitted)."""
    size, dst = canvas(src_root), SIZES[fmt]
    shutil.rmtree(dest, ignore_errors=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_root, dest, symlinks=True, ignore=_SKIP)
    design.keep(dest)
    scenes = plan(dest, fmt)
    grounds = {}
    for s in scenes:
        path = dest / s["src"]
        if path.exists():
            frame = path.read_text(encoding="utf-8")
            if bg := ground(frame, size):
                grounds[s["id"]] = bg["background"]
            path.write_text(fit_frame(frame, size, dst), encoding="utf-8")
    index = dest / "index.html"
    index.write_text(paint_grounds(retarget_index(index.read_text(encoding="utf-8"), size, dst), grounds), encoding="utf-8")
    cap = dest / "compositions" / "captions.html"
    if cap.exists():
        cap.write_text(retarget_captions(cap.read_text(encoding="utf-8"), size, dst), encoding="utf-8")
    retarget_story(dest, dst)
    (dest / ".format.json").write_text(json.dumps({"format": fmt, "from": list(size)}))
    return scenes


# ------------------------------------------------------------------ Claude: layout CSS for one scene

RELAYOUT_SYSTEM = """You re-lay out one scene of an animated HyperFrames video (HTML + CSS + a GSAP timeline) for a
new canvas size. You only write CSS. Reply with JSON only."""

RELAYOUT_PROMPT = """This scene was designed for a {w0}×{h0} canvas. The video is now {w1}×{h1} ({label}).

Write CSS that lays the scene out for {w1}×{h1}. It is added after the scene's own styles, and the scene root
(`#root`) is already {w1}×{h1}.
- Keep every text, color, font, image and the animation as they are. Change only layout: position, size, width,
  height, font-size, line-height, padding, flex/grid direction, columns and gaps.
- Use the new shape: side by side on a wide canvas, stacked on a tall one. The main visual fills at least 40% of
  the frame; nothing is crammed into a corner.
- Keep all content at least {margin}px from every edge and above y = {band}px (the captions' band is below).{vertical}
- Text stays readable: at least {min_text}px, headlines at least {min_head}px.
- The timeline animates transforms (x, y, scale, rotation) and opacity: never set `transform` on an element; place
  things with left/top/right/bottom, width/height, margins, flex or grid.
- Use the scene's own selectors (`#root`, its classes and ids); add `!important` where the scene sets a style inline.

The scene:
```html
{html}
```

Reply with JSON: {{"css": "the CSS rules"}}"""

VERTICAL = ("\n- It is a vertical feed: keep words and key visuals inside x {x0}–{x1}px and y {y0}–{y1}px (TikTok's and "
            "Reels' buttons and caption cover the rest).")


def relayout_prompt(frame: str, src: tuple[int, int], fmt: str) -> str:
    w1, h1 = SIZES[fmt]
    short = min(w1, h1)
    vertical = VERTICAL.format(x0=round(w1 * 0.06), x1=round(w1 * 0.85), y0=round(h1 * 0.10), y1=round(h1 * 0.78)) \
        if fmt == "shorts" else ""
    return RELAYOUT_PROMPT.format(w0=src[0], h0=src[1], w1=w1, h1=h1, label=LABELS[fmt], margin=round(short * 0.06),
                                  band=round(h1 * (1 - CAPTION_BAND)), vertical=vertical,
                                  min_text=round(short * MIN_TEXT), min_head=round(short * MIN_HEAD), html=frame.strip())


async def relayout(dest: Path, scene: dict, src: tuple[int, int], fmt: str, pid: str) -> bool:
    """One small Claude call: layout CSS for one scene on the new canvas. False (the scene stays fitted) when the
    scene is too big to send or the answer isn't usable CSS."""
    path = dest / scene["src"]
    fitted = path.read_text(encoding="utf-8")
    original = re.sub(r"<style data-autoclip-format>.*?</style>\n?", "", fitted, flags=re.S)
    original = _ROOT.sub(lambda m: _swap_dims(m.group(0), SIZES[fmt], src), original, count=1)
    if len(original) > MAX_SCENE_CHARS:
        return False
    data = await claude.ask_json(relayout_prompt(original, src, fmt), RELAYOUT_SYSTEM, kind="formats",
                                 project_id=pid, effort="low")
    css = clean_css(str(data.get("css") or ""))
    if not css:
        return False
    path.write_text(native_frame(original, src, SIZES[fmt], css), encoding="utf-8")
    return True


def unfit(dest: Path, scene: dict, src: tuple[int, int], fmt: str):
    """Put a scene back to the fitted layout (after a re-layout that brought in problems)."""
    path = dest / scene["src"]
    frame = re.sub(r"<style data-autoclip-format>.*?</style>\n?", "", path.read_text(encoding="utf-8"), flags=re.S)
    frame = _ROOT.sub(lambda m: _swap_dims(m.group(0), SIZES[fmt], src), frame, count=1)
    path.write_text(fit_frame(frame, src, SIZES[fmt]), encoding="utf-8")


def scene_at(scenes: list[dict], t: float | None) -> str | None:
    """The id of the scene on screen at `t` seconds (design.scenes order)."""
    if t is None:
        return None
    for s in scenes:
        if s["start"] <= t < s["end"] + 1e-3:
            return s["id"]
    return None


async def make_motion(pid: str, src_root: Path, dest: Path, fmt: str, relayout_ok: bool, baseline: set[str] | None,
                      report) -> dict:
    """Lay a Claude Motion project out for `fmt` in `dest` (not rendered yet). → what was done:
    {"fitted": [scene numbers], "relaid": [...], "calls": Claude calls, "issues": new check findings}."""
    from . import motion

    size = canvas(src_root)
    report(5, "Fitting the scenes")
    scenes = build(src_root, dest, fmt)
    todo = [s for s in scenes if s["reasons"]]
    relaid, calls = [], 0
    if todo and relayout_ok:
        for k, s in enumerate(todo, 1):
            report(10 + 30 * (k - 1) // len(todo), f"Claude is re-laying out scene {k} of {len(todo)}")
            activity.add(pid, f"{LABELS[fmt]}: Claude is laying out scene {s['n']} for the new shape")
            try:
                calls += 1
                if await relayout(dest, s, size, fmt, pid):
                    relaid.append(s)
            except Exception as e:  # one scene failing keeps it fitted; the others go on
                log.warning("re-layout of %s %s failed", pid, s["id"], exc_info=True)
                activity.add(pid, f"Scene {s['n']} stays fitted ({str(e)[:120]})", "warn")
    issues: list[dict] = []
    if baseline is not None:
        report(42, "Checking the layout")
        try:
            found = design.diff_issues(design.issues(await motion.check(dest)), baseline)
        except Exception:
            log.warning("format check failed for %s", pid, exc_info=True)
            found = []
        timed = design.scenes(dest)
        bad = {scene_at(timed, i.get("time")) for i in found if i["kind"] == "layout"}
        reverted = set()
        for s in [s for s in relaid if s["id"] in bad]:
            unfit(dest, s, size, fmt)
            relaid.remove(s)
            reverted.add(s["id"])
            activity.add(pid, f"Scene {s['n']}'s new layout had problems: it stays fitted", "warn")
        # A scene put back to its fitted layout no longer has the problems its re-layout brought in.
        issues = [i for i in found if scene_at(timed, i.get("time")) not in reverted]
    return {"fitted": [s["n"] for s in scenes if s not in relaid], "relaid": [s["n"] for s in relaid],
            "unreadable": [s["n"] for s in todo if s not in relaid], "calls": calls, "issues": issues}


# ------------------------------------------------------------------ Quick: reframing a clip around what matters

def saliency_focus(img: Image.Image) -> tuple[float, float]:
    """Where the eye goes in a picture, as fractions (x, y): the centroid of what stands out — strong edges and colors
    far from the picture's average — above the picture's usual level, so grain and texture don't pull it. The centre
    when nothing stands out."""
    img = img.convert("RGB")
    img.thumbnail((96, 96))
    w, h = img.size
    if w < 4 or h < 4:
        return 0.5, 0.5
    edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
    mean = ImageStat.Stat(img).mean
    px, ex = img.load(), edges.load()
    border = max(1, round(min(w, h) * 0.04))
    points = []
    for y in range(border, h - border):
        for x in range(border, w - border):
            r, g, b = px[x, y]
            dist = ((r - mean[0]) ** 2 + (g - mean[1]) ** 2 + (b - mean[2]) ** 2) ** 0.5 / 441.7
            points.append(((0.5 * ex[x, y] / 255 + 0.5 * dist) ** 2, x + 0.5, y + 0.5))
    weights = [v for v, _, _ in points]
    avg = sum(weights) / len(weights) if weights else 0
    if avg <= 1e-6 or (sum((v - avg) ** 2 for v in weights) / len(weights)) ** 0.5 < avg * 0.35:
        return 0.5, 0.5  # flat picture: nothing to follow
    level = sorted(weights)[len(weights) * 6 // 10]  # the picture's usual level: texture, grain, gradients
    total = sx = sy = 0.0
    for v, x, y in points:
        if v > level:
            total += v - level
            sx += (v - level) * x
            sy += (v - level) * y
    if total <= 1e-6:
        return 0.5, 0.5
    return round(sx / total / w, 3), round(sy / total / h, 3)


async def clip_focus(pid: str, path: Path, start: float, length: float) -> list[float]:
    """The focus of a clip over the part a scene shows: three frames, averaged."""
    tmp = render.project_dir(pid) / "cache" / f"focus_{render._hash(str(path), start, length)}"
    tmp.mkdir(parents=True, exist_ok=True)
    points = []
    try:
        for k, f in enumerate((0.25, 0.5, 0.75)):
            frame = tmp / f"{k}.png"
            try:
                await render._ffmpeg("-ss", f"{start + max(0.0, length) * f:.2f}", "-i", path, "-frames:v", "1",
                                     "-vf", "scale=160:-2", frame)
                with Image.open(frame) as im:
                    points.append(saliency_focus(im))
            except Exception:
                continue
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not points:
        return [0.5, 0.5]
    return [round(sum(p[0] for p in points) / len(points), 3), round(sum(p[1] for p in points) / len(points), 3)]


async def quick_timeline(pid: str, tl: dict, fmt: str, report) -> dict:
    """The project's Quick timeline for `fmt`, every footage clip with its focus."""
    tl = copy.deepcopy(tl)
    tl["format"] = fmt
    scenes = tl.get("scenes") or []
    for i, s in enumerate(scenes):
        clip = s.get("clip") or {}
        report(5 + 25 * i // max(1, len(scenes)), "Reframing the clips")
        if clip.get("provider") == "motion" or not clip or clip.get("focus"):
            continue
        try:
            path = await render.ensure_clip_file(pid, clip)
            dur = float(s.get("end") or 0) - float(s.get("start") or 0)
            clip["focus"] = await clip_focus(pid, path, float(s.get("clip_start") or 0), dur if dur > 0 else 3.0)
        except Exception:
            log.warning("focus of %s scene %s failed", pid, s.get("id"), exc_info=True)
    return tl
