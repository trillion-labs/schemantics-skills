"""Size, service and piping class are read from the line number, unless the drawing gives them itself (#25)."""

import copy
import re
from pathlib import Path

import pytest
import yaml

from schemantics_skills.cli import main
from schemantics_skills.model.check import check_plant
from schemantics_skills.model.line_numbers import fill_from_numbers, number_parts
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from tests.conftest import U, minimal_sheet

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "examples" / "dexpi-reference-pid.xml"
SCAN = ROOT / "tests" / "fixtures" / "pidkg" / "mini_plant"
AREA_FORMAT = r'(?P<size>\d+")-(?P<service>[A-Z]+)-\d{3}-(?P<number>\d{3})-(?P<class>[A-Z0-9]+)-[A-Z]+'


@pytest.mark.parametrize(
    "number,expect",
    [
        ('8"-GNL-3-BB', {"size": '8"', "service": "GNL", "spec": "BB"}),
        ('1 1/2"-CWS-1204A-A1B', {"size": '1 1/2"', "service": "CWS", "spec": "A1B"}),
        ("DN 50-ST-12-75HB13", {"size": "DN 50", "service": "ST", "spec": "75HB13"}),
        ('3"-PW-002', {"size": '3"', "service": "PW"}),  # no class on the drawing: nothing to say about it
        ("47121", None),
        ('2"-SG-660-007-SSB-ET', None),  # has an area number: 007 must not be taken for the class
        ('10"-P-660-007', None),
        ("8-GNL-3-BB", None),  # 8 what? not guessed
    ],
)
def test_the_usual_form_is_read_and_others_are_left_alone(number, expect):
    assert number_parts(number, {}) == expect


def test_the_plants_own_format_replaces_the_usual_form():
    index = {"tag_format": {"line": [AREA_FORMAT]}}
    assert number_parts('2"-SG-660-007-SSB-ET', index) == {"size": '2"', "service": "SG", "spec": "SSB"}
    assert number_parts('8"-GNL-3-BB', index) is None
    # a format without named parts only checks the numbers; the usual form is still read
    assert number_parts('8"-GNL-3-BB', {"tag_format": {"line": [r".+"]}})["spec"] == "BB"


def sheet_with(**line):
    s = copy.deepcopy(minimal_sheet())
    for key in ("line_number", "size", "service", "spec"):
        s["lines"][0].pop(key, None)
    s["lines"][0].update(line)
    return s


def test_values_on_the_drawing_win_and_parsed_ones_follow_the_number():
    s = sheet_with(line_number='8"-GNL-3-BB', size='6"')
    ln = s["lines"][0]
    assert fill_from_numbers(s, {}) == 1
    assert (ln["size"], ln["service"], ln["spec"]) == ('6"', "GNL", "BB")
    assert ln["provenance"]["from_number"] == ["service", "spec"]
    ln["line_number"] = '8"-GNL-3-D'
    fill_from_numbers(s, {})
    assert (ln["size"], ln["spec"]) == ('6"', "D")
    ln["line_number"] = "unreadable"
    fill_from_numbers(s, {})
    assert ln["size"] == '6"' and "spec" not in ln and "from_number" not in ln["provenance"]


