"""M5-01: the restyled correction report, mounted in a browser (Solid, yard tokens)."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_the_report_shows_the_engine_words_and_nothing_else() -> None:
    data = run_case("report", viewport=(520, 480))
    assert data["headline"] == "Your sketch is 4.1 m wide. We cleaned the edges."
    assert len(data["changes"]) == 4
    assert data["changes"][1].startswith("Closed a 0.22 m gap")
    assert data["flags"] == []
    assert data["canBe"] == ["This can be a deck, pergola, fire pit or planting bed."]
    assert data["buttons"] == ["Use cleaned shape", "Keep my stroke"]
    assert data["pressed"] == [True, False]


def test_the_report_uses_the_yard_tokens_and_keeps_44px_targets() -> None:
    data = run_case("report", viewport=(520, 480))
    assert data["card"]["background"] == "rgb(248, 250, 244)"  # --card
    assert data["card"]["radius"] == "20px"  # --radius-panel
    assert all(h >= 44 for h in data["buttonHeights"]), data["buttonHeights"]
