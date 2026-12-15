"""Sheets of episodes: reading pasted cells and CSV files, matching columns by name, checking rows (texts, numbers,
narration, images from uploads and links), what a row puts into an episode, and the API (with a fake pipeline)."""
import asyncio
import io
import json
import shutil
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import claude, db, design, main, pipeline, render, settings, sheets, templates
from conftest import FIXTURES

IMG_TAG = '<img class="frame-2-pic" src="assets/pic.png" alt="">'
IMG_CSS = ".frame-2-pic { position: absolute; left: 90px; top: 1100px; width: 400px; height: 300px; }"


def png(w=500, h=400, color=(200, 80, 40), fmt="PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, fmt)
    return buf.getvalue()


@pytest.fixture
def tpl() -> dict:
    """A ready template made from the test fixture project: scene 1 fixed, scene 2 with three text slots, a picture
    that is also in scene 1, and a narration; scene 3 is not there (the fixture has two scenes)."""
    tid = uuid.uuid4().hex[:12]
    d = templates.TEMPLATES_DIR / tid
    shutil.copytree(FIXTURES / "motion", d / "project")
    root = d / "project"
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "pic.png").write_bytes(png(800, 600))
    for n in (1, 2):
        f = root / "compositions" / "frames" / f"frame-{n}.html"
        src = f.read_text().replace("  </div>\n  <style>", f"    {IMG_TAG}\n  </div>\n  <style>", 1)
        f.write_text(src.replace("  </style>", f"    {IMG_CSS}\n  </style>", 1))
    t = {"id": tid, "name": "Sleep tips", "status": "ready", "error": None, "source": None, "created_at": 1.0,
         "format": "shorts", "language": "English", "voice": "", "voice_rate": 1.0, "brand_id": None, "music": "none",
         "sfx": False, "duration": 6.0, "example": "Sleep", "summary": "", "episode_prompt": "",
         "scenes": [{"id": "frame-1", "frame": 1, "src": "compositions/frames/frame-1.html", "kind": "fixed", "purpose": "hook",
                     "narration": "Sleep resets your brain.", "words": 4, "voice_s": 3.0, "slots": [], "media": []},
                    {"id": "frame-2", "frame": 2, "src": "compositions/frames/frame-2.html", "kind": "fill", "purpose": "a tip",
                     "narration": "Step one: clean up, and then rest well tonight.", "words": 9, "voice_s": 3.0,
                     "slots": [{"index": 0, "label": "Step", "original": "Step 1: clean up", "max_chars": 20, "case": "as-is"},
                               {"index": 1, "label": "Tên món", "original": "Waste is washed out", "max_chars": 24, "case": "as-is"},
                               {"index": 2, "label": "Price", "original": "12,500 đ", "max_chars": 12, "case": "as-is"}],
                     "media": [{"index": 0, "label": "Picture"}]}],
         "baseline": []}
    templates._save(t)
    yield t
    shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ reading a sheet

def test_tab_separated_cells_from_google_sheets():
    s = sheets.parse("Topic\tStep\tPrice\nRest\tStep 2: rest\t9.99\nWater\tStep 3: drink\t1,200\n")
    assert s == {"header": ["Topic", "Step", "Price"],
                 "rows": [["Rest", "Step 2: rest", "9.99"], ["Water", "Step 3: drink", "1,200"]]}


def test_quoted_cells_keep_tabs_quotes_and_line_breaks():
    text = 'Topic\tNote\n"Two\nlines"\t"He said ""hi""\tthere"\r\nNext\tplain\r\n'
    s = sheets.parse(text)
    assert s["rows"] == [["Two\nlines", 'He said "hi"\tthere'], ["Next", "plain"]]


def test_csv_with_commas_in_quotes_bom_and_vietnamese():
    text = '\ufeffTên món,Giá,Ghi chú\n"Phở bò, tái",45.000 đ,"Nước dùng ""đậm"""\nBún chả,40.000 đ,\n'
    s = sheets.parse(text)
    assert s["header"] == ["Tên món", "Giá", "Ghi chú"]
    assert s["rows"] == [["Phở bò, tái", "45.000 đ", 'Nước dùng "đậm"'], ["Bún chả", "40.000 đ", ""]]


