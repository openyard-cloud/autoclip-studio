"""Other formats: fitting Claude Motion scenes into a new canvas, the readability rule that decides when Claude is
needed, Claude's layout CSS (with a fake Claude), and the reframing focus of Quick clips."""
import asyncio
import json
import re

import pytest
from PIL import Image, ImageDraw

from app import claude, design, formats, motion, render

PORTRAIT, LANDSCAPE, SQUARE = (1080, 1920), (1920, 1080), (1080, 1080)


# ------------------------------------------------------------------ sizes and fitting

def test_others_skip_the_current_format_and_treat_tiktok_as_vertical():
    assert formats.others("shorts") == ["youtube", "square"]
    assert formats.others("tiktok") == ["youtube", "square"]
    assert formats.others("youtube") == ["shorts", "square"]
    assert formats.others(None) == ["youtube", "square"]


@pytest.mark.parametrize("src,dst,scale,x,y", [
    (PORTRAIT, LANDSCAPE, 0.5625, 656, 0),
    (PORTRAIT, SQUARE, 0.5625, 236, 0),
    (LANDSCAPE, PORTRAIT, 0.5625, 0, 656),
    (SQUARE, PORTRAIT, 1.0, 0, 420),
    (SQUARE, LANDSCAPE, 1.0, 420, 0),
])
def test_fit_centres_the_whole_scene(src, dst, scale, x, y):
    assert formats.fit(src, dst) == {"scale": scale, "x": x, "y": y}


def test_fitted_scene_stays_inside_the_new_canvas():
    for src in formats.SIZES.values():
        for dst in formats.SIZES.values():
            f = formats.fit(src, dst)
            assert 0 <= f["x"] and f["x"] + src[0] * f["scale"] <= dst[0] + 1
            assert 0 <= f["y"] and f["y"] + src[1] * f["scale"] <= dst[1] + 1


# ------------------------------------------------------------------ readability

def test_font_sizes_reads_css_inline_and_gsap_sizes():
    src = '<style>.a{font-size: 96px} .b { font-size:40.5px }</style><p style="font-size: 6px">x</p>' \
          '<script>tl.to(".c", {fontSize: "72px"})</script>'
    assert formats.font_sizes(src) == [96.0, 40.5, 72.0]  # 6px is decoration, not text


def test_readability_flags_a_tall_scene_in_a_wide_frame_as_mostly_empty():
    src = "<style>.t{font-size:110px}.s{font-size:52px}</style>"
    assert formats.readability(src, PORTRAIT, LANDSCAPE) == ["empty"]
    assert formats.readability(src, PORTRAIT, SQUARE) == []
    assert formats.readability(src, SQUARE, PORTRAIT) == []


def test_readability_flags_text_that_gets_too_small():
    src = "<style>.t{font-size:60px}.s{font-size:30px}</style>"  # 30px × 0.5625 ≈ 17px on a 1080 frame
    assert "small" in formats.readability(src, PORTRAIT, SQUARE)


def test_plan_lists_scenes_per_format(motion_project):
    assert [s["reasons"] for s in formats.plan(motion_project, "youtube")] == [["empty"], ["empty"]]
    assert [s["reasons"] for s in formats.plan(motion_project, "square")] == [[], []]
    assert [s["n"] for s in formats.plan(motion_project, "square")] == [1, 2]


# ------------------------------------------------------------------ rewriting the project

def test_retarget_index_resizes_the_canvas_and_the_slide_transitions(motion_project):
    index = formats.retarget_index((motion_project / "index.html").read_text(), PORTRAIT, LANDSCAPE)
    assert 'data-width="1920"' in index and 'data-height="1080"' in index
    assert 'data-width="1080"' not in index
    assert 'content="width=1920, height=1080"' in index
    head = index[:index.index("</head>")]
    assert head.count("width: 1920px") == 2 and head.count("height: 1080px") == 2  # html/body and #root
    assert "width: 1080px" not in head and "height: 1920px" not in head
    assert 'x: -1920' in index and '{ x: 1920 }' in index  # the push slide travels the new width
    assert "duration: 0.4" in index


