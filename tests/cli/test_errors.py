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
