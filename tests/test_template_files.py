"""Sharing templates: the `.autoclip-template` file (export → import round trip), the safety checks on import (paths,
links, file types, sizes, zip bombs, versions) and the gallery bundled in examples/templates."""
import asyncio
import io
import json
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import __version__, main, sheets, template_files, templates
from test_sheets import png, tpl  # noqa: F401  (the template fixture)


def _export(t, **kw) -> bytes:
    root = templates.project(t["id"])
    (root / ".claude" / "skills").mkdir(parents=True)
    (root / "BRIEF.md").write_text("private brief")
    (root / "source").mkdir()
    (root / "source" / "notes.md").write_text("private notes")
    (root / "renders").mkdir()
    (root / "renders" / "video.mp4").write_bytes(b"x")
    (root / "assets" / "tool.exe").write_bytes(b"MZ")
    templates.cover(t["id"]).write_bytes(png(90, 160, fmt="JPEG"))
    return asyncio.run(template_files.export(t["id"], **kw)).read_bytes()


def test_export_writes_manifest_template_project_and_preview(tpl):
    data = _export(tpl, licence="CC BY 4.0", credit="Thi", url="https://example.com")
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    assert {"manifest.json", "template.json", "preview.jpg", "project/index.html", "project/STORYBOARD.md",
            "project/assets/pic.png", "project/compositions/frames/frame-2.html"} <= names
    assert not any(n.startswith(("project/.claude", "project/source", "project/renders")) or n.endswith(("BRIEF.md", ".exe"))
                   for n in names)
    m = json.loads(z.read("manifest.json"))
    assert m["format"] == "autoclip-template" and m["format_version"] == 1 and m["autoclip_version"] == __version__
    assert (m["licence"], m["credit"], m["url"], m["scenes"]) == ("CC BY 4.0", "Thi", "https://example.com", 2)
    t = json.loads(z.read("template.json"))
    assert "id" not in t and "brand_id" not in t and t["music"] == "none"
    assert [c["to"] for c in t["columns"]] == [c["to"] for c in sheets.default_columns(tpl)]
    assert templates.get(tpl["id"])["share"]["credit"] == "Thi"


def test_import_round_trip(tpl):
    data = _export(tpl, licence="CC0 1.0")
    t = template_files.import_bytes(data)
    try:
        assert t["id"] != tpl["id"] and t["status"] == "ready" and t["source"] is None
        assert [(s["id"], s["kind"], [sl["index"] for sl in s["slots"]]) for s in t["scenes"]] == \
            [(s["id"], s["kind"], [sl["index"] for sl in s["slots"]]) for s in tpl["scenes"]]
        assert t["columns"] == sheets.default_columns(tpl) and t["imported"]["licence"] == "CC0 1.0"
        assert templates.get(t["id"]) == t
        d = templates._dir(t["id"])
        assert (d / "cover.jpg").exists() and (d / "project" / "assets" / "pic.png").exists()
        assert not (d / "template.json.tmp").exists() and not (d / "manifest.json").exists()
        assert not list(templates.TEMPLATES_DIR.glob(".import-*"))
    finally:
        templates.delete(t["id"])


def _zip(entries: dict, manifest=None, template=None, project=True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest or {"format": "autoclip-template", "format_version": 1}))
        z.writestr("template.json", json.dumps(template or {"scenes": []}))
        if project:
            z.writestr("project/index.html", "<html></html>")
            z.writestr("project/STORYBOARD.md", "# x")
        for name, value in entries.items():
            if isinstance(value, zipfile.ZipInfo):
                z.writestr(value, b"target")
            else:
                z.writestr(name, value)
    return buf.getvalue()