def test_retarget_index_leaves_other_numbers_alone():
    src = '<html><head></head><body><div id="root" data-width="1080" data-height="1920"></div>' \
          '<script>tl.to("#a", { x: 540, y: 1920 }, 3); tl.to("#b", { y: -1920 }, 1080);</script></body></html>'
    out = formats.retarget_index(src, PORTRAIT, LANDSCAPE)
    assert "x: 540" in out and "y: 1080" in out and "y: -1080" in out and "}, 1080)" in out


def test_retarget_captions_scales_its_look_with_the_height(motion_project):
    cap = formats.retarget_captions((motion_project / "compositions" / "captions.html").read_text(), PORTRAIT, LANDSCAPE)
    assert 'data-width="1920"' in cap and 'data-height="1080"' in cap
    assert "top: 900px" in cap and "height: 180px" in cap  # the captions' band: the bottom 1/6 of 1080
    assert "font-size: 41px" in cap  # 73px on 1920 → 41px on 1080, as the workflow sizes it
    assert '"start":0.1' in cap  # the words' timing is untouched


def test_fit_frame_keeps_the_design_and_scales_the_root(motion_project):
    src = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    out = formats.fit_frame(src, PORTRAIT, LANDSCAPE)
    root = re.search(r'<div id="root"[^>]*>', out).group(0)
    assert 'data-width="1920"' in root and 'data-height="1080"' in root
    assert "translate: 656px 0px; scale: 0.5625" in out
    assert "width: 1080px !important; height: 1920px !important" in out
    assert out.rstrip().endswith("</template>") and out.index("data-autoclip-format") < out.rindex("</template>")
    assert design.texts(out) == design.texts(src)
    assert formats.fit_frame(out, PORTRAIT, LANDSCAPE).count("data-autoclip-format") == 1  # fitting twice: one block
    assert ".frame-1-bg { background: transparent !important; }" in out  # its ground is painted on the whole canvas


def test_ground_finds_the_full_bleed_background(motion_project):
    f1 = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    f2 = (motion_project / "compositions" / "frames" / "frame-2.html").read_text()
    assert formats.ground(f1, PORTRAIT)["background"].startswith("radial-gradient(")
    assert formats.ground(f2, PORTRAIT) == {"selector": ".frame-2-bg", "background": "#0f2a2a"}
    root = '<template><div id="root" data-composition-id="f">{}</div><style>{}</style></template>'
    assert formats.ground(root.format('<div class="bg"></div>', ".bg{position:absolute;inset:0;background:url(a.jpg)}"),
                          PORTRAIT) is None  # a picture
    assert formats.ground(root.format('<div class="card"></div>', ".card{width:300px;background:#fff}"), PORTRAIT) is None
    nested = root.format('<div class="panel"><div class="fill"></div></div>', ".fill{inset:0;background:#123456}")
    assert formats.ground(nested, PORTRAIT) is None  # fills its panel, not the scene
    top = root.format('<img src="a.png"><div class="clip bg"></div>', "#root .bg { inset: 0; background: #123456 }")
    assert formats.ground(top, PORTRAIT) == {"selector": "#root .bg", "background": "#123456"}
    by_attr = root.format('<div id="f01-bg" class="clip"></div>', '[id="f01-bg"] { position: absolute; inset: 0; '
                          'z-index: 0; background: #0A0B0E; }')  # written this way by Claude in a real video
    assert formats.ground(by_attr, PORTRAIT) == {"selector": '[id="f01-bg"]', "background": "#0A0B0E"}
    assert formats.ground(by_attr.replace('[id="f01-bg"]', "[class~='clip']"), PORTRAIT)["background"] == "#0A0B0E"
    assert formats.ground(by_attr.replace('[id="f01-bg"]', '[id^="f01"]'), PORTRAIT) is None  # not a plain id match