def test_semicolon_csv_from_a_european_excel():
    assert sheets.parse("Name;Price\nTea;1,50\n")["rows"] == [["Tea", "1,50"]]


def test_empty_rows_go_ragged_rows_are_padded_and_names_are_unique():
    s = sheets.parse("A,,A\n\n1,2\n,,\n3,4,5,6\n")
    assert s["header"] == ["A", "Column 2", "A 2", "Column 4"]
    assert s["rows"] == [["1", "2", "", ""], ["3", "4", "5", "6"]]


@pytest.mark.parametrize("text,err", [("", "empty"), ("  \n ", "empty"), ("H\n" + "x\n" * 31, "at most 30"),
                                      ("\t".join(["c"] * 41), "41 columns"), ("H\n" + "x" * 4001, "longer than")])
def test_sheet_limits(text, err):
    with pytest.raises(ValueError, match=err):
        sheets.parse(text)


def test_a_single_column_list_is_a_list_of_topics():
    cols = [{"name": "Topic", "kind": "text", "to": "topic"}]
    plain = sheets.as_list(sheets.parse("Rest well\nDrink water\n"), cols)
    assert plain == {"header": ["Topic"], "rows": [["Rest well"], ["Drink water"]]}
    named = sheets.as_list(sheets.parse("topic\nRest well\n"), cols)
    assert named == {"header": ["topic"], "rows": [["Rest well"]]}


def test_names_match_without_accents_case_or_spaces():
    assert sheets.norm("Tên món") == sheets.norm("TEN_MON") == sheets.norm(" ten  mon ") == "tenmon"
    assert sheets.norm("Đường đi") == "duongdi"


# ------------------------------------------------------------------ columns and mapping

def test_default_columns_follow_the_templates_parts(tpl):
    cols = sheets.default_columns(tpl)
    assert [(c["name"], c["kind"], c["to"]) for c in cols] == [
        ("Topic", "text", "topic"), ("Step", "text", "text:frame-2:0"), ("Tên món", "text", "text:frame-2:1"),
        ("Price", "number", "text:frame-2:2"), ("Picture", "image", "media:frame-2:0"), ("Narration 2", "text", "narration:frame-2")]
    redraw = {**tpl, "scenes": [{**tpl["scenes"][1], "kind": "redraw"}]}
    assert ("Subject 2", "text", "subject:frame-2") in [(c["name"], c["kind"], c["to"]) for c in sheets.default_columns(redraw)]


def test_clean_columns_checks_names_and_targets(tpl):
    cols = sheets.clean_columns(tpl, [{"name": " Dish  name ", "kind": "number", "to": "text:frame-2:1"},
                                      {"name": "Photo", "kind": "text", "to": "media:frame-2:0", "everywhere": 1}])
    assert cols == [{"name": "Dish name", "kind": "number", "to": "text:frame-2:1"},
                    {"name": "Photo", "kind": "image", "to": "media:frame-2:0", "everywhere": True}]
    with pytest.raises(ValueError, match="Two columns"):
        sheets.clean_columns(tpl, [{"name": "A", "to": "topic"}, {"name": "a", "to": "text:frame-2:0"}])
    with pytest.raises(ValueError, match="same part"):
        sheets.clean_columns(tpl, [{"name": "A", "to": "topic"}, {"name": "B", "to": "topic"}])
    with pytest.raises(ValueError, match="doesn't have"):
        sheets.clean_columns(tpl, [{"name": "A", "to": "text:frame-1:0"}])


def test_mapping_by_name_containment_and_closeness(tpl):
    cols = sheets.default_columns(tpl)
    header = ["ten mon", "Step text", "Prices", "Narration 2", "Picture URL", "Other"]
    m = sheets.suggest_mapping(cols, header)
    assert m == {"Topic": "", "Step": "Step text", "Tên món": "ten mon", "Price": "Prices", "Picture": "Picture URL",
                 "Narration 2": "Narration 2"}
    kept = sheets.suggest_mapping(cols, header, {"Topic": "Other", "Step": "gone"})
    assert kept["Topic"] == "Other" and kept["Step"] == "Step text"


