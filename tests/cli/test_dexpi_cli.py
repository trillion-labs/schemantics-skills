import pytest
import subprocess
from pathlib import Path

from lxml import etree

from schemantics_skills.cli import main
from schemantics_draw.model.plant import Plant
from schemantics_draw.model.validate import validate

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


def c14n(xml: bytes):
    return sorted(etree.tostring(o, method="c14n") for o in etree.fromstring(xml).iter("Object"))


def test_import_then_export_roundtrip(tmp_path, capsys):
    root = tmp_path / "plant"
    assert main(["init", "Demo", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "123/A93" in out and "revision 0" in out
    plant = Plant.load(root)
    assert validate(plant) == []
    tags = subprocess.run(["git", "tag"], cwd=root, capture_output=True, text=True).stdout.split()
    assert "123-A93/rev-0" in tags
    assert subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout == ""
    target = tmp_path / "out.xml"
    assert main(["export", "123/A93", "-o", str(target), "--root", str(root)]) == 0
    assert c14n(target.read_bytes()) == c14n(REF.read_bytes())


def test_import_wrong_version_writes_nothing(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    bad = tmp_path / "old.xml"
    bad.write_bytes(b'<PlantModel><PlantInformation SchemaVersion="4.1.1"/></PlantModel>')
    before = sorted(p.name for p in root.rglob("*") if ".git" not in p.parts)
    assert main(["import-dexpi", str(bad), "--unit", "u", "--root", str(root)]) == 1
    assert "only 2.0.1 is supported" in capsys.readouterr().out
    assert sorted(p.name for p in root.rglob("*") if ".git" not in p.parts) == before


def test_unchanged_import_exports_byte_identical(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    target = tmp_path / "out.xml"
    assert main(["export", "123/A93", "-o", str(target), "--root", str(root)]) == 0
    assert target.read_bytes() == REF.read_bytes()
    assert "note:" not in capsys.readouterr().out


def test_export_creates_output_folder(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    target = tmp_path / "out" / "deeper" / "x.xml"
    assert main(["export", "123/A93", "-o", str(target), "--root", str(root)]) == 0
    assert target.exists()


@pytest.mark.parametrize(
    "target",
    [
        "plant.json",
        "plant.yaml",
        "units/area-47/123-a93.plant.yaml",
        "units/area-47/123-a93.dexpi-source.xml",
        ".schemantics/sources.json",
        ".git/config",
    ],
)
def test_export_refuses_to_overwrite_plant_files(tmp_path, capsys, target):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    path = root / target
    before = path.read_bytes() if path.exists() else None
    capsys.readouterr()
    assert main(["export", "123/A93", "-o", str(path), "--format", "plantfile", "--root", str(root)]) == 1
    assert "plant's own files" in capsys.readouterr().out
    assert (path.read_bytes() if path.exists() else None) == before


def test_export_into_exports_folder_is_fine(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    assert (
        main(
            [
                "export",
                "123/A93",
                "-o",
                str(root / "exports/123-A93.plant.yaml"),
                "--format",
                "plantfile",
                "--root",
                str(root),
            ]
        )
        == 0
    )
