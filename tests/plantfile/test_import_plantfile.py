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
