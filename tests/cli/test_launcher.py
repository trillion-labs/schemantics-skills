import json
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "bin" / "schemantics-skills"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(LAUNCHER), *args], capture_output=True, text=True, timeout=120)


def test_launcher_prints_help():
    result = run("--help")
    assert result.returncode == 0, result.stderr
    assert "usage: schemantics-skills" in result.stdout


def test_version():
    result = run("--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "schemantics-skills 0.2.0"


def test_versions_agree():
    """plugin.json decides whether `claude plugin update` sees a new release; keep it in step with the package."""
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    package = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    cli = run("--version").stdout.strip().removeprefix("schemantics-skills ")
    assert plugin == package == cli