def _link(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.external_attr = 0o120777 << 16
    return info


@pytest.mark.parametrize("entries,err", [
    ({"project/../../evil.html": "x"}, "unsafe path"),
    ({"/etc/evil.html": "x"}, "unsafe path"),
    ({"project\\..\\evil.html": "x"}, "unsafe path"),
    ({"C:/evil.html": "x"}, "unsafe path"),
    ({"project/a/./b.html": "x"}, "unsafe path"),
    ({"project/assets/link.png": _link("project/assets/link.png")}, "link"),
    ({"run.sh": "x"}, "Unexpected file"),
    ({"project/hack.py": "x"}, "type of file"),
    ({"project/assets/tool.exe": "MZ"}, "type of file"),
    ({"project/assets/zeros.json": "0" * (3 * 1024 * 1024)}, "zip bomb"),
])
def test_import_refuses_unsafe_files(entries, err):
    with pytest.raises(ValueError, match=err):
        template_files.import_bytes(_zip(entries))
    assert not list(templates.TEMPLATES_DIR.glob(".import-*"))


def test_import_refuses_what_isnt_a_template(monkeypatch):
    with pytest.raises(ValueError, match="isn't an AutoClip template"):
        template_files.import_bytes(b"not a zip")
    with pytest.raises(ValueError, match="project/index.html is missing"):
        template_files.import_bytes(_zip({}, project=False))
    with pytest.raises(ValueError, match="newer AutoClip"):
        template_files.import_bytes(_zip({}, manifest={"format": "autoclip-template", "format_version": 2}))
    with pytest.raises(ValueError, match="isn't an AutoClip template"):
        template_files.import_bytes(_zip({}, manifest={"format": "something-else", "format_version": 1}))
    monkeypatch.setattr(template_files, "MAX_FILE", 100)
    with pytest.raises(ValueError, match="too big"):
        template_files.import_bytes(_zip({}))


def test_import_limits_the_unpacked_size_and_file_count(monkeypatch):
    monkeypatch.setattr(template_files, "MAX_TOTAL", 1000)
    with pytest.raises(ValueError, match="too big once unpacked"):
        template_files.import_bytes(_zip({"project/a.txt": "x" * 2000}))
    monkeypatch.setattr(template_files, "MAX_ENTRIES", 5)
    with pytest.raises(ValueError, match="holds"):
        template_files.import_bytes(_zip({f"project/{i}.txt": "x" for i in range(6)}))


def test_unpacking_stops_when_a_file_is_bigger_than_its_header_says(tmp_path):
    data = _zip({"project/a.txt": "x" * 5000})
    z = zipfile.ZipFile(io.BytesIO(data))
    files = template_files.check_zip(z)
    for info in files:
        if info.filename == "project/a.txt":
            info.file_size = 10  # a lying header
    with pytest.raises(ValueError, match="damaged|more than it says"):
        template_files._unpack(z, files, tmp_path / "out")


def test_import_refuses_a_template_that_doesnt_match_its_project(tpl):
    z = zipfile.ZipFile(io.BytesIO(_export(tpl)))
    t = json.loads(z.read("template.json"))
    t["scenes"][1]["slots"][0]["index"] = 40
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for info in z.infolist():
            out.writestr(info, json.dumps(t) if info.filename == "template.json" else z.read(info))
    with pytest.raises(ValueError, match="text its project doesn't have"):
        template_files.import_bytes(buf.getvalue())
    assert not list(templates.TEMPLATES_DIR.glob(".import-*"))


def test_gallery_lists_the_bundled_template_and_uses_it():
    listed = {g["id"]: g for g in template_files.gallery()}
    g = listed["planet-facts"]
    assert g["name"] == "Planet facts" and g["poster"] and g["scenes"] == 3 and g["licence"] == "CC BY 4.0"
    assert "Picture" in g["columns"] and g["template_id"] is None
    t = template_files.use("planet-facts")
    try:
        assert t["imported"]["gallery"] == "planet-facts" and t["status"] == "ready"
        assert {x["id"]: x for x in template_files.gallery()}["planet-facts"]["template_id"] == t["id"]
        assert templates.preview(t["id"]).exists() and templates.cover(t["id"]).exists()
    finally:
        templates.delete(t["id"])
    for bad in ("../planet-facts", "nope", "Planet-Facts"):
        with pytest.raises(ValueError):
            template_files.use(bad)


def test_api_export_import_and_gallery(tpl):
    client = TestClient(main.app)
    r = client.get(f"/api/templates/{tpl['id']}/export", params={"licence": "MIT", "credit": "Me"})
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('sleep-tips.autoclip-template"')
    t = client.post("/api/templates/import", files={"file": ("x.autoclip-template", r.content, "application/zip")}).json()
    try:
        assert t["imported"]["credit"] == "Me" and t["has_video"] is False and t["columns"]
        assert client.get(f"/api/templates/{t['id']}/preview.mp4").status_code == 404
    finally:
        templates.delete(t["id"])
    bad = client.post("/api/templates/import", files={"file": ("x.autoclip-template", b"nope", "application/zip")})
    assert bad.status_code == 400
    assert any(g["id"] == "planet-facts" for g in client.get("/api/gallery").json())
    assert client.get("/api/gallery/planet-facts/poster.jpg").status_code == 200
    assert client.get("/api/gallery/..%2Fx/poster.jpg").status_code == 404
    assert client.post("/api/gallery/nope/use").status_code == 404


def test_slug():
    assert template_files.slug("Món ngon · 3 bước") == "mon-ngon-3-buoc"
    assert template_files.slug("***") == "template"
