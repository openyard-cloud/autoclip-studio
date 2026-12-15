"""Caption timing: Quick's word captions (edge-tts word boundaries → caption groups → ASS) and the Design tab's
caption edits on a Claude Motion project."""
import json

import pytest

from app import design, layers, render

WORDS = [[0.0, 0.3, "Sleep"], [0.3, 0.7, "resets"], [0.7, 0.9, "your"], [0.9, 1.4, "brain"],
         [1.6, 1.9, "every"], [1.9, 2.4, "night"]]


def test_attach_punctuation_recovers_what_tts_drops():
    out = render.attach_punctuation(WORDS, "Sleep resets your brain, every night!")
    assert [w[2] for w in out] == ["Sleep", "resets", "your", "brain,", "every", "night!"]
    assert [w[:2] for w in out] == [w[:2] for w in WORDS]


def test_attach_punctuation_keeps_words_it_cannot_match():
    out = render.attach_punctuation([[0, 1, "hello"], [1, 2, "world"]], "Completely different text")
    assert [w[2] for w in out] == ["hello", "world"]


def test_caption_chunks_group_by_count_length_and_punctuation():
    words = render.attach_punctuation(WORDS, "Sleep resets your brain, every night!")
    chunks = render.caption_chunks(words, 3.0)
    assert [" ".join(w[2] for w in g) for _, _, g in chunks] == ["Sleep resets your", "brain,", "every night!"]
    starts = [a for a, _, _ in chunks]
    ends = [b for _, b, _ in chunks]
    assert starts == [0.0, 0.9, 1.6]
    assert ends[:-1] == starts[1:]  # each group stays until the next one starts
    assert ends[-1] == 3.0  # the last one until the scene ends


def test_caption_chunks_never_end_before_their_last_word():
    chunks = render.caption_chunks([[0.0, 2.5, "Long"]], 1.0)
    assert chunks[0][1] == 2.5


def test_caption_chunks_respect_max_chars():
    words = [[i, i + 1, "abcdefghij"] for i in range(3)]
    assert len(render.caption_chunks(words, 3, max_words=3, max_chars=18)) == 2


def test_ass_time_format():
    assert render._ass_time(0) == "0:00:00.00"
    assert render._ass_time(61.5) == "0:01:01.50"
    assert render._ass_time(3725.25) == "1:02:05.25"
    assert render._ass_time(-1) == "0:00:00.00"


def test_build_ass_highlights_one_word_per_event():
    ass = render.build_ass(WORDS[:3], "Sleep resets your", 2.0, (1080, 1920), dict(render.DEFAULT_CAPTIONS))
    events = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
    assert len(events) == 3  # bold preset: one event per spoken word
    assert "PlayResX: 1080" in ass and "PlayResY: 1920" in ass
    assert events[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.30,Default")
    assert "{\\c&H004DE1FF}SLEEP{\\c&H00FFFFFF} RESETS YOUR" in events[0]


def test_build_ass_sizes_captions_to_the_format():
    tall = render.build_ass(WORDS[:2], "Sleep resets", 1, (1080, 1920), {"preset": "box"})
    wide = render.build_ass(WORDS[:2], "Sleep resets", 1, (1920, 1080), {"preset": "box"})
    assert ",77," in tall.split("Style: Default,")[1][:60] and ",77," in wide.split("Style: Default,")[1][:60]
    assert "PlayResX: 1920" in wide


def test_build_ass_none_preset_and_chapter_card():
    assert render.build_ass(WORDS, "x", 3, (1080, 1920), {"preset": "none"}) is None
    ass = render.build_ass(WORDS, "x", 3, (1080, 1920), {"preset": "none"}, chapter="Part {1}")
    events = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
    assert len(events) == 1 and events[0].endswith("PART (1)") and ",Chapter," in events[0]  # the bold look


def test_srt_times_and_numbering():
    srt = layers._srt([(0, 1.5, "Hello"), (61.25, 62, "World")])
    assert srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nHello\n")
    assert "2\n00:01:01,250 --> 00:01:02,000\nWorld" in srt


# ------------------------------------------------------------------ Design tab captions (Claude Motion)

def test_retime_keeps_timings_for_the_same_word_count():
    group = {"id": "group-0", "start": 0.1, "end": 1.4,
             "words": [{"id": "w-0", "text": "Sleep", "start": 0.1, "end": 0.6}, {"id": "w-1", "text": "resets", "start": 0.6, "end": 1.4}]}
    out = design._retime(group, ["Rest", "fixes"])
    assert [(w["text"], w["start"], w["end"]) for w in out] == [("Rest", 0.1, 0.6), ("fixes", 0.6, 1.4)]


def test_retime_shares_the_span_by_word_length():
    group = {"id": "group-0", "start": 0.0, "end": 1.0,
             "words": [{"id": "w-0", "text": "a", "start": 0.0, "end": 0.5}, {"id": "w-1", "text": "b", "start": 0.5, "end": 1.0}]}
    out = design._retime(group, ["one", "two", "three"])
    assert out[0]["start"] == 0.0 and out[-1]["end"] == pytest.approx(1.0, abs=1e-3)
    assert [w["id"] for w in out] == ["w-0", "w-1", "w-2"]
    assert out[2]["end"] - out[2]["start"] > out[0]["end"] - out[0]["start"]  # longer word, longer time
    assert all(a["end"] == pytest.approx(b["start"], abs=2e-3) for a, b in zip(out, out[1:]))


def test_edit_caption_updates_both_files(motion_project):
    design.edit_caption(motion_project, "group-1", "your whole brain")
    groups = json.loads((motion_project / "caption_groups.json").read_text())["groups"]
    g = next(g for g in groups if g["id"] == "group-1")
    assert g["text"] == "your whole brain" and len(g["words"]) == 3
    assert g["words"][0]["start"] == 1.4 and g["words"][-1]["end"] == pytest.approx(2.9, abs=1e-3)
    html = (motion_project / "compositions" / "captions.html").read_text()
    assert '"text":"your whole brain"' in html
    assert design.dirty(motion_project)  # undo / discard copies were kept
    with pytest.raises(ValueError):
        design.edit_caption(motion_project, "group-1", "   ")


def test_edit_hold_moves_everything_after_the_scene(motion_project):
    assert design.scenes(motion_project)[0]["hold"] == 0
    design.edit_hold(motion_project, "frame-1", 1.0)
    scenes = design.scenes(motion_project)
    assert scenes[0]["hold"] == 1.0 and scenes[1]["start"] == 4.0
    assert design.state(motion_project)["duration"] == 7.0
    groups = json.loads((motion_project / "caption_groups.json").read_text())["groups"]
    assert groups[2]["start"] == 4.1  # the next scene's captions moved with it
    assert groups[0]["start"] == 0.1
    design.undo(motion_project)
    assert design.scenes(motion_project)[1]["start"] == 3.0 and not design.dirty(motion_project)
