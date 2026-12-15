"""The bundled catalog loads: video types (playbooks), visual styles and GSAP skills, as the composer lists them."""
from app import gsap, playbooks, styles


def test_playbooks_load_with_their_fields():
    items = playbooks.list_all()
    assert len(items) >= 11
    ids = [p["id"] for p in items]
    assert len(ids) == len(set(ids))
    assert all(p["id"].split(":")[0] in ("autoclip", "framejam") and p["name"] for p in items)
    assert {"AutoClip", "FrameJam"} == {p["source"] for p in items}


def test_playbook_lookup_and_script_notes():
    first = playbooks.list_all()[0]
    assert playbooks.get(first["id"]) == first
    assert playbooks.get("autoclip:nope") is None and playbooks.get(None) is None
    notes = playbooks.script_notes(first["id"])
    assert notes.startswith(f"Video type: {first['name']}") and len(notes) <= 4000
    assert playbooks.script_notes(None) == ""


def test_playbook_brief_copies_the_recipe_into_the_project(tmp_path):
    pid = next(p["id"] for p in playbooks.list_all() if p["source"] == "FrameJam")
    lines = playbooks.brief_lines(pid, tmp_path)
    assert (tmp_path / "playbook" / "SKILL.md").exists() and not (tmp_path / "playbook" / "poster.jpg").exists()
    assert any("playbook/SKILL.md" in line for line in lines)


def test_framejam_styles_load():
    items = [s for s in styles.list_all() if s["source"] == "FrameJam"]
    assert len(items) >= 30
    assert all(s["id"].startswith("framejam:") and s["name"] for s in items)
    assert all(c.startswith("#") for s in items for c in s["palette"])
    assert styles.get(items[0]["id"])["name"] == items[0]["name"]


def test_gsap_skills_are_bundled():
    assert all((gsap.SKILLS_SRC / n / "SKILL.md").exists() for n in gsap.SKILLS)
