"""The NOAA day length the TypeScript sun-hours test pins (M4-10): Calgary on 2026-06-21."""

from datetime import UTC, datetime, timedelta

from slopepack import sun

LAT, LON = 51.0447, -114.0719
SUNRISE_GEOMETRIC_DEG = -0.833  # refraction 0.567 + half the disc 0.267


def _day_length_hours() -> float:
    t0 = datetime(2026, 6, 21, 6, 0, tzinfo=UTC)  # local midnight, MDT
    lit = [
        m
        for m in range(1441)
        if sun.solar_position(t0 + timedelta(minutes=m), LAT, LON)[0] > SUNRISE_GEOMETRIC_DEG
    ]
    return (lit[-1] - lit[0]) / 60.0


def test_noaa_day_length_matches_the_viewer_constant() -> None:
    # viewer/tests/yard/sunhours.test.ts NOAA_DAY_H = 16.55 (993 minutes)
    assert abs(_day_length_hours() - 16.55) < 1 / 60  # minute resolution
