"""Our own drawing reader (adapted from pid-to-kg): render a PDF for Claude, import its page files."""

import json
import shutil
from pathlib import Path

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


def classes(root):
    return sorted((i.get("tag") or "", i["class"]) for s in Plant.load(root).sheets.values() for i in s["items"])


def fresh_plant(tmp_path, name):
    root = tmp_path / name
    main(["init", "Demo", "--root", str(root)])
    return root


def test_import_pages_needs_no_graph_and_reads_inline_routes(tmp_path, capsys):
    with_graph = fresh_plant(tmp_path, "a")
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    drawing = tmp_path / "mini.pdf"
    drawing.write_bytes(b"%PDF-1.4 fake")
    main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(with_graph)])

    (work / "kg/graph.json").unlink()
    page = json.loads((work / "extract/page_01.json").read_text())
    page["lines"][0]["route"] = [[0.25, 0.6], [0.4, 0.6]]
    (work / "extract/page_01.json").write_text(json.dumps(page))
    no_graph = fresh_plant(tmp_path, "b")
    assert main(["import-pages", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(no_graph)]) == 0
    plant = Plant.load(no_graph)
    assert validate(plant) == []
    assert classes(no_graph) == classes(with_graph)  # our class map gives what pid-to-kg's graph gave
    assert any(ln.get("route") == [[0.25, 0.6], [0.4, 0.6]] for s in plant.sheets.values() for ln in s["lines"])


def test_bad_page_file_is_explained_and_nothing_written(tmp_path, capsys):
    root = fresh_plant(tmp_path, "c")
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    page = json.loads((work / "extract/page_01.json").read_text())
    page["lines"][0]["flow_direction"] = "sideways"
    (work / "extract/page_01.json").write_text(json.dumps(page))
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.4")
    before = (root / "plant.yaml").read_text()
    capsys.readouterr()
    assert (
        main(["import-pages", str(work), "--unit", "u", "--drawing", str(tmp_path / "x.pdf"), "--root", str(root)]) == 1
    )
    out = capsys.readouterr().out
    assert "page_01" in out and "flow_direction" in out and "Traceback" not in out
    assert (root / "plant.yaml").read_text() == before


def test_read_commands_render_a_pdf_for_claude(tmp_path, capsys):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1600, 1100), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([200, 300, 500, 700], outline="black", width=6)
    d.line([500, 500, 1300, 500], fill="black", width=6)
    pdf = tmp_path / "sheet.pdf"
    img.save(pdf, "PDF", resolution=100)
    work = tmp_path / "work"
    assert main(["read", "probe", str(pdf), "--work", str(work), "--plant-name", "Demo"]) == 0
    assert (work / "manifest.json").exists()
    assert main(["read", "render", str(work)]) == 0
    assert list((work / "pages").glob("page_01/overview*.png"))
