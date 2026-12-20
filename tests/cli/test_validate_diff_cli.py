import json
import re

import yaml

from schemantics_skills.cli import main
from schemantics_draw.strings import BANNED, load_strings


def test_validate_ok(plant_root, capsys):
    assert main(["validate", "--root", str(plant_root)]) == 0
    assert capsys.readouterr().out.strip() == load_strings()["validate_ok"]


def test_validate_reports_issue(plant_root, sheet, capsys):
    sheet["items"][0]["position"]["bbox"] = [0.9, 0.3, 0.2, 0.6]
    (plant_root / "units/u/a.plant.yaml").write_text(yaml.safe_dump(sheet))
    assert main(["validate", "--root", str(plant_root)]) == 1
    assert "R4" in capsys.readouterr().out


def test_diff_two_folders(plant_root, tmp_path, capsys):
    import shutil

    other = tmp_path / "other"
    shutil.copytree(plant_root, other)
    p = other / "units/u/a.plant.yaml"
    p.write_text(p.read_text().replace("XV-117", "XV-118"))
    assert main(["diff", "--base-dir", str(plant_root), "--head-dir", str(other)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert any(change.get("field") == "tag" and change.get("before") == "XV-117" and change.get("after") == "XV-118" for change in out)


def test_strings_have_no_git_words():
    for key, text in load_strings().items():
        assert not BANNED.search(text), f"{key}: {text}"


def test_banned_pattern():
    assert BANNED.search("open a Pull Request")
    assert BANNED.search("saved to YAML")
    assert not BANNED.search("Prepared revision") and not re.search(BANNED, "approach")
