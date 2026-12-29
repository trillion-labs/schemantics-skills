"""R7: a revision moves issued for review → approved → issued for construction → installed and verified (as-built),
each step recorded with who and when; the previous as-built revision becomes superseded."""

from pathlib import Path

import pytest

from schemantics_skills.change import ops
from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.repo import StatusRefused, revise, set_status, unsaved_sheets

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture
def plant(tmp_path):
    root = tmp_path / "plant"
    assert main(["init", "Demo", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)]) == 0
    ops.insert_in_line(root, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    revise(root, unsaved_sheets(root), "Add isolation valve V-120")
    return root


def revs(root):
    sheet = next(iter(Plant.load(root).sheets.values()))
    return {r["rev"]: r for r in sheet["sheet"]["revisions"]}


def test_full_lifecycle_is_recorded(plant):
    set_status(plant, "123/A93", "1", "approved", by="J. Kim", date="2026-12-08")
    set_status(plant, "123/A93", "1", "issued-for-construction", by="J. Kim", date="2026-12-09")
    set_status(plant, "123/A93", "1", "as-built", by="S. Park", date="2026-12-20", installed_by="Crew B")
    r = revs(plant)
    assert r["1"]["status"] == "as-built"
    assert r["1"]["approvals"] == [{"by": "J. Kim", "date": "2026-12-08"}]
    assert (r["1"]["installed_by"], r["1"]["verified_by"], r["1"]["installed_date"]) == (
        "Crew B",
        "S. Park",
        "2026-12-20",
    )
    assert [h["status"] for h in r["1"]["history"]] == ["approved", "issued-for-construction", "as-built"]
    assert r["0"]["status"] == "superseded"  # the old as-built drawing
    assert unsaved_sheets(plant) == []  # each step is saved, not left as an unsaved change


def test_status_only_moves_forward_unless_reopened(plant):
    set_status(plant, "123/A93", "1", "approved", by="J. Kim")
    with pytest.raises(StatusRefused):
        set_status(plant, "123/A93", "1", "issued-for-review", by="J. Kim")
    set_status(plant, "123/A93", "1", "issued-for-review", by="J. Kim", reopen="Reviewer found a missing drain")
    r = revs(plant)["1"]
    assert r["status"] == "issued-for-review"
    assert r["history"][-1]["note"] == "Reopened: Reviewer found a missing drain"


def test_a_name_is_required(plant):
    with pytest.raises(StatusRefused):
        set_status(plant, "123/A93", "1", "approved", by="  ")


def test_as_built_needs_a_date(plant):
    with pytest.raises(StatusRefused):
        set_status(plant, "123/A93", "1", "as-built", by="S. Park")


def test_refused_while_the_drawing_has_unsaved_changes(plant):
    ops.insert_in_line(plant, line="HV4750.01", after="V-120", cls="BallValve", tag="V-121")
    with pytest.raises(StatusRefused):
        set_status(plant, "123/A93", "1", "approved", by="J. Kim")


def test_cli_set_status(plant, capsys):
    assert (
        main(["set-status", "123/A93", "--rev", "1", "--status", "approved", "--by", "J. Kim", "--root", str(plant)])
        == 0
    )
    assert "approved" in capsys.readouterr().out
    assert main(["set-status", "123/A93", "--rev", "1", "--status", "approved", "--root", str(plant)]) != 0  # no --by


def test_check_lists_approved_but_not_installed(plant):
    from schemantics_skills.model.check import check_plant

    set_status(plant, "123/A93", "1", "approved", by="J. Kim")
    notes = [p for p in check_plant(Plant.load(plant)) if p["rule"] == "not_installed"]
    assert len(notes) == 1 and notes[0]["severity"] == "info" and "1" in notes[0]["message"]
    set_status(plant, "123/A93", "1", "as-built", by="S. Park", date="2026-12-20")
    assert not [p for p in check_plant(Plant.load(plant)) if p["rule"] == "not_installed"]


def test_export_as_built_writes_the_installed_revision(plant, tmp_path, capsys):
    # Rev 0 is as-built (imported); Rev 1 adds V-120 but is only issued for review
    out = tmp_path / "asbuilt.xml"
    assert main(["export", "123/A93", "--as-built", "-o", str(out), "--root", str(plant)]) == 0
    assert b"V-120" not in out.read_bytes()
    assert "revision 0" in capsys.readouterr().out.lower()
    set_status(plant, "123/A93", "1", "as-built", by="S. Park", date="2026-12-20", installed_by="Crew B")
    assert main(["export", "123/A93", "--as-built", "-o", str(out), "--root", str(plant)]) == 0
    printed = capsys.readouterr().out
    assert b"V-120" in out.read_bytes()
    assert "S. Park" in printed and "as-built" in printed  # status and verifier go into the export report
