"""Solar position by the NOAA algorithm (Meeus, as the NOAA Solar Calculator spreadsheet).

The reference the Yard Designer sun is checked against (spec §8.4, M2-05).
`solar_position` gives the geometric altitude (no refraction); `apparent_altitude` adds NOAA's
refraction formula. suncalc 2.x reports the apparent altitude, so the two are compared on that.
Azimuth is degrees clockwise from true north. All times are aware datetimes; the caller converts
local clock time to UTC (never the device time zone: the yard is in America/Edmonton).

Accuracy of the algorithm is about 0.01 degrees for 1900-2100; the stated uncertainty of the sun
vector is not the limit of any yard number.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

CALGARY = (51.0447, -114.0719)  # latitude, longitude (degrees, east positive)


def _julian_day(when: datetime) -> float:
    if when.tzinfo is None:
        raise ValueError("solar_position needs a timezone-aware datetime")
    return when.timestamp() / 86400.0 + 2440587.5


def _sun_terms(jd: float) -> tuple[float, float]:
    """(declination in radians, equation of time in minutes) at Julian day jd."""
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (
        math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
        + math.sin(3 * mr) * 0.000289
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    apparent = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = math.radians(eps0 + 0.00256 * math.cos(math.radians(omega)))
    declination = math.asin(math.sin(eps) * math.sin(math.radians(apparent)))
    y = math.tan(eps / 2.0) ** 2
    l0r = math.radians(l0)
    eqtime = 4.0 * math.degrees(
        y * math.sin(2 * l0r)
        - 2.0 * e * math.sin(mr)
        + 4.0 * e * y * math.sin(mr) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r)
        - 1.25 * e * e * math.sin(2 * mr)
    )
    return declination, eqtime


def solar_position(when: datetime, lat: float, lon: float) -> tuple[float, float]:
    """(altitude, azimuth) in degrees: altitude above the horizon, azimuth clockwise from north."""
    decl, eqtime = _sun_terms(_julian_day(when))
    utc = when.astimezone(UTC)
    minutes = utc.hour * 60 + utc.minute + utc.second / 60 + utc.microsecond / 6e7
    true_solar = (minutes + eqtime + 4.0 * lon) % 1440.0
    hour_angle = math.radians(true_solar / 4.0 - 180.0)
    latr = math.radians(lat)
    cos_zen = math.sin(latr) * math.sin(decl) + math.cos(latr) * math.cos(decl) * math.cos(
        hour_angle
    )
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    sin_zen = math.sin(zen)
    if sin_zen < 1e-9:  # the sun is at the zenith or nadir: azimuth is undefined; report south
        return 90.0 - math.degrees(zen), 180.0
    cos_az = (math.sin(latr) * cos_zen - math.sin(decl)) / (math.cos(latr) * sin_zen)
    az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
    azimuth = (az + 180.0) % 360.0 if hour_angle > 0 else (540.0 - az) % 360.0
    return 90.0 - math.degrees(zen), azimuth


def refraction_deg(altitude_deg: float) -> float:
    """Atmospheric refraction in degrees at a geometric altitude (NOAA Solar Calculator formula)."""
    e = altitude_deg
    if e > 85.0:
        return 0.0
    t = math.tan(math.radians(e))
    if e > 5.0:
        arcsec = 58.1 / t - 0.07 / t**3 + 0.000086 / t**5
    elif e > -0.575:
        arcsec = 1735.0 + e * (-518.2 + e * (103.4 + e * (-12.79 + e * 0.711)))
    else:
        arcsec = -20.772 / t
    return arcsec / 3600.0


def apparent_altitude(altitude_deg: float) -> float:
    """The altitude a viewer sees: geometric plus refraction."""
    return altitude_deg + refraction_deg(altitude_deg)


def solar_noon_utc(day: date, lon: float) -> datetime:
    """The instant the sun crosses the meridian on `day`, to the second (equation of time)."""
    guess = datetime(day.year, day.month, day.day, 12, 0, tzinfo=UTC) - timedelta(minutes=4.0 * lon)
    for _ in range(3):
        _, eqtime = _sun_terms(_julian_day(guess))
        guess = datetime(day.year, day.month, day.day, 12, 0, tzinfo=UTC) - timedelta(
            minutes=4.0 * lon + eqtime
        )
    return guess.replace(microsecond=0)


def enu_direction(altitude_deg: float, azimuth_deg: float) -> tuple[float, float, float]:
    """Unit vector from the ground toward the sun in east, north, up."""
    alt, az = math.radians(altitude_deg), math.radians(azimuth_deg)
    return (math.sin(az) * math.cos(alt), math.cos(az) * math.cos(alt), math.sin(alt))


# The three study dates of the yard (UI guide 5.10) and their Calgary offsets from UTC (hours).
_STUDY_DATES = ((date(2026, 6, 21), -6), (date(2026, 9, 21), -6), (date(2026, 12, 21), -7))


def fixture_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    lat, lon = CALGARY
    for day, offset in _STUDY_DATES:
        for local_hour in range(6, 22):
            utc = datetime(day.year, day.month, day.day, local_hour, tzinfo=UTC) - timedelta(
                hours=offset
            )
            alt, az = solar_position(utc, lat, lon)
            rows.append(
                {
                    "date": day.isoformat(),
                    "local_hour": local_hour,
                    "utc": utc.isoformat().replace("+00:00", "Z"),
                    "altitude_deg": round(alt, 4),
                    "apparent_altitude_deg": round(apparent_altitude(alt), 4),
                    "azimuth_deg": round(az, 4),
                }
            )
    return rows


def write_fixture(path: Path) -> None:
    lat, lon = CALGARY
    doc = {
        "source": "slopepack.sun (NOAA; altitude_deg geometric, apparent_altitude_deg refracted)",
        "latitude": lat,
        "longitude": lon,
        "rows": fixture_rows(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1) + "\n")


if __name__ == "__main__":
    write_fixture(Path("tests/fixtures/yard/sun/calgary.json"))
