import pytest

from slopepack.geodesy import (
    NAD83_CSRS_GEOGRAPHIC,
    WGS84,
    WORKING_CRS,
    DatumMismatchError,
    VerticalDatum,
    require_single_datum,
    to_working_crs,
    vertical_datum_from_crs,
)


def test_working_crs_is_nad83_csrs_utm11() -> None:
    from pyproj import CRS

    crs = CRS.from_user_input(WORKING_CRS)
    assert crs.to_epsg() == 2955
    assert crs.is_projected
    assert "UTM zone 11N" in crs.name


def test_central_meridian_maps_to_false_easting() -> None:
    # UTM zone 11 central meridian is 117 W: easting is exactly 500000 there.
    x, _ = to_working_crs(-117.0, 51.0, NAD83_CSRS_GEOGRAPHIC)
    assert x == pytest.approx(500_000.0, abs=1e-6)


def test_northing_on_equator_is_zero() -> None:
    _, y = to_working_crs(-117.0, 0.0, NAD83_CSRS_GEOGRAPHIC)
    assert y == pytest.approx(0.0, abs=1e-6)


def test_calgary_is_east_of_zone_centre() -> None:
    x, y = to_working_crs(-114.07, 51.05, NAD83_CSRS_GEOGRAPHIC)
    assert 700_000 < x < 710_000
    assert 5_650_000 < y < 5_670_000


def test_wgs84_input_differs_from_nad83_csrs_by_about_a_metre() -> None:
    # Guards the assumption in docs/adr/0002: never treat WGS84 and NAD83(CSRS) as equal.
    x1, y1 = to_working_crs(-114.07, 51.05, NAD83_CSRS_GEOGRAPHIC)
    x2, y2 = to_working_crs(-114.07, 51.05, WGS84)
    assert 0.3 < ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5 < 3.0


def test_single_datum_passes() -> None:
    assert require_single_datum(["CGVD2013", "CGVD2013"]) is VerticalDatum.CGVD2013


def test_mixed_datums_refused() -> None:
    with pytest.raises(DatumMismatchError, match="CGVD28"):
        require_single_datum(["CGVD2013", "CGVD28"])


def test_non_working_datum_refused() -> None:
    with pytest.raises(DatumMismatchError, match="CGVD2013"):
        require_single_datum(["CGVD28"])


def test_unknown_datum_refused() -> None:
    with pytest.raises(DatumMismatchError, match="unknown"):
        require_single_datum(["CGVD2013", "MSL"])


def test_empty_refused() -> None:
    with pytest.raises(DatumMismatchError):
        require_single_datum([])


def test_plain_string_rejected() -> None:
    with pytest.raises(TypeError):
        require_single_datum("CGVD2013")  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", ["cgvd2013", " CGVD2013"])
def test_case_and_whitespace_variants_refused(bad: str) -> None:
    with pytest.raises(DatumMismatchError):
        require_single_datum([bad])


@pytest.mark.parametrize(
    ("epsg", "datum"),
    [(6647, VerticalDatum.CGVD2013), (9245, VerticalDatum.CGVD2013), (5713, VerticalDatum.CGVD28)],
)
def test_vertical_crs_mapping(epsg: int, datum: VerticalDatum) -> None:
    assert vertical_datum_from_crs(f"EPSG:{epsg}") is datum


def test_unknown_vertical_crs_refused() -> None:
    with pytest.raises(DatumMismatchError):
        vertical_datum_from_crs("EPSG:5703")  # NAVD88


def test_no_silent_ballpark_for_original_nad83() -> None:
    # NAD83 (original) -> CSRS needs the NRCan grid. Without it we must raise, never
    # fall back to a zero shift with ~5 m accuracy.
    from pyproj.exceptions import ProjError

    try:
        to_working_crs(-114.07, 51.05, "EPSG:4269")
    except ProjError:
        return
    from pyproj import Transformer

    t = Transformer.from_crs("EPSG:4269", WORKING_CRS, always_xy=True, allow_ballpark=False)
    assert "ballpark" not in t.description.lower()
