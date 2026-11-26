from pathlib import Path

import pytest
from typer.testing import CliRunner

from slopepack.cli import app

STUBS = ["dem", "clip", "fuse", "derive", "check", "package", "qa", "run"]
COMMANDS = ["init", "resolve", "dem", "clip", "fuse", "derive", "check", "package", "qa", "run"]

runner = CliRunner()


def test_registered_commands_match_spec() -> None:
    names = {c.callback.__name__ for c in app.registered_commands if c.callback}
    assert names == set(COMMANDS)


def test_help_exits_zero() -> None:
    assert runner.invoke(app, ["--help"]).exit_code == 0


@pytest.mark.parametrize("name", STUBS)
def test_stub_command_fails_loudly(name: str) -> None:
    result = runner.invoke(app, [name])
    assert result.exit_code != 0
    assert "not implemented" in result.output.lower()


def test_run_rejects_unknown_step() -> None:
    assert runner.invoke(app, ["run", "--until", "pakage"]).exit_code == 2


def test_init_creates_lot(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", "1 Example St SW", "--root", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / "lot-001" / "project.yaml").exists()
    assert runner.invoke(app, ["init", "x", "--root", str(tmp_path)]).exit_code == 1
