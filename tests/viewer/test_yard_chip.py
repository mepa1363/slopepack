"""M2-07: the Solid TruthChip draws the model's text, badge and italics in a real browser."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_the_mounted_chip_reads_and_looks_as_specified() -> None:
    data = run_case("chip", viewport=(600, 300))
    designed, previewed = data["out"]
    assert designed == {"text": "3.6 m³ (3.1–4.1)", "badge": "D", "italic": "normal"}
    assert previewed == {"text": "~3.6 m³", "badge": "~", "italic": "italic"}
    assert data["label"] == "Your design: 3.6 m³ (3.1–4.1)"
    assert (data["closed"], data["open"]) == ("false", "true")
    assert data["popover"] == [
        "Status",
        "Your design",
        "Source",
        "Design",
        "Method",
        "cut and fill",
    ]
    assert data["controls"] is True
