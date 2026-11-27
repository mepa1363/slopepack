from pathlib import Path

import pytest
from typer.testing import CliRunner

from slopepack.cli import app

STUBS = ["fuse", "check", "qa"]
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


def test_dem_rejects_unimplemented_source(tmp_path: Path) -> None:
    result = runner.invoke(app, ["dem", "--lot", str(tmp_path), "--source", "city20"])
    assert result.exit_code == 1
    assert "only --source hrdem" in result.output


def test_dem_without_resolve_exits_1(tmp_path: Path) -> None:
    runner.invoke(app, ["init", "x", "--root", str(tmp_path)])
    result = runner.invoke(app, ["dem", "--lot", str(tmp_path / "lot-001")])
    assert result.exit_code == 1
    assert "resolve" in result.output


def test_run_chains_steps_in_order_and_stops_at_until(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import slopepack.cli as cli

    calls: list[str] = []
    site = {
        "parcel": {"roll_number": "1"},
        "footprints": [],
        "dls": {"status": "unknown", "reason": "x"},
    }
    monkeypatch.setattr(cli, "resolve_step", lambda *a, **k: calls.append("resolve") or site)
    monkeypatch.setattr(
        cli,
        "dem_step",
        lambda *a, **k: (
            calls.append("dem") or {"items": [], "selected": {"raw_file": "raw/dem/x.tif"}}
        ),
    )
    monkeypatch.setattr(
        cli,
        "clip_step",
        lambda *a, **k: calls.append("clip") or {"dem": "d.tif", "skipped": False},
    )
    monkeypatch.setattr(
        cli,
        "derive_step",
        lambda *a, **k: calls.append("derive") or {"skipped": False, "notes": []},
    )
    monkeypatch.setattr(
        cli,
        "package_step",
        lambda *a, **k: calls.append("package") or {"skipped": False, "notes": []},
    )
    result = runner.invoke(app, ["run", "--lot", str(tmp_path), "--until", "clip"])
    assert result.exit_code == 0, result.output
    assert calls == ["resolve", "dem", "clip"]
    calls.clear()
    assert runner.invoke(app, ["run", "--lot", str(tmp_path), "--until", "derive"]).exit_code == 0
    assert calls == ["resolve", "dem", "clip", "derive"]
    calls.clear()
    assert runner.invoke(app, ["run", "--lot", str(tmp_path), "--until", "dem"]).exit_code == 0
    assert calls == ["resolve", "dem"]


def test_run_beyond_clip_refuses(tmp_path: Path) -> None:
    (tmp_path / "options.gpkg").write_bytes(b"x")  # with options, `check` is real work
    result = runner.invoke(app, ["run", "--lot", str(tmp_path), "--until", "check"])
    assert result.exit_code == 1
    assert "not implemented" in result.output


def test_resolve_passes_township_only_when_a_key_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import slopepack.cli as cli

    seen: list[object] = []
    site = {
        "parcel": {"roll_number": "1"},
        "footprints": [],
        "dls": {"status": "known", "legal_location": "1-2-3-W5"},
    }

    def fake(paths, client, township=None):  # noqa: ANN001
        seen.append(township)
        return site

    monkeypatch.setattr(cli, "resolve_step", fake)
    monkeypatch.setattr(cli, "get_secret", lambda name: None)
    r = runner.invoke(app, ["resolve", "--lot", str(tmp_path)])
    assert r.exit_code == 0 and seen == [None]
    monkeypatch.setattr(cli, "get_secret", lambda name: "k")
    r = runner.invoke(app, ["resolve", "--lot", str(tmp_path)])
    assert seen[1] is not None and "DLS 1-2-3-W5" in r.output


def test_run_skips_check_without_options_but_refuses_with_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import slopepack.cli as cli

    calls: list[str] = []
    site = {
        "parcel": {"roll_number": "1"},
        "footprints": [],
        "dls": {"status": "unknown", "reason": "x"},
    }
    monkeypatch.setattr(cli, "resolve_step", lambda *a, **k: calls.append("resolve") or site)
    monkeypatch.setattr(
        cli,
        "dem_step",
        lambda *a, **k: calls.append("dem") or {"items": [], "selected": {"raw_file": "x"}},
    )
    monkeypatch.setattr(
        cli, "clip_step", lambda *a, **k: calls.append("clip") or {"dem": "d", "skipped": False}
    )
    monkeypatch.setattr(
        cli,
        "derive_step",
        lambda *a, **k: calls.append("derive") or {"skipped": False, "notes": []},
    )
    monkeypatch.setattr(
        cli,
        "package_step",
        lambda *a, **k: calls.append("package") or {"skipped": False, "notes": []},
    )
    r = runner.invoke(app, ["run", "--lot", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert calls == ["resolve", "dem", "clip", "derive", "package"]
    assert "check (skipped" in r.output
    (tmp_path / "options.gpkg").write_bytes(b"x")
    calls.clear()
    r = runner.invoke(app, ["run", "--lot", str(tmp_path)])
    assert r.exit_code == 1 and "check" in r.output and "not implemented" in r.output
    assert calls == []
