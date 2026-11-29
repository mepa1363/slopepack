"""The strict-mode guard turns skips into failures, except for explicitly optional tools."""

import pytest

pytest_plugins = ["pytester"]

CONFTEST = "from tests.strict_mode import *  # noqa: F403\n"


@pytest.fixture
def strict(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("SLOPEPACK_STRICT_TESTS", "1")
    monkeypatch.setattr("tests.strict_mode._missing_tools", lambda: [])
    pytester.makeconftest(CONFTEST)
    return pytester


def test_skipif_fails_in_strict_mode(strict: pytest.Pytester) -> None:
    strict.makepyfile("import pytest\n@pytest.mark.skipif(True, reason='x')\ndef test_a(): pass\n")
    strict.runpytest_inprocess().assert_outcomes(errors=1)


def test_module_level_importorskip_fails_in_strict_mode(strict: pytest.Pytester) -> None:
    strict.makepyfile(
        "import pytest\npytest.importorskip('no_such_module_xyz')\ndef test_a(): pass\n"
    )
    assert strict.runpytest_inprocess().ret != 0


def test_optional_tool_may_skip(strict: pytest.Pytester) -> None:
    strict.makepyfile(
        "import pytest\n@pytest.mark.optional_tool\n@pytest.mark.skipif(True, reason='x')\n"
        "def test_a(): pass\n"
    )
    strict.runpytest_inprocess().assert_outcomes(skipped=1)


def test_xfail_is_not_turned_into_a_failure(strict: pytest.Pytester) -> None:
    strict.makepyfile("import pytest\n@pytest.mark.xfail\ndef test_a(): assert False\n")
    strict.runpytest_inprocess().assert_outcomes(xfailed=1)


def test_skips_are_allowed_outside_strict_mode(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SLOPEPACK_STRICT_TESTS", raising=False)
    pytester.makeconftest(CONFTEST)
    pytester.makepyfile(
        "import pytest\n@pytest.mark.skipif(True, reason='x')\ndef test_a(): pass\n"
    )
    pytester.runpytest_inprocess().assert_outcomes(skipped=1)


def test_strict_mode_aborts_when_tools_are_missing(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SLOPEPACK_STRICT_TESTS", "1")
    monkeypatch.setattr("tests.strict_mode._missing_tools", lambda: ["WhiteboxTools missing"])
    pytester.makeconftest(CONFTEST)
    pytester.makepyfile("def test_a(): pass\n")
    result = pytester.runpytest_inprocess()
    assert result.ret != 0
    result.stderr.fnmatch_lines(["*WhiteboxTools missing*"])