def plant_of(sheet, index_extra=None):
    index = {
        "schema_version": 1,
        "plant": {"uid": U(9999), "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
        **(index_extra or {}),
    }
    return Plant(index=index, sheets={"units/u/a.plant.yaml": sheet})


def number_notes(plant):
    return [p for p in check_plant(plant) if p["rule"] == "line_number_format"]


def test_check_lists_numbers_it_cannot_read():
    (note,) = number_notes(plant_of(sheet_with(line_number='8"-6NL-3-BB')))  # a G read as a 6
    assert note["severity"] == "info" and '8"-6NL-3-BB' in note["message"]
    assert number_notes(plant_of(sheet_with(line_number='8"-GNL-3-BB'))) == []
    assert number_notes(plant_of(sheet_with())) == []  # no number at all
    # nothing is missing when the drawing gives size and class itself
    assert number_notes(plant_of(sheet_with(line_number="47121", size="DN 80", spec="75HB13"))) == []
    # the plant's own format has its own warning (tag_format)
    own = {"tag_format": {"line": [AREA_FORMAT]}}
    assert number_notes(plant_of(sheet_with(line_number='8"-6NL-3-BB'), own)) == []


@pytest.fixture
def scan(tmp_path, capsys):
    root, pdf = tmp_path / "plant", tmp_path / "mini.pdf"
    pdf.write_bytes(b"%PDF-1.4 x")
    main(["init", "Mini", "--root", str(root)])
    assert main(["import-pages", str(SCAN), "--unit", "feed", "--drawing", str(pdf), "--root", str(root)]) == 0
    capsys.readouterr()
    return root


def lines_of(root):
    return [ln for s in Plant.load(root).sheets.values() for ln in s["lines"] if ln.get("line_number")]


def test_a_scan_import_fills_service_and_size(scan):
    assert lines_of(scan) and all(ln.get("size") and ln.get("service") == "PW" for ln in lines_of(scan))
    assert validate(Plant.load(scan)) == []


def test_changing_the_number_or_a_value(scan):
    uid = lines_of(scan)[0]["uid"]

    def line():
        return next(ln for ln in lines_of(scan) if ln["uid"] == uid)

    assert main(["change", "set-attribute", uid, "line_number", '6"-CW-9-A1', "--root", str(scan)]) == 0
    assert (line()["service"], line()["spec"]) == ("CW", "A1")
    assert main(["change", "set-attribute", uid, "spec", "B2", "--root", str(scan)]) == 0
    assert main(["change", "set-attribute", uid, "line_number", '6"-CW-9-A1C', "--root", str(scan)]) == 0
    assert line()["spec"] == "B2"  # an engineer set it, so the number no longer decides


def test_setting_the_plants_format_reads_the_lines_again(scan, capsys):
    fmt = r'(?P<size>\d+")-(?P<class>[A-Z]+)-(?P<number>\d+)'
    assert main(["change", "tag-format", "line", fmt, "--root", str(scan)]) == 0
    assert all(ln["spec"] == "PW" and "service" not in ln for ln in lines_of(scan))
    assert main(["change", "tag-format", "line", "--clear", "--root", str(scan)]) == 0
    assert all(ln["service"] == "PW" and "spec" not in ln for ln in lines_of(scan))
    capsys.readouterr()
    assert main(["change", "tag-format", "line", r"(?P<colour>.+)", "--root", str(scan)]) == 1
    out = capsys.readouterr().out
    assert "colour" in out and "size, service, number, class" in out


def test_a_dexpi_drawing_still_exports_byte_for_byte(tmp_path):
    """Parsed values are ours, not the file's: they show in the lists and stay out of the exported drawing."""
    src = tmp_path / "ref.xml"
    xml = REF.read_text()
    for prop in ("NominalDiameterRepresentation", "FluidCode", "PipingClassCode"):
        xml = re.sub(rf'\s*<Data property="{prop}">.*?</Data>', "", xml, flags=re.DOTALL)
    src.write_text(xml.replace("<String>47121</String>", "<String>8&quot;-GNL-3-BB</String>"))
    root, out = tmp_path / "plant", tmp_path / "out.xml"
    main(["init", "Demo", "--root", str(root)])
    assert main(["import-dexpi", str(src), "--unit", "a", "--root", str(root)]) == 0
    (line,) = [ln for ln in lines_of(root) if ln["line_number"].startswith("8")]
    assert (line["size"], line["service"], line["spec"]) == ('8"', "GNL", "BB")
    (rel,) = Plant.load(root).sheets
    assert yaml.safe_load((root / rel).read_text())["lines"]
    assert main(["export", "123/A93", "-o", str(out), "--root", str(root)]) == 0
    assert out.read_bytes() == src.read_bytes()
