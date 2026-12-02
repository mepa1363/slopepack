"""The shared yard test page runs end to end on the WebGL 2 path, software GL."""

import pytest
from tests.viewer.yardtest import require_built, run_case

pytestmark = pytest.mark.viewer
require_built()


def test_smoke_case_draws_a_green_box_on_webgl2() -> None:
    data = run_case("smoke")
    assert data["backend"] == "webgl2"
    r, g, b = data["centre"]
    assert (r, g, b) == (0, 170, 0), data["centre"]


def test_an_unknown_case_is_an_error_not_a_pass() -> None:
    with pytest.raises(AssertionError, match="no test case named nope"):
        run_case("nope")


def test_stylized_material_is_banded_not_smooth() -> None:
    # M2-02: a lit sphere in the toon material shows at most 3 colours (3 bands, no specular).
    data = run_case("materials")
    assert data["distinctColours"] == 3, data["colours"]
    # the lit band is base #97C173 (151, 193, 115) times the light: it never exceeds it
    r, g, b = data["brightest"]
    assert r <= 151 + 2 and g <= 193 + 2 and b <= 115 + 2 and g > r > b, data["brightest"]
