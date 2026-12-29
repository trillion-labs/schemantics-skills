import os
import time

import pytest
import yaml

from schemantics_skills.model.changeset import ChangeRejected, ChangeSet
from schemantics_skills.model.lock import PlantBusy, plant_lock
from schemantics_skills.model.sources import SourceModified, check_sources, record_source

REL = "units/u/a.plant.yaml"


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_changeset_writes_on_success(plant_root, sheet):
    sheet["items"][1]["tag"] = "XV-118"
    with ChangeSet(plant_root) as cs:
        cs.write(REL, yaml.safe_dump(sheet).encode())
    assert "XV-118" in (plant_root / REL).read_text()


def test_changeset_failure_keeps_originals(plant_root, sheet):
    before = snapshot(plant_root)
    with pytest.raises(RuntimeError):
        with ChangeSet(plant_root) as cs:
            cs.write(REL, b"garbage: [")
            cs.write("plant.yaml", b"also garbage")
            raise RuntimeError("crash between write and rename")
    assert snapshot(plant_root) == before


def test_changeset_rejects_invalid(plant_root, sheet):
    before = snapshot(plant_root)
    sheet["items"][0]["position"]["bbox"] = [0.9, 0.3, 0.2, 0.6]  # breaks R4
    with pytest.raises(ChangeRejected) as e:
        with ChangeSet(plant_root) as cs:
            cs.write(REL, yaml.safe_dump(sheet).encode())
    assert [i.rule for i in e.value.issues] == ["R4"]
    assert snapshot(plant_root) == before


def test_lock_blocks_second_holder(plant_root):
    with plant_lock(plant_root):
        with pytest.raises(PlantBusy):
            with plant_lock(plant_root):
                pass
    with plant_lock(plant_root):  # released
        pass


def test_stale_lock_replaced(plant_root):
    lock = plant_root / ".schemantics.lock"
    lock.write_text('{"pid": 999999, "time": %f}' % (time.time() - 3600))
    with plant_lock(plant_root):
        assert str(os.getpid()) in lock.read_text()


def test_source_modified_detected(plant_root):
    src = plant_root / "units/u/a.dexpi-source.xml"
    src.write_bytes(b"<Model/>")
    record_source(plant_root, "units/u/a.dexpi-source.xml")
    check_sources(plant_root)
    src.write_bytes(b"<Model/> ")
    with pytest.raises(SourceModified) as e:
        check_sources(plant_root)
    assert e.value.path == "units/u/a.dexpi-source.xml"
