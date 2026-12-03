"""NOAA solar position reference (M2-05, spec §8.4). Calgary 51.0447 N, 114.0719 W.

The Python module is the reference; `viewer/tests/yard/sun.test.ts` checks suncalc against the
fixture this module writes. Both use geometric altitude (no refraction).
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from slopepack.sun import enu_direction, solar_noon_utc, solar_position, write_fixture

LAT, LON = 51.0447, -114.0719
FIXTURE = Path(__file__).parent / "fixtures" / "yard" / "sun" / "calgary.json"


def test_solar_noon_on_the_june_solstice_has_the_known_altitude_and_a_south_sun() -> None:
    noon = solar_noon_utc(datetime(2026, 6, 21, tzinfo=UTC).date(), LON)
    # 13:38 MDT, the NOAA solar calculator's answer to the minute
    assert (noon.hour, noon.minute) == (19, 38)
    alt, az = solar_position(noon, LAT, LON)
    # 90 - 51.0447 + 23.44 (declination at the solstice) = 62.40
    assert alt == pytest.approx(62.40, abs=0.1)
    assert az == pytest.approx(180.0, abs=0.5)


def test_at_18_00_mountain_daylight_time_the_sun_is_in_the_west_north_west() -> None:
    when = datetime(2026, 6, 22, 0, 0, tzinfo=UTC)  # 18:00 MDT on 21 June (UTC-6)
    alt, az = solar_position(when, LAT, LON)
    assert 225 < az < 315, az
    assert alt > 0


def test_the_enu_vector_at_noon_points_south_and_up() -> None:
    noon = solar_noon_utc(datetime(2026, 6, 21, tzinfo=UTC).date(), LON)
    alt, az = solar_position(noon, LAT, LON)
    east, north, up = enu_direction(alt, az)
    assert north < 0 and up > 0
    assert abs(east) < 0.01
    assert east**2 + north**2 + up**2 == pytest.approx(1.0, abs=1e-12)


def test_the_sun_is_below_the_horizon_at_local_midnight_in_december() -> None:
    alt, _ = solar_position(datetime(2026, 12, 22, 7, 0, tzinfo=UTC), LAT, LON)  # 00:00 MST
    assert alt < -20


def test_an_aware_datetime_is_required() -> None:
    with pytest.raises(ValueError, match="timezone"):
        solar_position(datetime(2026, 6, 21, 12, 0), LAT, LON)


def test_the_committed_fixture_is_current(tmp_path: Path) -> None:
    out = tmp_path / "calgary.json"
    write_fixture(out)
    assert json.loads(out.read_text()) == json.loads(FIXTURE.read_text()), (
        "run `uv run python -m slopepack.sun` to rewrite tests/fixtures/yard/sun/calgary.json"
    )


def test_the_fixture_spans_the_three_study_dates_and_working_hours() -> None:
    rows = json.loads(FIXTURE.read_text())["rows"]
    assert {r["date"] for r in rows} == {"2026-06-21", "2026-09-21", "2026-12-21"}
    assert min(r["local_hour"] for r in rows) <= 7 and max(r["local_hour"] for r in rows) >= 19


UTM_FIXTURE = Path(__file__).parent / "fixtures" / "yard" / "sun" / "utm11.json"


def test_the_utm_fixture_matches_pyproj() -> None:
    """The viewer inverts EPSG:2955 itself (viewer/src/yard/render/utm.ts) to get the sun's
    latitude and longitude from the pack origin; this fixture is its reference."""
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:2955", "EPSG:4617", always_xy=True)
    for row in json.loads(UTM_FIXTURE.read_text())["rows"]:
        lon, lat = transformer.transform(row["e"], row["n"])
        assert lat == pytest.approx(row["lat"], abs=1e-9)
        assert lon == pytest.approx(row["lon"], abs=1e-9)


def test_declination_and_equation_of_time_match_meeus_example_25a() -> None:
    """Meeus, Astronomical Algorithms, example 25.a: 1992 October 13, 0h: declination -7.78507
    deg and equation of time 13 min 42.6 s (13.710 min). An independent published value."""
    import math

    from slopepack.sun import _sun_terms

    declination, eqtime = _sun_terms(2448908.5)
    assert math.degrees(declination) == pytest.approx(-7.78507, abs=0.001)
    assert eqtime == pytest.approx(13.710, abs=0.01)


def test_refraction_follows_the_noaa_formula_with_exact_values() -> None:
    from slopepack.sun import apparent_altitude, refraction_deg

    assert refraction_deg(90.0) == 0.0
    assert abs(refraction_deg(45.0) * 3600 - (58.1 - 0.07 + 0.000086)) < 1e-9  # tan 45 = 1
    assert abs(refraction_deg(0.0) * 3600 - 1735.0) < 1e-9
    assert abs(apparent_altitude(45.0) - (45.0 + refraction_deg(45.0))) < 1e-12
