import shutil
from pathlib import Path

import pytest
import yaml

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from schemantics_skills.strings import BANNED

FIX = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def scan_plant(tmp_path):
    root = tmp_path / "plant"
    main(["init", "Mini", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX / "pidkg" / "mini_plant", work)
    (tmp_path / "mini.pdf").write_bytes(b"%PDF-1.4 x")
    main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(tmp_path / "mini.pdf"), "--root", str(root)])
    out = tmp_path / "PID-100.plant.yaml"
    main(["export", "PID-100", "-o", str(out), "--format", "plantfile", "--root", str(root)])
    return root, out


def edit(path, fn):
    pf = yaml.safe_load(path.read_text())
    fn(pf)
    path.write_text(yaml.safe_dump(pf, sort_keys=False))


def obj(pf, tag):
    return next(o for o in pf["objects"] if o["tag"] == tag)


def item(root, tag):
    p = Plant.load(root)
    return p.by_uid()[p.resolve(tag)][2]


def test_review_results_come_back(scan_plant, capsys):
    root, pf_path = scan_plant

    def review(pf):
        obj(pf, "TK-100")["status"] = "confirmed"
        p = obj(pf, "P-101")
        p["tag"] = "P-101A"
        p["properties"]["TagName"]["value"] = "P-101A"
        obj(pf, "LT 200")["status"] = "rejected"

    edit(pf_path, review)
    capsys.readouterr()
    assert main(["import-plantfile", str(pf_path), "--drawing", "PID-100", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert item(root, "TK-100")["provenance"]["review"] == "confirmed"
    assert item(root, "P-101A")["class"] == "CentrifugalPump"
    assert item(root, "LT-200")["provenance"]["review"] == "rejected"
    assert validate(Plant.load(root)) == []
    assert "P-101A" in out and not BANNED.search(out)


def test_reclassified_valve_comes_back(scan_plant):
    root, pf_path = scan_plant

    def reclassify(pf):
        next(o for o in pf["objects"] if o["class"] == "Plant/Piping.GateValve")["class"] = "Plant/Piping.BallValve"

    edit(pf_path, reclassify)
    assert main(["import-plantfile", str(pf_path), "--drawing", "PID-100", "--root", str(root)]) == 0
    classes = {i["class"] for i in Plant.load(root).sheets["units/feed/pid-100.plant.yaml"]["items"]}
    assert "BallValve" in classes and "GateValve" not in classes


def test_unplaced_new_objects_are_listed_not_added(scan_plant, capsys):
    root, pf_path = scan_plant
    edit(
        pf_path,
        lambda pf: pf["objects"].append(
            {
                "id": "eq-V-300",
                "class": "Plant/ProcessEquipment.Vessel",
                "category": "equipment",
                "tag": "V-300",
                "parent": None,
                "slot": "TaggedPlantItems",
                "dexpi_id": "Vessel_NEW",
                "status": "proposed",
                "source": {"doc": "doc-1"},
                "properties": {"TagName": {"value": "V-300"}},
            }
        ),
    )
    before = len(Plant.load(root).sheets["units/feed/pid-100.plant.yaml"]["items"])
    capsys.readouterr()
    assert main(["import-plantfile", str(pf_path), "--drawing", "PID-100", "--root", str(root)]) == 0
    assert "V-300" in capsys.readouterr().out
    assert len(Plant.load(root).sheets["units/feed/pid-100.plant.yaml"]["items"]) == before


def test_unchanged_round_trip_changes_nothing(scan_plant, capsys):
    root, pf_path = scan_plant
    before = (root / "units/feed/pid-100.plant.yaml").read_bytes()
    assert main(["import-plantfile", str(pf_path), "--drawing", "PID-100", "--root", str(root)]) == 0
    assert (root / "units/feed/pid-100.plant.yaml").read_bytes() == before


def test_not_a_plantfile_is_refused(scan_plant, tmp_path, capsys):
    root, _ = scan_plant
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: something-else\n")
    before = (root / "units/feed/pid-100.plant.yaml").read_bytes()
    assert main(["import-plantfile", str(bad), "--drawing", "PID-100", "--root", str(root)]) == 1
    assert "plantfile/0.1" in capsys.readouterr().out
    assert (root / "units/feed/pid-100.plant.yaml").read_bytes() == before


def test_review_results_survive_the_next_export(scan_plant, tmp_path):
    root, pf_path = scan_plant
    edit(pf_path, lambda pf: obj(pf, "TK-100").update({"status": "confirmed"}))
    main(["import-plantfile", str(pf_path), "--drawing", "PID-100", "--root", str(root)])
    again = tmp_path / "again.plant.yaml"
    main(["export", "PID-100", "-o", str(again), "--format", "plantfile", "--root", str(root)])
    pf = yaml.safe_load(again.read_text())
    assert obj(pf, "TK-100")["status"] == "confirmed"
    assert obj(pf, "P-101")["status"] == "proposed"


def _reject(root, tag):
    """Mark an item rejected, as a review brought back earlier would have."""
    plant = Plant.load(root)
    (rel,) = [r for r, s in plant.sheets.items() if any(i.get("tag") == tag for i in s["items"])]
    sheet = yaml.safe_load((root / rel).read_text())
    next(i for i in sheet["items"] if i.get("tag") == tag)["provenance"]["review"] = "rejected"
    (root / rel).write_text(yaml.safe_dump(sheet, sort_keys=False, allow_unicode=True))


def _ids_used(pf):
    """Every object id the file points at."""
    for o in pf["objects"] + pf["connections"]:
        if o.get("parent"):
            yield o["parent"]
        for targets in (o.get("references") or {}).values():
            yield from (t.partition("#")[0] for t in targets)
        for side in ("from", "to"):
            if o.get(side):
                yield o[side]["object"]


@pytest.mark.parametrize("tag", ["LT-200", "P-101"])  # an instrument, and equipment with nozzles and pipes
def test_rejected_items_are_left_out_of_the_export(scan_plant, capsys, tag):
    root, out = scan_plant
    before = yaml.safe_load(out.read_text())
    dangling = set(_ids_used(before)) - {o["id"] for o in before["objects"]}
    _reject(root, tag)
    capsys.readouterr()
    assert main(["export", "PID-100", "-o", str(out), "--format", "plantfile", "--root", str(root)]) == 0
    printed = capsys.readouterr().out
    pf = yaml.safe_load(out.read_text())
    assert {o["status"] for o in pf["objects"] + pf["connections"]} <= {"confirmed", "proposed"}
    assert not [o for o in pf["objects"] if (o["tag"] or "").replace(" ", "-").startswith(tag)]  # nor its nozzles
    assert obj(pf, "TK-100")
    assert set(_ids_used(pf)) - {o["id"] for o in pf["objects"]} <= dangling  # nothing points at what is gone
    assert "eft out" in printed and tag in printed
    assert len(pf["connections"]) < len(before["connections"]) if tag == "P-101" else True
    assert item(root, tag)["provenance"]["review"] == "rejected"  # the plant itself is unchanged


def test_an_export_without_rejected_items_says_nothing_about_them(scan_plant, capsys):
    root, out = scan_plant
    capsys.readouterr()
    main(["export", "PID-100", "-o", str(out), "--format", "plantfile", "--root", str(root)])
    assert "eft out" not in capsys.readouterr().out


def _bring_back(root, out, capsys, drawing="PID-100"):
    capsys.readouterr()
    assert main(["import-plantfile", str(out), "--drawing", drawing, "--root", str(root)]) == 0
    return capsys.readouterr().out


def _delete(pf, *tags):
    pf["objects"] = [o for o in pf["objects"] if o["tag"] not in tags]


def test_items_deleted_in_schemantics_are_listed_and_kept(scan_plant, capsys):
    root, out = scan_plant
    edit(out, lambda pf: _delete(pf, "LT 200", "P-101"))
    printed = _bring_back(root, out, capsys)
    (line,) = [ln for ln in printed.splitlines() if "not in this file" in ln]
    assert "2 item(s)" in line and "LT-200" in line and "P-101" in line and "TK-100" not in line
    assert not BANNED.search(line)
    assert item(root, "LT-200") and item(root, "P-101")  # an engineer decides


def test_a_file_with_everything_in_it_lists_nothing(scan_plant, capsys):
    root, out = scan_plant
    assert "not in this file" not in _bring_back(root, out, capsys)


def test_nothing_is_listed_for_an_untouched_dexpi_drawing(tmp_path, capsys):
    root, out = tmp_path / "plant", tmp_path / "x.plant.yaml"
    main(["init", "Demo", "--root", str(root)])
    ref = FIX.parents[1] / "examples" / "dexpi-reference-pid.xml"
    assert main(["import-dexpi", str(ref), "--unit", "a", "--root", str(root)]) == 0
    main(["export", "123/A93", "-o", str(out), "--format", "plantfile", "--root", str(root)])
    assert "not in this file" not in _bring_back(root, out, capsys, "123/A93")


def test_items_already_rejected_here_are_not_listed_again(scan_plant, capsys):
    root, out = scan_plant
    _reject(root, "LT-200")
    main(["export", "PID-100", "-o", str(out), "--format", "plantfile", "--root", str(root)])
    assert "not in this file" not in _bring_back(root, out, capsys)


def test_a_long_list_is_cut_short(scan_plant, capsys):
    root, out = scan_plant
    edit(out, lambda pf: pf.update(objects=[]))
    (line,) = [ln for ln in _bring_back(root, out, capsys).splitlines() if "not in this file" in ln]
    assert "14 item(s)" in line and "and 4 more" in line
