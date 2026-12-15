"""Other formats as versions of a project: they sit next to the version they came from without changing the
project's own version, and the API plans and starts them (with the render replaced by a fake)."""
import asyncio
import shutil

import pytest
from fastapi.testclient import TestClient

from app import db, formats, main, motion, pipeline, render
from app.config import VIDEOS_DIR


def _quick_project(fmt="shorts", versions=(1,)):
    p = db.create_project({"topic": "Sleep and the brain", "format": fmt, "engine": "classic"})
    for v in versions:
        (VIDEOS_DIR / f"{p['id']}_v{v}.mp4").write_bytes(b"x")
    extra = {"versions": [{"version": v, "file": f"{p['id']}_v{v}.mp4", "note": "First cut", "at": v} for v in versions],
             "history": [], "reviews": {}}
    tl = {"engine": "classic", "format": fmt, "scenes": [{"id": "s1", "text": "Hi", "start": 0, "end": 2}]}
    db.update_project(p["id"], extra=extra, timeline=tl, status="ready", version=versions[-1],
                      video_path=str(VIDEOS_DIR / f"{p['id']}_v{versions[-1]}.mp4"))
    return db.get_project(p["id"])


def _variant(pid, version, fmt, **info):
    out = VIDEOS_DIR / f"{pid}_v{version}_{fmt}.mp4"
    out.write_bytes(b"y")
    pipeline._save_variant(pid, out, {"version": version, "file": f"{pid}_v{version}.mp4"}, fmt, info)
    return db.get_project(pid)


def test_a_variant_is_a_version_next_to_its_source():
    p = _quick_project(versions=(1, 2))
    p = _variant(p["id"], 2, "youtube")
    v = p["extra"]["versions"][-1]
    assert v == {**v, "version": 2, "format": "youtube", "of": 2, "note": "16:9 version of v2"}
    assert p["version"] == 2 and p["video_path"].endswith("_v2.mp4")  # the project's own version is unchanged
    assert pipeline.layers_base(p) == {"version": 2, "file": f"{p['id']}_v2.mp4"}
    assert pipeline.edit_base(p)["file"] == f"{p['id']}_v2.mp4"
    assert pipeline._base_version(p)["file"] == f"{p['id']}_v2.mp4"
    assert pipeline._variant(p, "youtube")["file"] == f"{p['id']}_v2_youtube.mp4"
    assert pipeline._variant(p, "square") is None


def test_remaking_a_format_replaces_the_old_copy_and_its_files():
    p = _quick_project()
    p = _variant(p["id"], 1, "square", covers={"items": [{"file": "old_cover0.jpg"}]})
    (VIDEOS_DIR / "old_cover0.jpg").write_bytes(b"c")
    (VIDEOS_DIR / f"{p['id']}_v1_square_strip.jpg").write_bytes(b"s")
    p = _variant(p["id"], 1, "square")
    assert [v.get("format") for v in p["extra"]["versions"]] == [None, "square"]
    assert not (VIDEOS_DIR / "old_cover0.jpg").exists()
    assert not (VIDEOS_DIR / f"{p['id']}_v1_square_strip.jpg").exists()
    assert "covers" not in p["extra"]["versions"][-1]


def test_formats_plan_for_quick_lists_the_other_two():
    p = _variant(_quick_project("youtube")["id"], 1, "shorts")
    plan = pipeline.formats_plan(p)
    assert plan["engine"] == "classic" and plan["format"] == "youtube" and plan["base"] == 1
    assert [(f["format"], f["label"]) for f in plan["formats"]] == [("shorts", "9:16"), ("square", "1:1")]
    assert plan["formats"][0]["version"]["current"] is True and plan["formats"][1]["version"] is None


def test_formats_plan_for_motion_counts_the_scenes_that_need_claude(motion_project):
    p = db.create_project({"topic": "Sleep", "format": "shorts", "engine": "motion"})
    root = motion.project_root(p["id"])
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(motion_project, root)
    (VIDEOS_DIR / f"{p['id']}_v1.mp4").write_bytes(b"x")
    db.update_project(p["id"], status="ready", version=1, timeline={"engine": "motion", "format": "shorts", "scenes": []},
                      extra={"versions": [{"version": 1, "file": f"{p['id']}_v1.mp4"}], "history": [], "reviews": {}})
    plan = pipeline.formats_plan(db.get_project(p["id"]))
    by = {f["format"]: f for f in plan["formats"]}
    assert plan["engine"] == "motion" and by["youtube"]["scenes"] == 2
    assert [r["n"] for r in by["youtube"]["relayout"]] == [1, 2] and by["square"]["relayout"] == []


def test_api_plans_and_starts_formats(monkeypatch):
    client = TestClient(main.app)
    p = _quick_project()
    started = []

    async def fake(pid, fmts, relayout=False):
        started.append((pid, fmts, relayout))
    monkeypatch.setattr(pipeline, "make_formats", fake)
    r = client.get(f"/api/projects/{p['id']}/formats")
    assert r.status_code == 200 and [f["format"] for f in r.json()["formats"]] == ["youtube", "square"]
    assert client.post(f"/api/projects/{p['id']}/formats", json={"formats": ["shorts"]}).status_code == 400
    assert client.post(f"/api/projects/{p['id']}/formats", json={"formats": []}).status_code == 422
    r = client.post(f"/api/projects/{p['id']}/formats", json={"formats": ["square", "youtube", "nope"]})
    assert r.status_code == 200
    asyncio.run(asyncio.sleep(0))
    assert db.get_project(p["id"])["status"] == "queued"
    db.update_project(p["id"], status="rendering")
    assert client.post(f"/api/projects/{p['id']}/formats", json={"formats": ["square"]}).status_code == 409
    assert client.post(f"/api/projects/{p['id']}/layers?format=square").status_code == 409


def test_layers_and_covers_of_a_format_need_that_format():
    client = TestClient(main.app)
    p = _quick_project()
    assert client.post(f"/api/projects/{p['id']}/layers?format=youtube").status_code == 404
    assert client.post(f"/api/projects/{p['id']}/covers", json={"version": 1, "format": "youtube"}).status_code == 404


def test_make_formats_saves_each_format_and_reports_failures(monkeypatch):
    p = _quick_project()

    async def quick(pid, fmt, base, relayout, baseline, report):
        if fmt == "square":
            raise RuntimeError("no disk space")
        report(50, "Rendering")
        out = VIDEOS_DIR / f"{pid}_v{base['version']}_{fmt}.mp4"
        out.write_bytes(b"z")
        pipeline._save_variant(pid, out, base, fmt, {})
    monkeypatch.setattr(pipeline, "_quick_format", quick)
    asyncio.run(pipeline.make_formats(p["id"], ["square", "youtube", "shorts"]))
    p = db.get_project(p["id"])
    assert [v.get("format") for v in p["extra"]["versions"]] == [None, "youtube"]
    assert p["status"] == "ready" and "1:1" in p["error"] and "no disk space" in p["error"]
    assert pipeline.FORMAT_JOBS.get(p["id"]) is None and pipeline.STAGES.get(p["id"]) is None


@pytest.mark.parametrize("fmt", ["shorts", "youtube", "square"])
def test_sizes_match_the_quick_renderer(fmt):
    assert formats.SIZES[fmt] == render.SIZES[fmt]
