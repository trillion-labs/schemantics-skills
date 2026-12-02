import datetime as dt
import subprocess

import pytest
import yaml

from schemantics.cli import main
from schemantics.model.changeset import ChangeSet
from schemantics.model.plant import Plant
from schemantics.model.repo import NothingToUndo, init_repo, revise, undo
from schemantics.strings import BANNED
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
