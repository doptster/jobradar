from pathlib import Path

from jobradar_worker.cli import app
from typer.testing import CliRunner

EXAMPLE = Path(__file__).parents[3] / "config" / "config.example.yaml"


def test_check_config() -> None:
    r = CliRunner().invoke(app, ["check-config", "-c", str(EXAMPLE)])
    assert r.exit_code == 0, r.output
    assert "config OK" in r.output


def test_modules_lists_groups() -> None:
    r = CliRunner().invoke(app, ["modules"])
    assert r.exit_code == 0 and "fit_scorer" in r.output
