"""Templates: how an episode written by Claude is checked against the template's slots before it is built."""
from app import templates

T = {"scenes": [
    {"id": "frame-1", "kind": "fixed", "words": 4, "slots": []},
    {"id": "frame-2", "kind": "fill", "words": 10,
     "slots": [{"index": 0, "label": "Title", "original": "Step 1: clean up", "max_chars": 20, "case": "as-is"},
               {"index": 1, "label": "Point", "original": "WASTE OUT", "max_chars": 13, "case": "upper"}]},
]}


def _episode(narration="one two three four five six seven eight nine ten", texts=None):
    return {"scenes": [{"id": "frame-2", "narration": narration, "texts": texts or {"0": "Step 2: rest", "1": "DEEP SLEEP"}}]}


def test_a_fitting_episode_has_no_problems():
    assert templates._check_episode(T, _episode()) == []


def test_fixed_scenes_need_nothing():
    assert not any("frame-1" in p for p in templates._check_episode(T, _episode()))


def test_missing_scene_slot_and_length_problems():
    assert templates._check_episode(T, {"scenes": []}) == ["frame-2: missing narration"]
    problems = templates._check_episode(T, _episode(narration="too short", texts={"0": "x" * 25}))
    assert "frame-2: narration has 2 words, it needs about 10" in problems
    assert "frame-2 slot 0: 25 characters, max 20" in problems
    assert "frame-2 slot 1: missing" in problems


def test_fit_applies_case_and_cuts_at_a_word():
    upper = T["scenes"][1]["slots"][1]
    assert templates._fit("deep   sleep", upper) == "DEEP SLEEP"
    plain = {"max_chars": 12, "case": "as-is"}
    assert templates._fit("Sleep resets your brain", plain) == "Sleep resets"
    assert templates._fit("Supercalifragilistic", plain) == "Supercalifra"


def test_case_detection():
    assert templates._case("WASTE OUT!") == "upper"
    assert templates._case("Waste out") == "as-is"
    assert templates._case("123") == "as-is"


def test_storyboard_sections_and_fields(motion_project):
    story = (motion_project / "STORYBOARD.md").read_text()
    sec = templates._section(story, 2)
    assert sec.startswith("## Frame 2") and "Frame 1" not in sec
    assert templates._field(sec, "voiceover") == "Step one: clean up."
    assert templates._section(story, 9) == ""


def test_set_story_updates_durations_and_voiceover(motion_project):
    templates._set_story(motion_project, {2: 2.5}, {2: 'Step two: "rest"'})
    sec = templates._section((motion_project / "STORYBOARD.md").read_text(), 2)
    assert "- duration: 2.5s" in sec and templates._field(sec, "voiceover") == "Step two: 'rest'"


def test_redraw_instruction_only_for_redraw_scenes():
    assert templates.redraw_instruction(T, _episode()) is None
    t = {"scenes": [{"id": "frame-3", "kind": "redraw", "purpose": "the picture"}]}
    text = templates.redraw_instruction(t, {"scenes": [{"id": "frame-3", "narration": "A new brain"}]})
    assert "frame-3 (the picture): now says “A new brain”" in text


def test_stretch_changes_only_the_scene_length(tmp_path):
    f = tmp_path / "frame.html"
    f.write_text('<div data-composition-id="frame-1" data-duration="3.4"><div class="clip" data-duration="1.2"></div></div>')
    templates._stretch(f, 3.4, 4.0)
    assert f.read_text() == '<div data-composition-id="frame-1" data-duration="4"><div class="clip" data-duration="1.2"></div></div>'
    assert templates._root_duration(f, "frame-1") == 4.0
