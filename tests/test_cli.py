from typer.testing import CliRunner

from slopepack.cli import app

COMMANDS = ["init", "resolve", "dem", "clip", "fuse", "derive", "check", "package", "qa", "run"]

runner = CliRunner()


def test_help_lists_all_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in COMMANDS:
        assert name in result.output


def test_stub_command_fails_loudly() -> None:
    result = runner.invoke(app, ["resolve"])
    assert result.exit_code != 0
    assert "not implemented" in result.output.lower()
