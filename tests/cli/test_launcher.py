import json
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "bin" / "schemantics"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(LAUNCHER), *args], capture_output=True, text=True, timeout=120)


def test_launcher_prints_help():
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "usage: schemantics" in result.stdout


def test_version():
    result = run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "schemantics 0.2.1"


def test_versions_agree():
    """plugin.json decides whether `claude plugin update` sees a new release; keep it in step with the package."""
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    package = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    cli = run("--version").stdout.strip().removeprefix("schemantics ")
    assert plugin == package == cli


def test_manifest_has_what_the_plugin_directory_asks_for():
    """The directory wants an icon in plugin.json, and the hosts the plugin reaches (uv downloads from PyPI)."""
    manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    icon = (ROOT / manifest["icon"]).resolve()
    assert icon.is_relative_to(ROOT) and icon.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert {"pypi.org", "files.pythonhosted.org"} <= set(manifest["network"]["hosts"])
    assert "cloud" not in manifest["description"].lower()  # changes are marked in red now


def test_package_does_not_take_the_schemantics_name():
    """Another package named `schemantics` can be installed beside this one: we ship no such module, distribution or
    console script. People still type `schemantics`, through the plugin's own launcher."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert project["name"] == "schemantics-skills"
    assert project["scripts"] == {"schemantics-skills": "schemantics_skills.cli:main"}
    assert not (ROOT / "src" / "schemantics").exists()
    for launcher in ("schemantics", "schemantics.cmd"):
        assert " schemantics-skills " in (ROOT / "bin" / launcher).read_text()
