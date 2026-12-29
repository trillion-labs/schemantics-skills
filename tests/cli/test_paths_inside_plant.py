"""A path built from a drawing or unit name never leaves the plant folder (CodeQL py/path-injection)."""

import pytest

from schemantics_skills.commands.dexpi_cmds import import_clash
from schemantics_skills.model.paths import inside_plant


def test_a_name_with_dots_and_slashes_stays_inside(tmp_path):
    assert inside_plant(tmp_path, "units/a/p-201.plant.yaml") == (tmp_path / "units/a/p-201.plant.yaml").resolve()
    with pytest.raises(ValueError):
        inside_plant(tmp_path, "../outside.plant.yaml")
    with pytest.raises(ValueError):
        inside_plant(tmp_path, "/etc/passwd")


def test_import_clash_refuses_a_path_outside_the_plant(tmp_path):
    with pytest.raises(ValueError):
        import_clash(tmp_path, {}, ["../escape.plant.yaml"], ["X"])
