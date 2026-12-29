import datetime as dt
import subprocess

import pytest
import yaml

from schemantics_skills.cli import main
from schemantics_skills.model.changeset import ChangeSet
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.repo import NothingToUndo, init_repo, revise, undo
from schemantics_skills.strings import BANNED
from tests.conftest import minimal_sheet

REL = "units/u/a.plant.yaml"


def git(root, *args) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "plant"
    init_repo(root, "Demo")
    index = yaml.safe_load((root / "plant.yaml").read_text())
    index["units"] = [{"id": "u", "name": "Unit", "sheets": [REL]}]
    with ChangeSet(root) as cs:
        cs.write("plant.yaml", yaml.safe_dump(index, sort_keys=False).encode())
        cs.write(REL, yaml.safe_dump(minimal_sheet(), sort_keys=False).encode())
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "import")
    return root


def test_init_creates_index_and_history(tmp_path):
    root = tmp_path / "p"
    init_repo(root, "Demo")
    index = yaml.safe_load((root / "plant.yaml").read_text())
    assert index["plant"]["name"] == "Demo" and index["units"] == []
    assert len(git(root, "log", "--oneline").splitlines()) == 1


def change_tag(root, new):
    p = root / REL
    sheet = yaml.safe_load(p.read_text())
    sheet["items"][1]["tag"] = new
    with ChangeSet(root) as cs:
        cs.write(REL, yaml.safe_dump(sheet, sort_keys=False).encode())


def test_revise_appends_next_number(repo):
    change_tag(repo, "XV-118")
    assert revise(repo, [REL], "Overfill trip") == {REL: "1"}
    last = Plant.load(repo).sheets[REL]["sheet"]["revisions"][-1]
    assert last == {
        "rev": "1",
        "date": dt.date.today().isoformat(),
        "status": "issued-for-review",
        "description": "Overfill trip",
    }
    assert "PID-100/rev-1" in git(repo, "tag").split()
    assert git(repo, "status", "--porcelain") == ""


def test_revise_commits_only_plant_files(repo):
    (repo / "notes.txt").write_text("my notes")
    change_tag(repo, "XV-118")
    revise(repo, [REL], "Retag")
    assert "notes.txt" in git(repo, "status", "--porcelain")


def test_undo_restores_last_change(repo):
    before = (repo / REL).read_bytes()
    change_tag(repo, "XV-119")
    assert undo(repo) == [REL]
    assert (repo / REL).read_bytes() == before
    with pytest.raises(NothingToUndo):
        undo(repo)


def test_cli_revise_and_undo_wording(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    change_tag(repo, "XV-120")
    assert main(["revise", "Retag valve"]) == 0
    change_tag(repo, "XV-121")
    assert main(["undo"]) == 0
    out = capsys.readouterr().out
    assert "revision 1" in out and "Undid" in out
    assert not BANNED.search(out)


def saved_files(root) -> set[str]:
    return set(git(root, "show", "--name-only", "--format=", "HEAD").split())


def test_revise_saves_only_the_revised_plant_files(repo):
    """Review I1: staged or stray files must not ride along into a revision."""
    (repo / "notes.txt").write_text("my notes")
    git(repo, "add", "notes.txt")
    (repo / "units/u/scratch.txt").write_text("scratch")
    change_tag(repo, "XV-118")
    revise(repo, [REL], "Retag")
    assert saved_files(repo) == {REL}
    status = git(repo, "status", "--porcelain")
    assert "notes.txt" in status and "scratch.txt" in status


def test_revise_one_sheet_leaves_the_other_unsaved(repo):
    other = "units/u/b.plant.yaml"
    index = yaml.safe_load((repo / "plant.yaml").read_text())
    index["units"][0]["sheets"].append(other)
    with ChangeSet(repo) as cs:
        cs.write("plant.yaml", yaml.safe_dump(index, sort_keys=False).encode())
        cs.write(other, yaml.safe_dump(minimal_sheet("PID-200", base=100), sort_keys=False).encode())
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "second")
    change_tag(repo, "XV-118")
    s = yaml.safe_load((repo / other).read_text())
    s["items"][0]["tag"] = "TK-200X"
    (repo / other).write_text(yaml.safe_dump(s, sort_keys=False))
    revise(repo, [REL], "Retag")
    assert saved_files(repo) == {REL}
    assert other in git(repo, "status", "--porcelain")


def test_revise_refuses_a_modified_original_dexpi_file(tmp_path):
    """Review I9."""
    from pathlib import Path

    from schemantics_skills.model.sources import SourceModified

    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    ref = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
    main(["import-dexpi", str(ref), "--unit", "a", "--root", str(root)])
    main(["change", "set-attribute", "P4711", "name", "Feed", "--root", str(root)])
    src = next((root / "units").rglob("*.dexpi-source.xml"))
    src.write_bytes(src.read_bytes() + b" ")
    head = git(root, "rev-parse", "HEAD")
    with pytest.raises(SourceModified):
        revise(root, [str(next((root / "units").rglob("*.plant.yaml")).relative_to(root))], "x")
    assert git(root, "rev-parse", "HEAD") == head


def test_undo_keeps_files_that_are_not_plant_files(repo):
    """Review I5: undo restores plant files; it never deletes an export or note saved in the plant folder."""
    (repo / "drawings").mkdir(exist_ok=True)
    (repo / "drawings/export.xml").write_text("<x/>")
    (repo / "units/u/notes.txt").write_text("keep me")
    change_tag(repo, "XV-130")
    undo(repo)
    assert (repo / "drawings/export.xml").exists() and (repo / "units/u/notes.txt").exists()