def test_build_makes_a_fitted_copy_and_leaves_the_original(motion_project, tmp_path):
    before = {p: p.read_bytes() for p in motion_project.rglob("*") if p.is_file()}
    dest = tmp_path / "formats" / "square"
    scenes = formats.build(motion_project, dest, "square")
    assert [s["id"] for s in scenes] == ["frame-1", "frame-2"]
    assert {p: p.read_bytes() for p in motion_project.rglob("*") if p.is_file()} == before
    assert formats.canvas(dest) == SQUARE
    assert design.state(dest)["width"] == 1080 and design.state(dest)["height"] == 1080
    assert [s["texts"] for s in design.scenes(dest)] == [s["texts"] for s in design.scenes(motion_project)]
    assert [(s["start"], s["end"]) for s in design.scenes(dest)] == [(s["start"], s["end"]) for s in design.scenes(motion_project)]
    assert "format: 1080x1080" in (dest / "STORYBOARD.md").read_text()
    assert '.scene[data-composition-id="frame-2"] { background: #0f2a2a; }' in (dest / "index.html").read_text()
    assert json.loads((dest / ".format.json").read_text()) == {"format": "square", "from": [1080, 1920]}


# ------------------------------------------------------------------ Claude's layout CSS (a fake Claude)

def test_clean_css_accepts_layout_and_refuses_markup():
    assert formats.clean_css("```css\n.a { left: 10px; }\n```") == ".a { left: 10px; }"
    assert formats.clean_css(".a { left: 10px; ") is None
    assert formats.clean_css("</style><script>alert(1)</script>") is None
    assert formats.clean_css("@import url(https://x.test/a.css);") is None
    assert formats.clean_css(".a { background: url(https://x.test/a.png) }") is None
    assert formats.clean_css("") is None


def test_relayout_prompt_names_the_new_canvas_and_its_limits(motion_project):
    frame = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    prompt = formats.relayout_prompt(frame, PORTRAIT, "youtube")
    assert "1080×1920" in prompt and "1920×1080 (16:9)" in prompt
    assert "above y = 900px" in prompt and "at least 24px" in prompt
    assert "vertical feed" not in prompt
    assert "x 65–918px" in formats.relayout_prompt(frame, LANDSCAPE, "shorts")
    assert "Sleep resets your brain" in prompt


class FakeClaude:
    def __init__(self, css=".frame-1-title { left: 960px; top: 300px; width: 860px; }"):
        self.css, self.calls = css, []

    async def __call__(self, prompt, system="", **kw):
        self.calls.append({"prompt": prompt, **kw})
        return {"css": self.css}


def _report(*_):
    pass


def test_make_motion_without_claude_fits_every_scene(motion_project, tmp_path, monkeypatch):
    fake = FakeClaude()
    monkeypatch.setattr(claude, "ask_json", fake)
    done = asyncio.run(formats.make_motion("p1", motion_project, tmp_path / "out", "youtube", False, None, _report))
    assert fake.calls == []
    assert done == {"fitted": [1, 2], "relaid": [], "unreadable": [1, 2], "calls": 0, "issues": []}


def test_make_motion_relays_out_only_the_scenes_that_need_it(motion_project, tmp_path, monkeypatch):
    fake = FakeClaude()
    monkeypatch.setattr(claude, "ask_json", fake)

    async def check(root):
        return {}
    monkeypatch.setattr(motion, "check", check)
    dest = tmp_path / "out"
    done = asyncio.run(formats.make_motion("p1", motion_project, dest, "youtube", True, set(), _report))
    assert len(fake.calls) == 2 and done["calls"] == 2 and done["relaid"] == [1, 2]
    assert all(c["effort"] == "low" and c["kind"] == "formats" for c in fake.calls)
    assert "data-autoclip-format" not in fake.calls[0]["prompt"]  # Claude sees the scene as designed, not the fit
    frame = (dest / "compositions" / "frames" / "frame-1.html").read_text()
    assert "width: 1920px !important; height: 1080px !important" in frame and "left: 960px" in frame
    assert "scale: 0.5625" not in frame
    assert design.texts(frame) == design.texts((motion_project / "compositions" / "frames" / "frame-1.html").read_text())


def test_a_relayout_that_fails_the_check_goes_back_to_the_fit(motion_project, tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "ask_json", FakeClaude())

    async def check(root):  # the new layout of scene 1 runs off the edge; the second scene is fine
        return {"layout": {"findings": [{"code": "canvas_overflow", "severity": "error", "text": "Sleep resets",
                                          "time": 1.0}]}}
    monkeypatch.setattr(motion, "check", check)
    dest = tmp_path / "out"
    done = asyncio.run(formats.make_motion("p1", motion_project, dest, "youtube", True, set(), _report))
    assert done["relaid"] == [2] and done["unreadable"] == [1] and done["issues"] == []
    assert "scale: 0.5625" in (dest / "compositions" / "frames" / "frame-1.html").read_text()


