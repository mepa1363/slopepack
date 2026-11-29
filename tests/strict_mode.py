"""Clean-checkout guard, loaded by tests/conftest.py as pytest hooks.

CI sets SLOPEPACK_STRICT_TESTS=1. A skipped test then fails, unless it carries
`@pytest.mark.optional_tool`, and the run aborts when WhiteboxTools or the vertical grids are
missing. Do not set the variable locally for a partial run: the tool check applies to every run.
Outside strict mode the missing tools are listed in the pytest header instead.
"""

import os

import pytest

__all__ = [
    "pytest_make_collect_report",
    "pytest_report_header",
    "pytest_runtest_makereport",
    "pytest_sessionstart",
]


def _strict() -> bool:
    return os.environ.get("SLOPEPACK_STRICT_TESTS") == "1"


def _missing_tools() -> list[str]:
    from slopepack import grids, wbt

    missing = []
    if not wbt.binary_path().exists():
        missing.append("WhiteboxTools missing: run `uv run python -m slopepack.wbt fetch`")
    if not all((grids.cache_dir() / n).exists() for n in grids.PINNED_SHA256):
        missing.append("Vertical grids missing: run `uv run python -m slopepack.grids fetch`")
    return missing


def _reason(longrepr: object) -> str:
    return str(longrepr[-1]) if isinstance(longrepr, tuple) else str(longrepr)


def pytest_report_header(config: pytest.Config) -> list[str]:
    return [f"slopepack: {m}" for m in _missing_tools()]


def pytest_sessionstart(session: pytest.Session) -> None:
    if _strict() and (missing := _missing_tools()):
        raise pytest.UsageError("; ".join(missing))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    rep = yield
    if (
        _strict()
        and rep.skipped
        and not hasattr(rep, "wasxfail")
        and item.get_closest_marker("optional_tool") is None
    ):
        rep.outcome = "failed"
        rep.longrepr = f"Skipped in strict mode (SLOPEPACK_STRICT_TESTS=1): {_reason(rep.longrepr)}"
    return rep


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector: pytest.Collector):
    """A module-level skip (e.g. importorskip) must fail in strict mode too."""
    rep = yield
    if _strict() and rep.skipped:
        rep.outcome = "failed"
        rep.longrepr = f"Skipped in strict mode (SLOPEPACK_STRICT_TESTS=1): {_reason(rep.longrepr)}"
    return rep