def test_number_detection():
    for v in ["42", "1,234.5", "6 779 km", "$3.50", "12%", "-4 °C", "45.000 đ"]:
        assert sheets.is_number(v), v
    for v in ["Mars", "two", "", "Step 1: clean up and rest"]:
        assert not sheets.is_number(v), v


# ------------------------------------------------------------------ checking rows

def _sheet(tpl, rows, header=("Topic", "Step", "Tên món", "Price", "Picture", "Narration 2")):
    cols = sheets.default_columns(tpl)
    return cols, sheets.suggest_mapping(cols, list(header)), list(header), rows


def test_a_good_row_has_no_problems(tpl):
    sheets.add_upload(tpl["id"], "rest.png", png(500, 400))
    cols, m, h, _ = _sheet(tpl, [])
    row = ["Rest", "Step 2: rest", "Lights off early", "9.99", "REST.PNG", "Step two: rest, and turn the lights off early."]
    assert sheets.check_row(tpl, cols, m, h, row, tpl["id"]) == []
    vals = sheets.values(tpl, cols, m, h, row, tpl["id"])
    assert vals["topic"] == vals["title"] == "Rest"
    assert vals["texts"] == {"frame-2": {"0": "Step 2: rest", "1": "Lights off early", "2": "9.99"}}
    assert vals["narration"] == {"frame-2": "Step two: rest, and turn the lights off early."}
    assert vals["media"]["frame-2"]["0"]["everywhere"] is True and vals["media"]["frame-2"]["0"]["file"].endswith(".png")
    assert not sheets.needs_claude(tpl, vals) and sheets.needs_claude(tpl, vals, "redraw") is False


def test_row_problems_missing_number_too_long_and_narration_length(tpl):
    cols, m, h, _ = _sheet(tpl, [])
    row = ["", "Step 2: rest and recover well", "", "cheap", "", "Too short."]
    found = {(p["column"], p["level"], p["message"]): p for p in sheets.check_row(tpl, cols, m, h, row, tpl["id"])}
    assert ("Tên món", "error", "Missing") in found
    assert ("Price", "error", "Not a number") in found
    long = found[("Step", "warn", "{n} characters; {max} fit")]
    assert long["vars"] == {"n": 29, "max": 20} and long["fit"] == "Step 2: rest and"
    assert ("Narration 2", "warn", "{n} words; about {m} fit the scene") in found
    assert not any(p[0] in ("Topic", "Picture") for p in found)  # optional columns may stay empty


def test_a_row_without_narration_needs_claude_and_the_topic_falls_back(tpl):
    cols, m, h, _ = _sheet(tpl, [])
    vals = sheets.values(tpl, cols, m, h, ["", "Step 2: rest", "Lights off", "9", "", ""], tpl["id"])
    assert vals["topic"] == "Step 2: rest" and "title" not in vals and sheets.needs_claude(tpl, vals)


def test_sheet_problems_name_missing_columns(tpl):
    cols = sheets.default_columns(tpl)
    probs = sheets.sheet_problems(tpl, cols, {"Step": "Gone", "Price": "Price"}, ["Price"])
    assert probs == [{"column": "Step", "level": "error", "message": "The sheet has no column “{name}”", "vars": {"name": "Gone"}}]
    assert sheets.sheet_problems(tpl, cols, {}, ["Other"])[0]["message"].startswith("Pick at least the column")


