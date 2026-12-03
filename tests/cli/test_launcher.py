import subprocess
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
    assert result.stdout.strip() == "schemantics 0.2.0"
