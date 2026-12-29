"""The README's quick start must work as written."""

from pathlib import Path

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant

ROOT = Path(__file__).resolve().parents[2]


def test_readme_example_imports(tmp_path, capsys):
    example = ROOT / "examples" / "dexpi-reference-pid.xml"
    assert example.name in (ROOT / "README.md").read_text()
    root = tmp_path / "demo-plant"
    assert main(["init", "Demo plant", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(example), "--unit", "area-47", "--root", str(root)]) == 0
    assert len(Plant.load(root).sheets) == 1
