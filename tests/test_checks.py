"""The layout / readability check: HyperFrames' findings turned into the issues the Design tab, templates and other
formats show — only the ones an edit brought in, one per line of text."""
import json

from app import design, templates

REPORT = {
    "contrast": {"findings": [
        {"severity": "warning", "text": "Every night", "fg": "#c9d3ea", "bg": "#24345c", "ratio": 3.9, "requiredRatio": 4.5, "time": 1.2},
        {"severity": "info", "text": "ignored", "fg": "#fff", "bg": "#fff"}]},
    "layout": {"findings": [
        {"code": "canvas_overflow", "severity": "error", "text": "Sleep", "time": 0.5},
        {"code": "canvas_overflow", "severity": "error", "text": "resets", "time": 0.6},
        {"code": "container_overflow", "severity": "info", "selector": ".x", "time": 2},
        {"code": "text_occluded", "severity": "info", "text": "brain", "time": 2.5},
        {"code": "unknown_code", "severity": "error", "text": "x"}]},
    "runtime": {"findings": [{"severity": "error", "code": "js", "message": "boom", "time": 0},
                             {"severity": "warning", "code": "js", "message": "meh"}]},
}


def test_issues_keep_what_people_can_act_on():
    found = design.issues(REPORT)
    kinds = [(i["kind"], i.get("text") or i.get("message")) for i in found]
    assert ("contrast", "Every night") in kinds
    assert ("layout", "Sleep") in kinds and ("layout", "resets") in kinds
    assert ("layout", "brain") in kinds  # an occluded text counts even as "info"
    assert ("runtime", "boom") in kinds
    assert not any(t in ("ignored", "meh", "x") for _, t in kinds)
    assert all(i["key"] for i in found)


def test_diff_issues_merges_words_of_one_line_and_drops_known_ones():
    found = design.issues(REPORT)
    out = design.diff_issues(found, set())
    overflow = [i for i in out if i.get("message") == "Something runs off the edge of the video"]
    assert len(overflow) == 1 and overflow[0]["text"] == "Sleep resets"
    known = {i["key"] for i in found if i["kind"] == "contrast"}
    assert not any(i["kind"] == "contrast" for i in design.diff_issues(found, known))
    assert design.diff_issues(found, {i["key"] for i in found}) == []


def test_new_issues_compare_with_the_saved_baseline(motion_project):
    found = design.issues(REPORT)
    (motion_project / ".autoclip").mkdir()
    (motion_project / design.BASELINE).write_text(json.dumps([i for i in found if i["kind"] != "runtime"]))
    assert [i["kind"] for i in design.new_issues(motion_project, REPORT)] == ["runtime"]


def test_template_episode_check_ignores_the_templates_own_findings():
    found = design.issues(REPORT)
    t = {"baseline": [i for i in found if i["kind"] == "layout"]}
    assert {i["kind"] for i in templates.check_issues(t, REPORT)} == {"contrast", "runtime"}


def test_design_texts_and_set_text_round_trip(motion_project):
    path = motion_project / "compositions" / "frames" / "frame-2.html"
    src = path.read_text()
    assert design.texts(src) == ["Step 1: clean up", "Waste is washed out", "Memories are filed", "Energy is restored"]
    out = design.set_text(src, 2, "Memories <saved> & filed")
    assert design.texts(out)[2] == "Memories <saved> & filed"
    assert "Memories &lt;saved&gt; &amp; filed" in out
    assert design.texts(design.annotate(out, "frame-2")) == design.texts(out)
    assert 'data-ac-t="frame-2:0"' in design.annotate(out, "frame-2")


def test_fit_text_sets_an_inline_font_size(motion_project):
    design.fit_text(motion_project, "frame-1", 0, 80)
    src = (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    assert '<h1 style="font-size: 80.0px" class="frame-1-title">' in src
    design.fit_text(motion_project, "frame-1", 0, 4)  # never smaller than 8px
    assert 'style="font-size: 8.0px"' in (motion_project / "compositions" / "frames" / "frame-1.html").read_text()


def test_colors_and_edit_color(motion_project):
    colors = {c["hex"] for c in design.colors(motion_project)}
    assert {"#ffd54d", "#0f2a2a", "#7ff0c8"} <= colors
    design.edit_color(motion_project, "#FFD54D", "#00aaff")
    assert "#00aaff" in (motion_project / "compositions" / "frames" / "frame-1.html").read_text()
    assert "#ffd54d" not in {c["hex"] for c in design.colors(motion_project)}