def test_unusable_css_keeps_the_scene_fitted(motion_project, tmp_path, monkeypatch):
    monkeypatch.setattr(claude, "ask_json", FakeClaude(css="<script>x</script>"))
    done = asyncio.run(formats.make_motion("p1", motion_project, tmp_path / "out", "youtube", True, None, _report))
    assert done["relaid"] == [] and done["calls"] == 2


def test_known_check_findings_are_not_reported_again(motion_project, tmp_path, monkeypatch):
    finding = {"code": "content_overlap", "severity": "warning", "text": "Memories are filed", "time": 4.0}

    async def check(root):
        return {"layout": {"findings": [finding]}}
    monkeypatch.setattr(motion, "check", check)
    known = {i["key"] for i in design.issues({"layout": {"findings": [finding]}})}
    done = asyncio.run(formats.make_motion("p1", motion_project, tmp_path / "a", "square", False, known, _report))
    assert done["issues"] == []
    done = asyncio.run(formats.make_motion("p1", motion_project, tmp_path / "b", "square", False, set(), _report))
    assert [i["text"] for i in done["issues"]] == ["Memories are filed"]


# ------------------------------------------------------------------ Quick: reframing focus

def _picture(w, h, box=None, color=(230, 40, 40)):
    img = Image.new("RGB", (w, h), (90, 90, 90))
    if box:
        ImageDraw.Draw(img).rectangle(box, fill=color)
    return img


def test_saliency_focus_finds_the_subject():
    fx, fy = formats.saliency_focus(_picture(320, 180, (40, 110, 90, 160)))  # a red block, left and low
    assert fx < 0.35 and fy > 0.6
    fx, fy = formats.saliency_focus(_picture(180, 320, (120, 20, 170, 70)))  # right and high
    assert fx > 0.65 and fy < 0.35


def test_saliency_focus_is_the_centre_when_nothing_stands_out():
    assert formats.saliency_focus(_picture(320, 180)) == (0.5, 0.5)
    assert formats.saliency_focus(_picture(2, 2)) == (0.5, 0.5)


def test_crop_around_keeps_the_crop_inside_the_picture():
    assert render.crop_around(1080, 1920, [0.3, 0.5]) == \
        ["crop=1080:1920:x='clip(iw*0.300-1080/2,0,iw-1080)':y='clip(ih*0.500-1920/2,0,ih-1920)'"]
    kb = render.crop_around(1920, 1080, [1.4, -1], drift=4.0)
    assert kb[0] == "scale=iw*1.12:-2" and "iw*1.000-1920/2+min((iw-1920)*0.6,iw*0.05)*(t/4.000-0.5)" in kb[1]
    assert "ih*0.000-1080/2" in kb[1]


def test_quick_timeline_sets_the_format_and_keeps_the_original(monkeypatch):
    async def focus(pid, path, start, length):
        return [0.25, 0.4]

    async def ensure(pid, clip):
        return "clip.mp4"
    monkeypatch.setattr(formats, "clip_focus", focus)
    monkeypatch.setattr(render, "ensure_clip_file", ensure)
    tl = {"format": "shorts", "scenes": [
        {"id": "s1", "text": "a", "start": 0, "end": 2, "clip": {"provider": "pixabay", "url": "u"}},
        {"id": "s2", "text": "b", "start": 2, "end": 4, "clip": {"provider": "motion", "colors": ["#000", "#111"]}}]}
    out = asyncio.run(formats.quick_timeline("p1", tl, "youtube", _report))
    assert out["format"] == "youtube" and tl["format"] == "shorts"
    assert out["scenes"][0]["clip"]["focus"] == [0.25, 0.4] and "focus" not in tl["scenes"][0]["clip"]
    assert "focus" not in out["scenes"][1]["clip"]  # animated backgrounds are drawn at the new size
