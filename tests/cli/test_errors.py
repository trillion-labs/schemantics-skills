"""Review I8: expected problems give one plain sentence, never a traceback or git words."""

from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.strings import BANNED

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "plant"
    main(["init", "Demo", "--root", str(r)])
    main(["import-dexpi", str(REF), "--unit", "a47", "--root", str(r)])
    return r


def run(capsys, argv):
    capsys.readouterr()
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out


@pytest.mark.parametrize(
    "argv,expect",
    [
        (["export", "NO-SUCH", "-o", "x.xml"], "No item NO-SUCH"),
        (["import-plantfile", "{pf}", "--drawing", "NO-SUCH"], "No item NO-SUCH"),
        (["import-dexpi", "{bad}", "--unit", "a"], "not a DEXPI file"),
    ],
)
def test_expected_errors_are_plain(root, tmp_path, capsys, argv, expect):
    bad = tmp_path / "bad.xml"
    bad.write_text("this is not xml")
    pf = tmp_path / "x.plant.yaml"
    pf.write_text('schema: "plantfile/0.1"\nobjects: []\n')
    argv = [a.replace("{bad}", str(bad)).replace("{pf}", str(pf)) for a in argv] + ["--root", str(root)]
    code, out = run(capsys, argv)
    assert code == 1 and expect in out and "Traceback" not in out and not BANNED.search(out)


def test_busy_plant_is_plain(root, capsys):
    from schemantics_skills.model.lock import plant_lock

    main(["change", "set-attribute", "P4711", "name", "X", "--root", str(root)])
    with plant_lock(root):
        code, out = run(capsys, ["revise", "x", "--root", str(root)])
    assert code == 1 and "Another change is in progress" in out


def test_saving_with_nothing_changed_says_so(root, capsys):
    code, out = run(capsys, ["revise", "x", "--root", str(root)])
    assert code == 1 and "nothing to save" in out.lower()


def test_unexpected_failure_is_plain(root, capsys, monkeypatch):
    import schemantics_skills.model.repo as repo

    def boom(*a, **k):
        raise RuntimeError("fatal: could not commit: hook failed on branch main")

    main(["change", "set-attribute", "P4711", "name", "X", "--root", str(root)])
    monkeypatch.setattr(repo, "_save", boom)
    code, out = run(capsys, ["revise", "x", "--root", str(root)])
    assert code == 1 and "nothing was saved" in out and not BANNED.search(out)


def _without(xml: bytes, case: str) -> bytes:
    """The reference drawing as a tool that writes only the plant data (or only a drawing) would send it."""
    from lxml import etree

    root = etree.fromstring(xml)
    for obj in list(root.iter("Object")):
        if case == "no diagram" and obj.get("type") == "Core/Diagram.Diagram":
            holder = obj.getparent()
            holder.getparent().remove(holder)
        elif case == "empty diagram" and obj.get("type") == "Core/Diagram.Diagram":
            for child in obj.findall("Components"):
                obj.remove(child)
        elif case == "no plant" and obj.get("type") == "Plant/PlantModel":
            holder = obj.getparent()
            holder.getparent().remove(holder)
    return etree.tostring(root)


@pytest.mark.parametrize(
    "case,expect",
    [
        ("no diagram", "has no drawing in it"),
        ("empty diagram", "has no drawing in it"),
        ("no plant", "has no plant items in it"),
    ],
)
def test_dexpi_file_that_cannot_be_drawn_says_why(tmp_path, capsys, case, expect):
    plant = tmp_path / "plant"
    main(["init", "Demo", "--root", str(plant)])
    before = {p: p.read_bytes() for p in plant.rglob("*") if p.is_file() and ".git" not in p.parts}
    src = tmp_path / "data-only.xml"
    src.write_bytes(_without(REF.read_bytes(), case))
    code, out = run(capsys, ["import-dexpi", str(src), "--unit", "a", "--root", str(plant)])
    assert code == 1 and expect in out and "nothing was imported" in out
    assert "Something went wrong" not in out and not BANNED.search(out)
    assert {p: p.read_bytes() for p in plant.rglob("*") if p.is_file() and ".git" not in p.parts} == before
