import pytest
from typer.testing import CliRunner

from slopepack.cli import app

COMMANDS = ["init", "resolve", "dem", "clip", "fuse", "derive", "check", "package", "qa", "run"]

runner = CliRunner()


def test_registered_commands_match_spec() -> None:
    names = {c.callback.__name__ for c in app.registered_commands if c.callback}
    assert names == set(COMMANDS)


def test_help_exits_zero() -> None:
    assert runner.invoke(app, ["--help"]).exit_code == 0


@pytest.mark.parametrize("name", COMMANDS)
def test_stub_command_fails_loudly(name: str) -> None:
    args = [name, "1 Example St"] if name == "init" else [name]
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    assert "not implemented" in result.output.lower()


def test_run_rejects_unknown_step() -> None:
    assert runner.invoke(app, ["run", "--until", "pakage"]).exit_code == 2
