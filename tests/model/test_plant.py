import pytest

from schemantics_skills.model.plant import AmbiguousRef, Plant, UnknownRef, normalize_tag
from schemantics_skills.model.ulid import new_uid
from tests.conftest import U, minimal_sheet, write_plant

ULID_RE = r"^[0-9A-HJKMNP-TV-Z]{26}$"


def test_normalize_tag():
    assert normalize_tag(" xv 117 ") == "XV-117"
    assert normalize_tag("Xv_117") == "XV-117"
    assert normalize_tag("321-XV-117") == "321-XV-117"
    assert normalize_tag("fic 101") == "FIC-101"


def test_new_uid_format_and_unique():
    import re

    ids = {new_uid() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(re.match(ULID_RE, i) for i in ids)


def test_resolve_by_uid_and_loose_tag(plant_root):
    p = Plant.load(plant_root)
    assert p.resolve(U(3)) == U(3)
    assert p.resolve("xv 117") == U(3)
    assert p.resolve('4"-PW-001') == U(6)  # line number


def test_resolve_unknown(plant_root):
    with pytest.raises(UnknownRef) as e:
        Plant.load(plant_root).resolve("XV-999")
    assert e.value.ref == "XV-999"


def test_resolve_ambiguous(tmp_path):
    root = write_plant(
        tmp_path,
        {"units/u/a.plant.yaml": minimal_sheet("PID-100", 0), "units/u/b.plant.yaml": minimal_sheet("PID-200", 100)},
    )
    with pytest.raises(AmbiguousRef):
        Plant.load(root).resolve("XV-117")


def test_save_roundtrip(plant_root):
    p = Plant.load(plant_root)
    data = p.dump_sheet("units/u/a.plant.yaml")
    assert Plant.load(plant_root).sheets["units/u/a.plant.yaml"] == __import__("yaml").safe_load(data)
