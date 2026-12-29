"""A real, dense 1957 hand-drawn sheet (HAER, public domain): import, Check, a change and export.

Replays the saved read in tests/fixtures/real_sheets/ara3; the model is never run.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from schemantics_skills._vendor.pidkg.validate import validate_bytes
from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "real_sheets" / "ara3"
DRAWING = "880-AREA/GCRE-608-P9"
READ = json.loads((FIX / "extract/page_01.json").read_text())


@pytest.fixture
def root(tmp_path, capsys):
    scan = tmp_path / "880-AREA-GCRE-608-P9.pdf"
    scan.write_bytes(b"%PDF-1.4\n")
    root = tmp_path / "plant"
    assert main(["init", "ARA-III", "--root", str(root)]) == 0
    assert main(["import-pages", str(FIX), "--unit", "ara3", "--drawing", str(scan), "--root", str(root)]) == 0
    capsys.readouterr()
    return root


def sheet_of(root):
    (sheet,) = Plant.load(root).sheets.values()
    return sheet


def tag(sheet, t):
    return next(i for i in sheet["items"] if i.get("tag") == t)


def check(root, capsys):
    main(["check", "--root", str(root), "--json"])
    return json.loads(capsys.readouterr().out)


def test_import_keeps_everything_read(root):
    assert validate(Plant.load(root)) == []
    sheet = sheet_of(root)
    read = [x for k in ("equipment", "components", "instruments") for x in READ[k]]
    assert len(sheet["items"]) == len(read) == 114
    assert {i["tag"] for i in sheet["items"] if i.get("tag")} == {x["tag"] for x in read if x.get("tag")}
    assert len(sheet["lines"]) == 8 and len(sheet["connectors"]) == 2
    for hard in ("FIC-103V", "PC-102V1", "TIC-105C", "TI-112", "TI-115", "GNL-TCV-101A", "SCRAM-101"):
        assert tag(sheet, hard)
    assert sum(1 for i in sheet["items"] if i.get("tag")) == 113  # the globe valve carries only a type code


def test_valve_type_codes_are_not_tags(root):
    tags = [i["tag"] for i in sheet_of(root)["items"] if i.get("tag")]
    assert not [t for t in tags if re.fullmatch(r"V-?\d+", t)]  # V-1, V-30, V-130 repeat across the sheet


def test_check_finds_no_errors_on_the_real_sheet(root, capsys):
    data = check(root, capsys)
    assert data["counts"]["error"] == 0
    warned = {p["rule"] for p in data["problems"] if p["severity"] == "warning"}
    assert warned <= {
        "instrument_without_loop",
        "unconfirmed",
        "missing_tag",
        "unpaired_offpage",
        "no_signals_read",
        "no_line_sizes_read",
    }
    assert {"unconfirmed", "no_signals_read", "no_line_sizes_read"} <= warned  # signals and sizes weren't read
    (cov,) = [p for p in data["problems"] if p["rule"] == "read_coverage"]
    assert "102 instruments, 3 valves, 8 lines (0 with a size), 0 signal lines" in cov["message"]


def test_rev1_change_on_the_real_sheet(root, capsys):
    r = ["--root", str(root)]
    assert (
        main(["change", "insert-in-line", "--line", '8"-GNL-3-BB', "--class", "GateValve", "--tag", "GNL-V-201", *r])
        == 0
    )
    assert main(["change", "add-item", "--class", "ProcessInstrumentationFunction", "--kind", "instrument",
                 "--tag", "PT-120", "--near", "GNL-V-201", "--location", "field", *r]) == 0  # fmt: skip
    assert main(["change", "add-signal", "--from", "PT-120", "--to", "PC-102", "--type", "electrical",
                 "--purpose", "measurement", *r]) == 0  # fmt: skip
    capsys.readouterr()

    assert main(["diff", *r]) == 0
    d = json.loads(capsys.readouterr().out)
    sheet = sheet_of(root)
    uids = {i["uid"]: i.get("tag") for i in sheet["items"]}
    assert sorted(uids[a["uid"]] for a in d["added"]["items"]) == ["GNL-V-201", "PT-120"]
    assert len(d["added"]["signals"]) == 1
    assert not any(d["removed"].values())
    line = next(ln for ln in sheet["lines"] if ln.get("line_number") == '8"-GNL-3-BB')
    valve = tag(sheet, "GNL-V-201")
    assert valve["uid"] in line["path"]

    data = check(root, capsys)
    assert data["counts"]["error"] == 0
    assert not [p for p in data["problems"] if p["new"] and p["severity"] != "info"]

    assert main(["revise", "Add GNL-V-201 and PT-120 on compressor discharge", *r]) == 0
    tags = subprocess.run(["git", "tag"], cwd=root, capture_output=True, text=True).stdout.split()
    assert "880-AREA-GCRE-608-P9/rev-1" in tags


def test_export_is_valid_dexpi(root, tmp_path):
    out = tmp_path / "ara3.xml"
    assert main(["export", DRAWING, "-o", str(out), "--root", str(root)]) == 0
    xml = out.read_bytes()
    result = validate_bytes(xml)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]
    assert xml.count(b'type="Plant/Instrumentation.ProcessInstrumentationFunction"') == 102
    for t in (b"<String>103V</String>", b"E-101", b"FH-101"):  # instrument tags are split into letters and number
        assert t in xml


def test_a_tag_format_for_the_real_sheet_raises_no_warnings(root, capsys):
    """The plant's own tag rules, written for this sheet: every tag and line number follows them."""
    index = yaml.safe_load((root / "plant.yaml").read_text())
    index["tag_format"] = {
        "instrument": [r"[A-Z]{1,7}-\d{3}[A-Z]?\d?", r"[A-Z]{3}-[A-Z]{3}-\d{3}[A-Z]?"],
        "equipment": [r"[A-Z]{1,4}-\d{3}[A-Z]?"],
        "line": [r'\d{1,2}"-[A-Z]{3}-\d-[A-Z]{1,2}'],
    }
    (root / "plant.yaml").write_text(yaml.safe_dump(index, sort_keys=False))
    assert main(["validate", "--root", str(root)]) == 0
    capsys.readouterr()
    assert [p for p in check(root, capsys)["problems"] if p["rule"] == "tag_format"] == []
    index["tag_format"]["instrument"] = [r"[A-Z]{2}-\d{3}"]  # too strict: now some instruments break it
    (root / "plant.yaml").write_text(yaml.safe_dump(index, sort_keys=False))
    assert [p for p in check(root, capsys)["problems"] if p["rule"] == "tag_format"]
