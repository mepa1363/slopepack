"""M5-01: the restyled correction report, mounted in a browser (Solid, yard tokens)."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_the_report_shows_the_engine_words_and_nothing_else() -> None:
    data = run_case("report", viewport=(520, 480))
    assert data["headline"] == "Cleaned up a closed shape, 4.0 m by 6.0 m."
    assert data["changes"] == ["Smoothed the wobble (up to 0.12 m).", "Squared the corners."]
    assert data["flags"] == ["A corner is 4° off square, so I left it."]
    assert data["buttons"] == ["Use cleaned shape", "Keep my stroke"]
    assert data["pressed"] == [True, False]


def test_the_report_uses_the_yard_tokens_and_keeps_44px_targets() -> None:
    data = run_case("report", viewport=(520, 480))
    assert data["card"]["background"] == "rgb(248, 250, 244)"  # --card
    assert data["card"]["radius"] == "20px"  # --radius-panel
    assert all(h >= 44 for h in data["buttonHeights"]), data["buttonHeights"]
    assert data["flagColor"] == "rgb(154, 91, 14)"  # --warn
