"""Confirming items read from a drawing: the engineer's name and the time are recorded, and Check stops listing them."""

import json

import pytest
import yaml

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from tests.conftest import minimal_sheet, write_plant


def read_from_scan(sheet):
    for i in sheet["items"]:
        i["provenance"] = {"source": "claude-vision", "confidence": 0.8}
    return sheet


@pytest.fixture
def root(tmp_path):
    a = read_from_scan(minimal_sheet("PID-100"))
    b = read_from_scan(minimal_sheet("PID-200", base=100))
    return write_plant(tmp_path / "plant", {"units/u/a.plant.yaml": a, "units/u/b.plant.yaml": b})


def unconfirmed(root, capsys):
    capsys.readouterr()
    main(["check", "--root", str(root), "--json"])
    return {p["name"] for p in json.loads(capsys.readouterr().out)["problems"] if p["rule"] == "unconfirmed"}


def prov(root, drawing, tag):
    sheet = next(s for s in Plant.load(root).sheets.values() if s["sheet"]["drawing_number"] == drawing)
    return next(i for i in sheet["items"] if i.get("tag") == tag)["provenance"]


def test_confirm_records_who_and_when_and_clears_unconfirmed(root, capsys):
    assert "XV-117" in unconfirmed(root, capsys)
    assert main(["change", "confirm", "PID-100:XV-117", "--by", "J. Kim", "--root", str(root)]) == 0
    p = prov(root, "PID-100", "XV-117")
    assert p["review"] == "confirmed" and p["reviewed_by"] == "J. Kim" and p["reviewed_at"]
    assert p["source"] == "claude-vision" and p["confidence"] == 0.8  # what was read stays recorded
    left = unconfirmed(root, capsys)
    assert "XV-117" in left  # PID-200's XV-117 is a different item, still unconfirmed
    assert prov(root, "PID-200", "XV-117").get("review") is None


def test_confirm_all_on_one_sheet_only(root, capsys):
    assert main(["change", "confirm", "--all", "--sheet", "PID-100", "--by", "J. Kim", "--root", str(root)]) == 0
    a = next(s for s in Plant.load(root).sheets.values() if s["sheet"]["drawing_number"] == "PID-100")
    b = next(s for s in Plant.load(root).sheets.values() if s["sheet"]["drawing_number"] == "PID-200")
    assert all(i["provenance"]["review"] == "confirmed" for i in a["items"])
    assert not any(i["provenance"].get("review") for i in b["items"])


def test_confirm_needs_a_name(root, capsys):
    with pytest.raises(SystemExit) as e:
        main(["change", "confirm", "PID-100:XV-117", "--root", str(root)])
    assert e.value.code == 2
    assert main(["change", "confirm", "PID-100:XV-117", "--by", "  ", "--root", str(root)]) == 1


def test_confirming_an_item_not_read_from_a_scan_changes_nothing(tmp_path, capsys):
    root = write_plant(tmp_path / "p", {"units/u/a.plant.yaml": minimal_sheet()})  # entered by hand
    before = (root / "units/u/a.plant.yaml").read_text()
    assert main(["change", "confirm", "XV-117", "--by", "J. Kim", "--root", str(root)]) == 0
    assert "nothing to confirm" in capsys.readouterr().out
    assert (root / "units/u/a.plant.yaml").read_text() == before


def test_all_needs_a_sheet_and_no_refs(root, capsys):
    assert main(["change", "confirm", "--all", "--by", "J. Kim", "--root", str(root)]) == 1
    assert main(["change", "confirm", "XV-117", "--all", "--sheet", "PID-100", "--by", "J", "--root", str(root)]) == 1
    assert yaml.safe_load((root / "units/u/a.plant.yaml").read_text())["items"][1]["provenance"].get("review") is None
