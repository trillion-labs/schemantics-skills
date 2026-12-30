"""A revision isn't saved with new errors unless someone says why; the reason stays with the revision."""

import shutil
from pathlib import Path

import pytest
import yaml

from schemantics.change import ops
from schemantics.cli import main
from schemantics.model.plant import Plant
from schemantics.model.repo import NewErrors, revise, unsaved_sheets
from schemantics.model.validate import validate
from schemantics.strings import BANNED

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
WHY = "The trip moves to another valve in the next change"


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    root = tmp_path_factory.mktemp("tpl") / "plant"
    assert main(["init", "Demo", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)]) == 0
    ops.add_signal(root, frm="P4711", to="HV4750.01", type="electrical", purpose="trip")
    revise(root, unsaved_sheets(root), "Add the trip")
    return root


@pytest.fixture
def plant(tmp_path, template):
    root = tmp_path / "plant"
    shutil.copytree(template, root, symlinks=True)
    return root


def break_trip(root):
    """Remove the trip signal: a new interlock_broken error."""
    (sheet,) = Plant.load(root).sheets.values()
    (trip,) = [s for s in sheet["signals"] if s.get("purpose") == "trip"]
    ops.remove(root, ref=trip["uid"])


def last(root):
    (sheet,) = Plant.load(root).sheets.values()
    return sheet["sheet"]["revisions"][-1]


def cli(capsys, root, *args):
    capsys.readouterr()
    code = main([*args, "--root", str(root)])
    out = capsys.readouterr().out
    assert not BANNED.search(out)
    return code, out


def test_new_errors_stop_the_save(plant, capsys):
    break_trip(plant)
    code, out = cli(capsys, plant, "revise", "Remove the trip")
    assert code == 1 and "HV4750.01" in out and "1 new error" in out and "--accept" in out
    assert last(plant)["rev"] == "1" and unsaved_sheets(plant)  # nothing saved, nothing lost


def test_a_reason_saves_it_and_stays_with_the_revision(plant, capsys):
    break_trip(plant)
    code, _ = cli(capsys, plant, "revise", "Remove the trip", "--accept", f"  {WHY} ")
    rev = last(plant)
    assert code == 0 and rev["rev"] == "2"
    assert rev["accepted_errors"]["reason"] == WHY
    (error,) = rev["accepted_errors"]["errors"]
    assert error["rule"] == "interlock_broken" and "HV4750.01" in error["message"]
    assert validate(Plant.load(plant)) == []


def test_an_empty_reason_is_not_a_reason(plant, capsys):
    break_trip(plant)
    code, _ = cli(capsys, plant, "revise", "Remove the trip", "--accept", "  ")
    assert code == 1 and last(plant)["rev"] == "1"


def test_errors_already_in_the_last_revision_dont_stop_the_next(plant, capsys):
    break_trip(plant)
    cli(capsys, plant, "revise", "Remove the trip", "--accept", WHY)
    ops.set_attribute(plant, ref="P4711", key="name", value="Feed pump")
    code, _ = cli(capsys, plant, "revise", "Name the pump")
    assert code == 0 and "accepted_errors" not in last(plant)


def test_a_clean_change_saves_and_an_unneeded_reason_is_not_recorded(plant, capsys):
    ops.set_attribute(plant, ref="P4711", key="name", value="Feed pump")
    code, out = cli(capsys, plant, "revise", "Name the pump", "--accept", WHY)
    assert code == 0 and "accepted_errors" not in last(plant)
    assert "not recorded" in out


def test_the_save_function_itself_refuses(plant):
    """Every way to save goes through it, not only the command."""
    break_trip(plant)
    with pytest.raises(NewErrors) as e:
        revise(plant, unsaved_sheets(plant), "Remove the trip")
    assert [p["rule"] for p in e.value.errors] == ["interlock_broken"]


def test_a_plant_can_switch_it_off_and_on(plant, capsys):
    code, out = cli(capsys, plant, "change", "save-guardrail", "off")
    assert code == 0 and "off" in out
    assert yaml.safe_load((plant / "plant.yaml").read_text())["save_guardrail"] is False
    assert validate(Plant.load(plant)) == []
    break_trip(plant)
    assert cli(capsys, plant, "revise", "Draft")[0] == 0 and "accepted_errors" not in last(plant)

    cli(capsys, plant, "change", "save-guardrail", "on")
    assert "save_guardrail" not in yaml.safe_load((plant / "plant.yaml").read_text())  # on is the default


def test_the_export_report_gives_the_reason(plant, tmp_path, capsys):
    break_trip(plant)
    cli(capsys, plant, "revise", "Remove the trip", "--accept", WHY)
    _, out = cli(capsys, plant, "export", "123/A93", "-o", str(tmp_path / "x.xml"))
    assert WHY in out and "1 new error" in out