def test_a_list_of_topics_is_a_sheet_claude_fills_in(tpl):
    """One line per episode still works in the sheet: the topic only; the texts and narration left out are Claude's."""
    cols = sheets.default_columns(tpl)
    sheet = sheets.as_list(sheets.parse("Rest well\nDrink water\n"), cols)
    m = sheets.suggest_mapping(cols, sheet["header"])
    assert m["Topic"] == "Topic" and sheets.sheet_problems(tpl, cols, m, sheet["header"]) == []
    vals = sheets.values(tpl, cols, m, sheet["header"], sheet["rows"][1], tpl["id"])
    assert vals["topic"] == "Drink water" and sheets.check_row(tpl, cols, m, sheet["header"], sheet["rows"][1], tpl["id"]) == []
    assert sheets.needs_claude(tpl, vals)
    some = {**vals, "narration": {"frame-2": "Step two."}, "texts": {"frame-2": {"0": "a", "1": "b"}}}
    assert sheets.needs_claude(tpl, some)  # slot 2 is still Claude's
    some["texts"]["frame-2"]["2"] = "9"
    assert not sheets.needs_claude(tpl, some)


# ------------------------------------------------------------------ images

def test_uploaded_images_are_checked_and_found_by_name(tpl):
    got = sheets.add_upload(tpl["id"], "Dish 1.JPG", png(900, 700, fmt="JPEG"))
    assert got["name"] == "Dish 1.JPG" and got["file"].endswith(".jpg") and (got["width"], got["height"]) == (900, 700)
    assert sheets.image(tpl["id"], "dish 1.jpg")["file"] == got["file"]
    assert sheets.image(tpl["id"], "C:\\photos\\Dish 1.jpg")["file"] == got["file"]
    with pytest.raises(sheets.CellError, match="upload it"):
        sheets.image(tpl["id"], "missing.png")
    with pytest.raises(sheets.CellError, match="PNG, JPEG"):
        sheets.add_upload(tpl["id"], "notes.png", b"not an image at all")
    with pytest.raises(sheets.CellError, match="http"):
        sheets.image(tpl["id"], "ftp://example.com/a.png")


