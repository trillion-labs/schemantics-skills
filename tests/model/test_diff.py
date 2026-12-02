import subprocess

from schemantics.model.diff import diff_plants, diff_worktree, load_at_ref
from schemantics.model.plant import Plant
from tests.conftest import U, minimal_sheet, write_plant


def plants(tmp_path, base_sheet, head_sheet, head_sheets=None):
    a = Plant.load(write_plant(tmp_path / "a", {"units/u/a.plant.yaml": base_sheet}))
    b = Plant.load(write_plant(tmp_path / "b", head_sheets or {"units/u/a.plant.yaml": head_sheet}))
    return a, b


def test_diff_insert_valve(tmp_path, sheet, clone):
    head = clone(sheet)
    head["items"].append(
        {
            "uid": U(60),
            "kind": "piping_component",
            "class": "BallValve",
            "tag": "V-120",
            "position": {"bbox": [0.45, 0.4, 0.47, 0.42]},
            "provenance": {"source": "moc-edit"},
        }
    )
    head["lines"][0]["path"] = [U(3), U(60), U(4)]
    d = diff_plants(*plants(tmp_path, sheet, head))
    assert d["added"]["items"] == [{"uid": U(60), "sheet": "units/u/a.plant.yaml"}]
    assert d["changed"] == [
        {
            "uid": U(6),
            "type": "line",
            "sheet": "units/u/a.plant.yaml",
            "fields": {"path": [[U(3), U(4)], [U(3), U(60), U(4)]]},
        }
    ]
    assert all(v == [] for k, v in d["added"].items() if k != "items")
    assert all(v == [] for v in d["removed"].values())


def test_diff_retag_is_change(tmp_path, sheet, clone):
    head = clone(sheet)
    head["items"][1]["tag"] = "XV-118"
    d = diff_plants(*plants(tmp_path, sheet, head))
    assert d["changed"][0]["fields"] == {"tag": ["XV-117", "XV-118"]}
    assert d["removed"]["items"] == [] and d["added"]["items"] == []


def test_diff_attribute_key(tmp_path, sheet, clone):
    head = clone(sheet)
    head["items"][1]["attributes"] = {"area": "321"}
    d = diff_plants(*plants(tmp_path, sheet, head))
    assert d["changed"][0]["fields"] == {"attributes.area": [None, "321"]}


def test_diff_move_between_sheets(tmp_path, sheet, clone):
    other = minimal_sheet("PID-200", 100)
    head_a, head_b = clone(sheet), clone(other)
    moved = head_a["items"].pop(3)  # LT-200
    head_b["items"].append(moved)
    a = Plant.load(write_plant(tmp_path / "a", {"units/u/a.plant.yaml": sheet, "units/u/b.plant.yaml": other}))
    b = Plant.load(write_plant(tmp_path / "b", {"units/u/a.plant.yaml": head_a, "units/u/b.plant.yaml": head_b}))
    d = diff_plants(a, b)
    assert d["changed"] == [
        {
            "uid": U(5),
            "type": "item",
            "sheet": "units/u/b.plant.yaml",
            "fields": {"sheet": ["units/u/a.plant.yaml", "units/u/b.plant.yaml"]},
        }
    ]


def test_diff_ignores_provenance(tmp_path, sheet, clone):
    head = clone(sheet)
    head["items"][0]["provenance"] = {"source": "claude-vision", "confidence": 0.5}
    d = diff_plants(*plants(tmp_path, sheet, head))
    assert d["changed"] == []


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_load_at_ref_and_worktree(tmp_path, sheet):
    root = write_plant(tmp_path / "repo", {"units/u/a.plant.yaml": sheet})
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    assert load_at_ref(root, "HEAD").sheets["units/u/a.plant.yaml"]["sheet"]["uid"] == U(1)
    p = root / "units/u/a.plant.yaml"
    p.write_text(p.read_text().replace("XV-117", "XV-119"))
    d = diff_worktree(root)
    assert d["changed"][0]["fields"] == {"tag": ["XV-117", "XV-119"]}
