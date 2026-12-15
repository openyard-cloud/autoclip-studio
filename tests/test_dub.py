"""Dubbing: Claude's translation (parsed and checked, with a fake Claude), fitting a new voice into a scene (faster
within limits, then held longer — never cut), captions re-timed from the new voice, the translated texts made to fit,
fonts that lack the new letters swapped, and dubs as versions of a project (with a fake render)."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app import claude, db, design, dub, main, motion, pipeline, render
from app.config import FONT_PATH, VIDEOS_DIR

LINES = [{"id": "frame-1", "seconds": 3.0, "narration": "Giấc ngủ làm mới bộ não.", "texts": ["Ngủ ngon", "MẸO NHỎ", "3"]},
         {"id": "frame-2", "seconds": 3.0, "narration": "Bước một: dọn dẹp.", "texts": []}]


# ------------------------------------------------------------------ Claude's translation

def test_prompt_sends_seconds_texts_and_both_languages():
    text = dub.prompt(LINES, "Vietnamese", "English")
    assert "from Vietnamese into English" in text
    data = json.loads(text[text.index("["):text.index("\n\nReply")])
    assert data[0] == {"id": "frame-1", "seconds": 3.0, "narration": "Giấc ngủ làm mới bộ não.",
                       "texts": {"0": "Ngủ ngon", "1": "MẸO NHỎ", "2": "3"}}
    assert "texts" not in data[1]


def test_parse_keeps_every_scene_and_cleans_texts():
    data = {"scenes": [{"id": "frame-1", "narration": "  Sleep   resets your brain. ",
                        "texts": {"0": "“Sleep well”", "1": "small tip", "2": "3"}},
                       {"id": "frame-2", "narration": "Step one: clean up."}, {"id": "ghost", "narration": "x"}]}
    out, missed = dub.parse(data, LINES)
    assert set(out) == {"frame-1", "frame-2"}
    assert out["frame-1"]["narration"] == "Sleep resets your brain."
    assert out["frame-1"]["texts"] == {0: "Sleep well", 1: "SMALL TIP", 2: "3"}  # quotes off, UPPERCASE kept
    assert out["frame-2"] == {"narration": "Step one: clean up.", "texts": {}} and missed == []


def test_parse_keeps_a_text_claude_left_out_and_says_so():
    data = {"scenes": [{"id": "frame-1", "narration": "Sleep resets your brain.", "texts": ["Sleep well"]},
                       {"id": "frame-2", "narration": "Step one."}]}
    out, missed = dub.parse(data, LINES)
    assert out["frame-1"]["texts"] == {0: "Sleep well", 1: "MẸO NHỎ", 2: "3"}
    assert missed == ["scene 1 text 1", "scene 1 text 2"]


@pytest.mark.parametrize("data", [{"scenes": [{"id": "frame-1", "narration": "Sleep."}]}, {"scenes": "nope"}, {}, []])
def test_parse_refuses_a_translation_without_some_narration(data):
    with pytest.raises(ValueError, match="no narration"):
        dub.parse(data, LINES)


def test_translate_is_one_small_call_on_the_light_model(monkeypatch):
    calls = []

    async def fake(prompt, system, **kw):
        calls.append(kw)
        return {"scenes": [{"id": "frame-1", "narration": "Sleep."}, {"id": "frame-2", "narration": "Step one."}]}
    monkeypatch.setattr(claude, "ask_json", fake)
    out, _ = asyncio.run(dub.translate(LINES, "Vietnamese", "English", "p1"))
    assert out["frame-2"]["narration"] == "Step one."
    assert calls == [{"kind": "dub", "project_id": "p1", "model": "haiku", "effort": "low"}]


# ------------------------------------------------------------------ the free voice

def test_free_voice_waits_longer_each_time_the_service_sends_no_audio(monkeypatch, tmp_path):
    import edge_tts
    from app import tts
    tries, waits = [], []

    async def once(text, voice, rate, dest):
        tries.append(voice)
        if len(tries) < 4:  # the service closes the connection three times running, then answers
            raise edge_tts.exceptions.ConnectionClosedBeforeAudio("closed", close_code=1006)
        return [[0.0, 0.4, "Xin"]]

    async def sleep(s):
        waits.append(s)
    monkeypatch.setattr(tts, "_edge_once", once)
    monkeypatch.setattr(tts.asyncio, "sleep", sleep)
    assert asyncio.run(tts._edge("Xin chào", "vi-VN-HoaiMyNeural", 1.0, tmp_path / "a.mp3")) == [[0.0, 0.4, "Xin"]]
    assert waits == [2.0, 4.0, 8.0]

    tries.clear(), waits.clear()
    monkeypatch.setattr(tts, "EDGE_TRIES", 3)
    with pytest.raises(edge_tts.exceptions.NoAudioReceived):  # still nothing after the last try: the error goes up
        asyncio.run(tts._edge("Xin chào", "vi-VN-HoaiMyNeural", 1.0, tmp_path / "a.mp3"))
    assert len(tries) == 3 and waits == [2.0, 4.0]


# ------------------------------------------------------------------ timing

def test_a_line_that_fits_changes_nothing():
    assert dub.fit_voice(2.5, 3.0) == {"speed": 1.0, "extend": 0.0}
    assert dub.fit_voice(3.0, 3.0) == {"speed": 1.0, "extend": 0.0}


def test_a_slightly_long_line_is_read_a_little_faster():
    assert dub.fit_voice(3.2, 3.0) == {"speed": 1.067, "extend": 0.0}


@pytest.mark.parametrize("voice,room", [(4.5, 3.0), (10.0, 2.0), (3.31, 3.0), (6.0, 5.9)])
def test_a_long_line_is_sped_up_within_limits_then_held_longer_never_cut(voice, room):
    f = dub.fit_voice(voice, room)
    assert 1.0 <= f["speed"] <= dub.MAX_SPEED
    assert voice / f["speed"] <= room + f["extend"] + 0.01  # every word is said before the scene ends
    if voice / room > dub.MAX_SPEED:
        assert f["speed"] == dub.MAX_SPEED and f["extend"] > 0


# ------------------------------------------------------------------ captions

WORDS = [[0.0, 0.3, "Sleep"], [0.3, 0.7, "resets"], [0.7, 0.9, "your"], [0.9, 1.4, "brain."], [1.6, 1.9, "Every"],
         [1.9, 2.4, "night"]]


def test_regroup_times_captions_from_the_new_voice():
    groups = dub.regroup([{"frame": 1, "start": 0.0, "words": WORDS[:4]}, {"frame": 2, "start": 3.4, "words": WORDS[4:]}],
                         max_words=3)
    assert [g["text"] for g in groups] == ["Sleep resets your", "brain.", "Every night"]
    assert [g["frame"] for g in groups] == [1, 1, 2]
    assert groups[2]["start"] == 5.0 and groups[2]["end"] == 5.8  # the second line starts at 3.4 s
    assert groups[0]["words"][1] == {"id": "word-0-1", "text": "resets", "start": 0.3, "end": 0.7}
    assert [g["id"] for g in groups] == ["group-0", "group-1", "group-2"]


def test_regroup_without_spaces_joins_the_words():
    words = [[0.0, 0.4, "睡眠"], [0.4, 0.8, "は"], [0.8, 1.2, "脳を"], [1.2, 1.8, "整える"], [1.8, 2.0, "。"]]
    groups = dub.regroup([{"frame": 1, "start": 0.0, "words": words}], max_words=6, max_chars=12, spaced=False)
    assert [g["text"] for g in groups] == ["睡眠は脳を", "整える。"]


def test_caption_style_follows_the_original_groups():
    groups = json.loads((pytest.importorskip("pathlib").Path(__file__).parent / "fixtures" / "motion" /
                         "caption_groups.json").read_text())["groups"]
    assert dub.caption_style(groups) == (4, 18)
    assert dub.caption_style([]) == (3, 18)


def test_quick_captions_without_spaces():
    ass = render.build_ass([[0, 0.5, "สวัสดี"], [0.5, 1.0, "ครับ"]], "สวัสดีครับ", 1.5, (1080, 1920),
                           {"preset": "minimal"}, spaced=False)
    assert ",สวัสดีครับ" in ass


# ------------------------------------------------------------------ Claude Motion: texts, Fit and timing

def test_css_font_size_reads_the_text_class_or_inline_style(motion_project):
    src = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    assert design.texts(src) == ["Sleep resets your brain", "Every night, in four steps"]
    assert dub.css_font_size(src, 0) == 112 and dub.css_font_size(src, 1) == 52
    assert dub.css_font_size(src.replace('<h1 class="frame-1-title"', '<h1 class="frame-1-title" style="font-size: 90px"'), 0) == 90


def test_fitted_size_shrinks_only_a_much_longer_text():
    assert dub.fitted_size(100, "Sleep well", "Dormi bene", 24) is None
    assert dub.fitted_size(100, "Sleep", "Schlaf gut jede Nacht", 24) == 70.0  # a line: with its width, at most 30%
    assert dub.fitted_size(40, "Two short words", "Two short words and then some more", 30) == 30.0  # floor
    assert dub.text_width("睡眠") == 3.6 and dub.text_width("ที่") == 1.0  # wide CJK; Thai marks take no room


def test_apply_and_fit_texts_the_design_tab_way(motion_project):
    result = {"frame-1": {"narration": "x", "texts": {0: "Il sonno rimette in ordine il tuo cervello", 1: "Ogni notte"}}}
    changed = dub.apply_texts(motion_project, result)
    assert [(c["index"], c["new"]) for c in changed] == [(1, "Ogni notte"), (0, "Il sonno rimette in ordine il tuo cervello")]
    src = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    assert design.texts(src) == ["Il sonno rimette in ordine il tuo cervello", "Ogni notte"]
    assert "style=" not in src  # nothing is made smaller before the check says so
    fitted = dub.fit_texts(motion_project, changed)  # the check found both running over
    src = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    assert [(f["index"], f["size"]) for f in fitted] == [(1, 44.2), (0, 82.9)]  # not much longer: SHRINK; longer: by its length
    assert dub.css_font_size(src, 0) == 82.9 and dub.css_font_size(src, 1) == 44.2
    issues = [{"kind": "layout", "text": "cervello", "severity": "error"}, {"kind": "contrast", "text": "notte"},
              {"kind": "layout", "text": "notte", "severity": "info"}]  # info: a text sliding out in a transition
    assert [c["index"] for c in dub.flagged(changed, issues)] == [0]


def test_the_originals_findings_carry_over_to_the_translated_texts():
    keys = {"layout:canvas_overflow:Giấc ngủ làm mới bộ não", "contrast:Mỗi đêm:#fff:#eee", "runtime:x:y"}
    changed = [{"old": "Giấc ngủ làm mới bộ não", "new": "Sleep resets your brain"}, {"old": "Mỗi đêm", "new": "Every night"}]
    out = dub.translated_keys(keys, changed)
    assert keys <= out and {"layout:canvas_overflow:Sleep resets your brain", "contrast:Every night:#fff:#eee"} <= out


def _recorded(root, durations: dict[int, float], texts: dict[int, str]):
    """audio_meta.json as motion.record_voice leaves it after recording the new lines."""
    meta = json.loads((root / "audio_meta.json").read_text())
    (root / "assets" / "voice").mkdir(parents=True, exist_ok=True)
    for v in meta["voices"]:
        d, words = durations[v["frame"]], texts[v["frame"]].split()
        v.update(duration_s=d, text=texts[v["frame"]],
                 words=[{"id": f"w{k}", "text": w, "start": round(d * k / len(words), 3),
                         "end": round(d * (k + 1) / len(words), 3)} for k, w in enumerate(words)])
    (root / "audio_meta.json").write_text(json.dumps(meta))


@pytest.fixture
def no_ffmpeg(monkeypatch):
    speed = []

    async def ffmpeg(*args, cwd=None):
        speed.append(next(a for a in args if str(a).startswith("atempo")))
        args[-1].write_bytes(b"wav")
    async def duration(path):  # the 4.4 s line read 10% faster
        return 4.0
    monkeypatch.setattr(render, "_ffmpeg", ffmpeg)
    monkeypatch.setattr(render, "media_duration", duration)
    return speed


def test_retime_keeps_the_picture_and_holds_a_scene_for_a_longer_line(motion_project, no_ffmpeg):
    _recorded(motion_project, {1: 2.4, 2: 4.4}, {1: "Il sonno ripara il cervello.", 2: "Primo passo: fare pulizia profonda."})
    done = asyncio.run(dub.retime(motion_project, "Italian"))
    assert done["faster"] == [2] and no_ffmpeg == ["atempo=1.100"]
    assert done["longer"] == [{"n": 2, "s": 1.0}]  # 4.4 s / 1.1 = 4 s in a 3 s scene: held 1 s longer
    scenes = design.scenes(motion_project)
    index = (motion_project / "index.html").read_text()
    assert scenes[0]["start"] == 0 and scenes[0]["end"] == 3  # scene 1 fits: it stays as it was
    assert scenes[1]["start"] == 3 and scenes[1]["end"] == 7  # scene 2 is held longer, every word said
    assert 'data-composition-id="main"' in index and 'data-duration="7"' in index
    assert 'id="el-frame-1-voice"\n        src="assets/voice/01.wav"\n        data-start="0"\n        data-duration="2.4"' in index
    groups = json.loads((motion_project / "caption_groups.json").read_text())["groups"]
    assert groups[0]["text"] == "Il sonno ripara il" and groups[-1]["text"].endswith("profonda.")
    assert groups[-1]["start"] >= 3 and groups[-1]["end"] <= scenes[1]["end"]
    cap = (motion_project / "compositions" / "captions.html").read_text()
    assert "Primo passo" in cap and "Sleep resets" not in cap
    assert '"Primo passo: fare pulizia profonda."' in (motion_project / "STORYBOARD.md").read_text()


def test_retime_of_lines_that_fit_leaves_the_timing_alone(motion_project, no_ffmpeg):
    _recorded(motion_project, {1: 2.0, 2: 2.5}, {1: "Sleep resets your brain.", 2: "Step one: clean up."})
    before = [(s["start"], s["end"]) for s in design.scenes(motion_project)]
    done = asyncio.run(dub.retime(motion_project, "English"))
    assert done == {"faster": [], "longer": []} and no_ffmpeg == []
    assert [(s["start"], s["end"]) for s in design.scenes(motion_project)] == before


# ------------------------------------------------------------------ fonts that lack the new letters

def test_font_covers_reads_the_font_file():
    assert dub.font_covers(FONT_PATH, "Xin chào, giấc ngủ!") is True
    assert dub.font_covers(FONT_PATH, "Sleep well") is True
    assert dub.font_covers(FONT_PATH, "นอนหลับ") is False
    assert dub.font_covers(FONT_PATH, "睡眠") is False
    assert dub.font_covers(FONT_PATH.with_name("nope.ttf"), "นอน") is None


def test_family_covers_knows_google_fonts_scripts():
    assert dub.family_covers(None, "Mali", "Thai", "นอน") is True
    assert dub.family_covers(None, "Inter", "Thai", "นอน") is False
    assert dub.family_covers(None, "Some Brand Font", "Thai", "นอน") is None
    assert dub.family_covers(None, "Inter", "English", "Sleep") is True
    assert dub.family_covers(None, "Baloo 2", "Hindi", "नींद") is True


def test_font_swaps_switch_a_font_without_the_script(motion_project):
    frame = motion_project / "compositions" / "frames" / "frame-1.html"
    frame.write_text(frame.read_text().replace("font-family: sans-serif;", 'font-family: "Montserrat", sans-serif;'))
    assert dub.font_swaps(motion_project, "English", "Sleep well") == []
    swaps = dub.font_swaps(motion_project, "Japanese", "睡眠")
    assert swaps == [{"old": "Montserrat", "new": "Noto Sans JP", "css": dub.SCRIPT_FONTS["japanese"][1]}]
    design.swap_font(motion_project, "Montserrat", "Noto Sans JP", swaps[0]["css"])
    src = frame.read_text()
    assert '"Noto Sans JP", sans-serif' in src and "family=Noto+Sans+JP" in src


def test_a_local_font_file_is_checked_letter_by_letter(motion_project):
    (motion_project / "assets" / "fonts").mkdir(parents=True)
    (motion_project / "assets" / "fonts" / "brand.ttf").write_bytes(FONT_PATH.read_bytes())
    frame = motion_project / "compositions" / "frames" / "frame-1.html"
    frame.write_text(frame.read_text().replace(
        "<style>", "<style>\n@font-face { font-family: 'Brand'; src: url('../../assets/fonts/brand.ttf'); }\n", 1)
        .replace("font-family: sans-serif;", "font-family: 'Brand', sans-serif;"))
    assert dub.family_covers(motion_project, "Brand", "Vietnamese", "Giấc ngủ") is True
    assert dub.family_covers(motion_project, "Brand", "Thai", "นอน") is False
    assert [s["new"] for s in dub.font_swaps(motion_project, "Thai", "นอน")] == ["Noto Sans Thai"]


def test_quick_captions_get_a_font_with_the_new_letters(monkeypatch):
    fetched = []

    async def fetch(family, weight=700):
        fetched.append(family)
        return FONT_PATH
    monkeypatch.setattr(dub, "fetch_font", fetch)
    assert asyncio.run(dub.caption_font({}, None, "English", "Sleep well")) is None
    assert asyncio.run(dub.caption_font({}, None, "Thai", "นอนหลับ")) == {"family": "Noto Sans Thai", "file": str(FONT_PATH)}
    assert fetched == ["Noto Sans Thai"]


# ------------------------------------------------------------------ Quick timeline and versions

def test_quick_timeline_keeps_the_picture_and_changes_the_words():
    tl = {"engine": "classic", "language": "Vietnamese", "voice": "vi-VN-HoaiMyNeural", "music": "x.mp3",
          "scenes": [{"id": "s1", "text": "Xin chào", "chapter": "Mở đầu", "clip": {"id": "c1"}, "start": 0, "end": 2}]}
    out = dub.quick_timeline(tl, {"s1": {"narration": "Hello", "texts": {0: "Intro"}}}, "English", "")
    assert out["scenes"][0] == {**tl["scenes"][0], "text": "Hello", "chapter": "Intro"}
    assert out["language"] == "English" and out["voice"] == render.DEFAULT_VOICES["English"] and out["music"] == "x.mp3"
    assert tl["scenes"][0]["text"] == "Xin chào"  # the project's own timeline is untouched
    silent = dub.quick_timeline({**tl, "voice": "none"}, {"s1": {"narration": "Hello", "texts": {}}}, "English", "")
    assert silent["voice"] == "none"


def _quick_project():
    p = db.create_project({"topic": "Giấc ngủ", "format": "shorts", "engine": "classic", "language": "Vietnamese"})
    (VIDEOS_DIR / f"{p['id']}_v1.mp4").write_bytes(b"x")
    extra = {"versions": [{"version": 1, "file": f"{p['id']}_v1.mp4", "note": "First cut", "at": 1}], "history": [],
             "reviews": {}}
    tl = {"engine": "classic", "format": "shorts", "language": "Vietnamese", "voice": "vi-VN-HoaiMyNeural",
          "scenes": [{"id": "s1", "text": "Giấc ngủ làm mới bộ não.", "start": 0, "end": 2, "clip": {"id": "c"}}]}
    db.update_project(p["id"], extra=extra, timeline=tl, status="ready", version=1, script={"title": "Giấc ngủ"},
                      video_path=str(VIDEOS_DIR / f"{p['id']}_v1.mp4"))
    return db.get_project(p["id"])


def test_make_dub_saves_a_version_with_its_post_copy(monkeypatch):
    p = _quick_project()
    calls = []

    async def fake_claude(prompt, system=None, **kw):
        calls.append(kw["kind"])
        if kw["kind"] == "dub":
            return {"scenes": [{"id": "s1", "narration": "Sleep refreshes your brain."}]}
        return {"title": "Sleep refreshes your brain", "description": "Why sleep matters.", "hashtags": ["sleep"]}

    async def fake_render(pid, tl, out, on_progress):
        on_progress(1.0)
        out.write_bytes(b"dub")
        return {**tl, "rendered": True}

    async def thumb(path):
        return path
    monkeypatch.setattr(claude, "ask_json", fake_claude)
    monkeypatch.setattr(render, "render_timeline", fake_render)
    monkeypatch.setattr(render, "thumbnail", thumb)
    asyncio.run(pipeline.make_dub(p["id"], "English", ""))
    p = db.get_project(p["id"])
    v = p["extra"]["versions"][-1]
    assert calls == ["dub", "post"] and p["error"] is None and p["status"] == "ready"
    assert v["dub"] == "en" and v["of"] == 1 and v["file"] == f"{p['id']}_v1_en.mp4" and v["note"] == "Dub of v1"
    assert v["post"]["title"] == "Sleep refreshes your brain" and v["timeline"]["scenes"][0]["text"] == "Sleep refreshes your brain."
    assert v["calls"] == 2 and "format" not in v
    assert p["version"] == 1 and p["timeline"]["scenes"][0]["text"] == "Giấc ngủ làm mới bộ não."  # the original stays
    assert pipeline._dub(p, "en")["file"] == v["file"] and pipeline._variant(p, "shorts") is None
    assert pipeline.layers_base(p)["version"] == 1 and pipeline.variant_label(v) == "EN"
    plan = pipeline.dubs_plan(p)
    assert plan["language"] == "Vietnamese" and plan["calls"] == 2
    assert "Vietnamese" not in [x["language"] for x in plan["languages"]]
    en = next(x for x in plan["languages"] if x["code"] == "en")
    assert en["version"]["current"] is True
    assert next(x for x in plan["languages"] if x["code"] == "th")["font"] == "Noto Sans Thai"


def test_a_failed_translation_leaves_the_project_as_it_was(monkeypatch):
    p = _quick_project()

    async def fake_claude(prompt, system, **kw):
        return {"scenes": []}
    monkeypatch.setattr(claude, "ask_json", fake_claude)
    asyncio.run(pipeline.make_dub(p["id"], "English", ""))
    p = db.get_project(p["id"])
    assert len(p["extra"]["versions"]) == 1 and p["status"] == "ready" and "no narration" in p["error"]
    assert pipeline.DUB_JOBS.get(p["id"]) is None


def test_a_dub_that_fails_after_the_translation_reuses_it_when_tried_again(monkeypatch):
    p = _quick_project()
    calls, renders = [], []

    async def fake_claude(prompt, system=None, **kw):
        calls.append(kw["kind"])
        if kw["kind"] == "dub":
            return {"scenes": [{"id": "s1", "narration": "Sleep refreshes your brain."}]}
        return {"title": "Sleep", "description": "Why sleep matters.", "hashtags": ["sleep"]}

    async def fake_render(pid, tl, out, on_progress):
        renders.append(tl["scenes"][0]["text"])
        if len(renders) == 1:
            raise RuntimeError("The service closed the connection before sending any audio")  # the voice failed
        out.write_bytes(b"dub")
        return tl

    async def thumb(path):
        return path
    monkeypatch.setattr(claude, "ask_json", fake_claude)
    monkeypatch.setattr(render, "render_timeline", fake_render)
    monkeypatch.setattr(render, "thumbnail", thumb)
    asyncio.run(pipeline.make_dub(p["id"], "English", ""))
    assert "closed the connection" in db.get_project(p["id"])["error"] and calls == ["dub"]
    assert pipeline._translation_file(p["id"], "en").exists()

    asyncio.run(pipeline.make_dub(p["id"], "English", ""))  # tried again: the same translation, no new Claude call
    p = db.get_project(p["id"])
    assert calls == ["dub", "post"] and p["error"] is None
    assert renders == ["Sleep refreshes your brain."] * 2 and p["extra"]["versions"][-1]["dub"] == "en"
    assert not pipeline._translation_file(p["id"], "en").exists()  # made: a later dub asks Claude again


def test_api_checks_the_language_and_saves_a_dubs_caption(monkeypatch):
    client = TestClient(main.app)
    p = _quick_project()
    started = []

    async def fake(pid, language, voice="", model=None):
        started.append((language, voice))
    monkeypatch.setattr(pipeline, "make_dub", fake)
    from app import settings
    monkeypatch.setattr(settings, "get", lambda section: {"source": "api_key"} if section == "claude" else {})
    assert client.get(f"/api/projects/{p['id']}/dubs").status_code == 200
    assert client.post(f"/api/projects/{p['id']}/dubs", json={"language": "Vietnamese"}).status_code == 400
    assert client.post(f"/api/projects/{p['id']}/dubs", json={"language": "Klingon"}).status_code == 400
    assert client.post(f"/api/projects/{p['id']}/dubs", json={"language": "English", "voice": "local:abc"}).status_code == 400
    assert client.post(f"/api/projects/{p['id']}/dubs", json={"language": "Thai"}).status_code == 200
    asyncio.run(asyncio.sleep(0))
    assert started == [("Thai", "")]
    assert client.put(f"/api/projects/{p['id']}/dubs/th/post-copy", json={"title": "x"}).status_code == 404
    assert client.post(f"/api/projects/{p['id']}/layers?dub=th").status_code == 409  # queued: busy
    db.update_project(p["id"], status="ready")
    assert client.post(f"/api/projects/{p['id']}/layers?dub=th").status_code == 404
    assert client.post(f"/api/projects/{p['id']}/covers", json={"version": 1, "dub": "th"}).status_code == 404
    out = VIDEOS_DIR / f"{p['id']}_v1_th.mp4"
    out.write_bytes(b"d")
    pipeline._save_derived(p["id"], out, {"version": 1}, {"dub": "th"}, "Dub of v1", {"post": {"title": "a"}})
    r = client.put(f"/api/projects/{p['id']}/dubs/th/post-copy", json={"title": " นอน ", "hashtags": ["#sleep", " "]})
    assert r.status_code == 200 and r.json()["title"] == "นอน" and r.json()["hashtags"] == ["sleep"]
    assert pipeline._dub(db.get_project(p["id"]), "th")["post"]["title"] == "นอน"