def test_too_large_and_too_small_images(tpl, monkeypatch):
    monkeypatch.setattr(sheets, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(sheets.CellError) as e:
        sheets.add_upload(tpl["id"], "big.png", png(50, 50))
    assert e.value.key.startswith("The image is too large") and e.value.vars == {"w": "50", "h": "50"}
    monkeypatch.undo()
    sheets.add_upload(tpl["id"], "tiny.png", png(100, 80))
    assert sheets.place_size(tpl, tpl["scenes"][1], 0) == (400, 300)  # from the frame's CSS rule
    cols, m, h, _ = _sheet(tpl, [])
    found = sheets.check_row(tpl, cols, m, h, ["", "a", "b", "1", "tiny.png", ""], tpl["id"])
    assert [p["vars"] for p in found if p["column"] == "Picture"] == [{"w": 100, "h": 80, "W": 400, "H": 300}]


def test_image_links_are_downloaded_once_when_checking(tpl, monkeypatch):
    calls = []

    def fake(url):
        calls.append(url)
        return png(640, 480)
    monkeypatch.setattr(sheets, "download", fake)
    url = "https://example.com/photos/rest.png"
    cols, m, h, _ = _sheet(tpl, [])
    row = ["", "a", "b", "1", url, ""]
    assert [p["level"] for p in sheets.check_row(tpl, cols, m, h, row, tpl["id"])] == ["info"]  # not fetched yet
    assert sheets.check_row(tpl, cols, m, h, row, tpl["id"], fetch=True) == []
    assert sheets.check_row(tpl, cols, m, h, row, tpl["id"], fetch=True) == []
    assert calls == [url]
    assert sheets.image_path(tpl["id"], sheets.image(tpl["id"], url)["file"]).exists()


def test_links_to_this_computer_or_the_local_network_are_refused():
    assert not sheets._public_host("127.0.0.1") and not sheets._public_host("localhost")
    assert not sheets._public_host("192.168.1.10") and not sheets._public_host("169.254.169.254")
    for url in ["http://127.0.0.1:8000/api/settings", "http://localhost/x.png", "file:///etc/passwd", "http:///x"]:
        with pytest.raises(sheets.CellError):
            sheets.download(url)


def test_image_file_names_are_checked():
    with pytest.raises(ValueError):
        sheets.image_path("0123456789ab", "../../template.json")


# ------------------------------------------------------------------ into the episode

def test_from_row_and_with_given_keep_the_sheet_word_for_word(tpl):
    given = {"topic": "Rest", "texts": {"frame-2": {"0": "Step 2: rest"}}, "media": {},
             "narration": {"frame-2": "Step two: rest."}, "subject": {}}
    assert templates.from_row(tpl, given) == {"title": "Rest", "scenes": [
        {"id": "frame-2", "narration": "Step two: rest.", "texts": {"0": "Step 2: rest"}}]}
    claude_wrote = {"title": "T", "scenes": [{"id": "frame-2", "narration": "Other words.", "texts": {"0": "X", "1": "Y"}}]}
    out = templates.with_given(tpl, claude_wrote, given)
    assert out["title"] == "T" and templates.with_given(tpl, claude_wrote, {**given, "title": "Rest"})["title"] == "Rest"
    assert out["scenes"] == [{"id": "frame-2", "narration": "Step two: rest.", "texts": {"0": "Step 2: rest", "1": "Y"}}]


def test_claude_is_told_what_the_sheet_gives(tpl, monkeypatch):
    prompts = []

    async def fake(prompt, system, **kw):
        prompts.append(prompt)
        return {"title": "Rest", "scenes": [{"id": "frame-2", "narration": "one two three four five six seven eight nine",
                                             "texts": {"0": "changed", "1": "Lights off", "2": "9"}}]}
    monkeypatch.setattr(claude, "ask_json", fake)
    given = {"topic": "Rest", "texts": {"frame-2": {"0": "Step 2: rest"}}, "media": {}, "narration": {}, "subject": {}}
    data = asyncio.run(templates.write_episode(tpl, "Rest", "p1", given=given))
    assert len(prompts) == 1 and 'slot 0 (Step): given, keep exactly: "Step 2: rest"' in prompts[0]
    assert "narration was (9 words)" in prompts[0]
    assert data["scenes"][0]["texts"]["0"] == "Step 2: rest"


def test_place_puts_texts_and_the_picture_everywhere_without_undo(tpl, tmp_path):
    root = tmp_path / "ep"
    shutil.copytree(templates.project(tpl["id"]), root)
    img = sheets.add_upload(tpl["id"], "rest.png", png(500, 400, (10, 200, 90)))
    data = {"scenes": [{"id": "frame-2", "texts": {"0": "Step 2: rest", "1": "Lights off early tonight please", "2": "9"}}],
            "media": {"frame-2": {"0": {"file": img["file"], "everywhere": True}}}}
    templates.place(root, tpl, data, sheets.images_dir(tpl["id"]))
    s = {x["id"]: x for x in design.scenes(root)}
    assert s["frame-2"]["texts"][:3] == ["Step 2: rest", "Lights off early tonight", "9"]  # fitted to 24 characters
    assert [m["src"] for m in s["frame-1"]["media"]] == [m["src"] for m in s["frame-2"]["media"]] == [f"assets/edits/{img['file'][:12]}.png"]
    assert not (root / ".autoclip").exists()


def test_the_check_carries_the_templates_findings_to_the_new_texts(tpl):
    t = {**tpl, "baseline": [{"key": "layout:canvas_overflow:Step 1: clean up"}]}
    report = {"layout": {"findings": [{"code": "canvas_overflow", "severity": "info", "text": "Step 2: rest", "time": 3.1},
                                      {"code": "content_overlap", "severity": "error", "text": "9", "time": 4.0}]}}
    data = {"scenes": [{"id": "frame-2", "texts": {"0": "Step 2: rest", "2": "9"}}]}
    assert [i["message"] for i in templates.check_issues(t, report, data)] == ["Two texts overlap"]
    assert len(templates.check_issues(t, report)) == 2


# ------------------------------------------------------------------ the API

@pytest.fixture
def api(monkeypatch):
    started = []
    monkeypatch.setattr(pipeline, "start", lambda pid: started.append(pid))
    monkeypatch.setattr(settings, "get", lambda section: {"source": ""} if section == "claude" else {})
    return TestClient(main.app), started


def test_api_paste_map_check_and_make(tpl, api):
    client, started = api
    tid = tpl["id"]
    r = client.post(f"/api/templates/{tid}/sheet/images", files=[("files", ("rest.png", png(), "image/png"))])
    assert r.status_code == 200 and r.json()["added"][0]["name"] == "rest.png"
    text = ("Topic\tStep\tTên món\tPrice\tPicture\tNarration 2\n"
            "Rest\tStep 2: rest\tLights off\t9\trest.png\tStep two: rest, and turn the lights off early.\n"
            "Water\tStep 3: drink\tA glass first\t1\t\tStep three: drink a glass of water when you wake up.\n")
    v = client.post(f"/api/templates/{tid}/sheet/parse", data={"text": text}).json()
    assert v["mapping"]["Tên món"] == "Tên món" and v["problems"] == [] and v["checks"] == [[], []]
    assert v["claude"] == [False, False] and list(v["images"]) == ["rest.png"]
    made = client.post(f"/api/templates/{tid}/sheet/make", json={"rows": []}).json()["made"]
    assert set(made) == {"0", "1"} and started == [made["0"]["id"], made["1"]["id"]]
    p = db.get_project(made["0"]["id"])
    assert p["request"]["row"]["texts"]["frame-2"]["0"] == "Step 2: rest" and p["request"]["sheet_row"] == 0
    assert p["request"]["template_id"] == tid and p["request"]["topic"] == "Rest"
    f = p["request"]["row"]["media"]["frame-2"]["0"]["file"]
    assert (render.project_dir(p["id"]) / "sheet" / f).exists()
    # a row made again is the same video, with the new cells
    db.update_project(p["id"], status="ready")
    rows = v["rows"]
    rows[0][1] = "Step 2: sleep"
    client.put(f"/api/templates/{tid}/sheet", json={"rows": rows})
    again = client.post(f"/api/templates/{tid}/sheet/make", json={"rows": [0]}).json()["made"]
    assert again["0"]["id"] == p["id"] and db.get_project(p["id"])["request"]["row"]["texts"]["frame-2"]["0"] == "Step 2: sleep"
    db.update_project(p["id"], status="rendering")
    assert client.post(f"/api/templates/{tid}/sheet/make", json={"rows": [0]}).status_code == 409


def test_api_refuses_rows_with_errors_and_asks_for_claude_only_when_needed(tpl, api):
    client, started = api
    tid = tpl["id"]
    client.post(f"/api/templates/{tid}/sheet/parse", data={"text": "Step,Tên món,Price\nStep 2,Rest,abc\n"})
    r = client.post(f"/api/templates/{tid}/sheet/make", json={})
    assert r.status_code == 400 and r.json()["detail"] == "Row 1, Price: Not a number"
    client.post(f"/api/templates/{tid}/sheet/parse", data={"text": "Step,Tên món,Price\nStep 2,Rest,4\n"})
    r = client.post(f"/api/templates/{tid}/sheet/make", json={})
    assert r.status_code == 400 and "Connect Claude" in r.json()["detail"] and started == []


def test_api_csv_upload_and_columns(tpl, api):
    client, _ = api
    tid = tpl["id"]
    csv_bytes = "\ufeffDish,Step,Price\nPhở,Step 2,45\n".encode("utf-8")
    v = client.post(f"/api/templates/{tid}/sheet/parse", files={"file": ("menu.csv", csv_bytes, "text/csv")}).json()
    assert v["header"] == ["Dish", "Step", "Price"] and v["rows"] == [["Phở", "Step 2", "45"]]
    cols = v["columns"]
    cols[2]["name"] = "Dish"
    v = client.put(f"/api/templates/{tid}/columns", json={"columns": cols}).json()
    assert v["mapping"]["Dish"] == "Dish" and v["mapping"]["Step"] == "Step"
    assert json.loads((templates._dir(tid) / "template.json").read_text())["columns"][2]["name"] == "Dish"
    bad = client.put(f"/api/templates/{tid}/columns", json={"columns": [{"name": "X", "to": "text:frame-9:0"}]})
    assert bad.status_code == 400


def test_the_example_sheet_fits_the_gallery_template(api):
    """examples/planets.csv and its pictures make five complete episodes of the bundled Planet facts template."""
    from app import template_files
    client, started = api
    t = template_files.use("planet-facts")
    try:
        examples = template_files.GALLERY_DIR.parent
        files = [("files", (f.name, f.read_bytes(), "image/jpeg")) for f in sorted((examples / "planets").glob("*.jpg"))]
        client.post(f"/api/templates/{t['id']}/sheet/images", files=files)
        v = client.post(f"/api/templates/{t['id']}/sheet/parse",
                        files={"file": ("planets.csv", (examples / "planets.csv").read_bytes(), "text/csv")}).json()
        assert len(v["rows"]) == 5 and v["problems"] == [] and v["checks"] == [[]] * 5 and v["claude"] == [False] * 5
        assert all(v["mapping"][c["name"]] == c["name"] for c in v["columns"])
        made = client.post(f"/api/templates/{t['id']}/sheet/make", json={}).json()["made"]
        assert len(made) == 5 and len(started) == 5
    finally:
        templates.delete(t["id"])


def test_a_complete_row_is_made_without_claude(tpl, monkeypatch, tmp_path):
    """The pipeline builds a sheet row straight from its cells: no Claude call, its images handed to the build."""
    from app import motion

    async def no_claude(*a, **kw):
        raise AssertionError("Claude was called")
    built = {}

    async def fake_build(t, pid, data, req, brand, report, images=None):
        built.update(data=data, images=images)
        return tmp_path

    async def fake_render(pid, req, out, report, low=3, root=None):
        out.write_bytes(b"mp4")
        return {"engine": "motion", "scenes": []}

    async def fake_check(root):
        return {}

    async def fake_thumb(video):
        return video
    monkeypatch.setattr(claude, "ask_json", no_claude)
    monkeypatch.setattr(templates, "build", fake_build)
    monkeypatch.setattr(motion, "render_edits", fake_render)
    monkeypatch.setattr(motion, "check", fake_check)
    monkeypatch.setattr(render, "thumbnail", fake_thumb)
    row = {"topic": "Rest", "texts": {"frame-2": {"0": "Step 2: rest", "1": "Lights off", "2": "9"}},
           "narration": {"frame-2": "Step two: rest."}, "media": {"frame-2": {"0": {"file": "0123456789abcdef.png", "everywhere": True}}}, "subject": {}}
    p = db.create_project({"topic": "Rest", "engine": "motion", "template_id": tpl["id"], "template_mode": "fill",
                           "format": "shorts", "language": "English", "row": row, "sheet_row": 2, "duration": 6}, None)
    asyncio.run(pipeline.make_episode(p["id"]))
    done = db.get_project(p["id"])
    assert done["status"] == "ready" and done["script"]["title"] == "Rest" and done["version"] == 1
    assert built["data"]["scenes"] == [{"id": "frame-2", "narration": "Step two: rest.", "texts": row["texts"]["frame-2"]}]
    assert built["data"]["media"] == row["media"] and built["images"] == render.project_dir(p["id"]) / "sheet"


def test_minor_findings_in_a_transition_the_template_also_had_are_not_new(tpl, tmp_path):
    root = tmp_path / "ep"
    shutil.copytree(templates.project(tpl["id"]), root)
    t = {**tpl, "baseline": [{"key": "layout:text_occluded:It", "severity": "info", "time": 3.2}]}  # cut at 3.0
    report = {"layout": {"findings": [
        {"code": "text_occluded", "severity": "info", "text": "Rest", "time": 3.3},       # the same transition
        {"code": "text_occluded", "severity": "info", "text": "Later", "time": 5.0},      # not in a transition
        {"code": "content_overlap", "severity": "error", "text": "9", "time": 3.1}]}}    # not minor
    assert [i["text"] for i in templates.check_issues(t, report, None, root)] == ["Later", "9"]
    fixed = {"layout": {"findings": [{"code": "text_occluded", "severity": "info", "text": "Every night", "time": 1.4}]}}
    assert templates.check_issues(t, fixed, None, root) == []  # scene 1 is Fixed: its text didn't change
    assert len(templates.check_issues(t, report)) == 3
