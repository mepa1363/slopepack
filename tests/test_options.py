import pytest
from shapely.geometry import LineString, Point, box

from slopepack import gdalcli
from slopepack.options import OptionsError, load_options
from tests.synthetic import feature, write_options

GOOD_T = feature(box(0, 0, 10, 8), option="A", level_m=1000.5, surface="patio")
GOOD_W = feature(LineString([(0, 0), (0, 8)]), option="A", type="block")
GOOD_K = feature(box(20, 0, 24, 4), kind="house")


def _load(tmp_path, **kw):
    return load_options(write_options(tmp_path / "options.gpkg", **kw))


def _errors(tmp_path, **kw) -> list[str]:
    with pytest.raises(OptionsError) as e:
        _load(tmp_path, **kw)
    return e.value.problems


def test_valid_file_round_trips_exactly(tmp_path) -> None:
    opts = _load(tmp_path, terraces=[GOOD_T], walls=[GOOD_W], keep=[GOOD_K])
    (t,), (w,), (k,) = opts.terraces, opts.walls, opts.keep
    assert (t.id, t.option, t.level_m, t.surface) == ("A-T1", "A", 1000.5, "patio")
    assert t.geometry.equals_exact(box(0, 0, 10, 8), 1e-3)
    assert (w.id, w.type) == ("A-1", "block") and w.geometry.length == pytest.approx(8.0)
    assert (k.id, k.kind) == ("K1", "house")
    assert len(opts.source_sha256) == 64


def test_ids_follow_fid_order_per_option(tmp_path) -> None:
    ts = [
        feature(box(0, 0, 5, 5), option="B", level_m=1000.0, surface="lawn"),
        feature(box(10, 0, 15, 5), option="A", level_m=1001.0, surface="lawn"),
        feature(box(20, 0, 25, 5), option="B", level_m=1002.0, surface="bed"),
    ]
    opts = _load(tmp_path, terraces=ts)
    assert [t.id for t in opts.terraces] == ["B-T1", "A-T1", "B-T2"]


def test_walls_and_keep_are_optional(tmp_path) -> None:
    opts = _load(tmp_path, terraces=[GOOD_T])
    assert opts.walls == [] and opts.keep == []


def test_missing_file(tmp_path) -> None:
    with pytest.raises(OptionsError, match="not found"):
        load_options(tmp_path / "nope.gpkg")


def test_not_a_geopackage(tmp_path) -> None:
    bad = tmp_path / "options.gpkg"
    bad.write_text("this is not a database")
    with pytest.raises(OptionsError, match="not a readable GeoPackage"):
        load_options(bad)


def test_no_terraces_layer(tmp_path) -> None:
    assert "no `terraces` layer" in " ".join(_errors(tmp_path, walls=[GOOD_W]))


def test_wrong_crs_is_refused_not_reprojected(tmp_path) -> None:
    errs = _errors(tmp_path, terraces=[GOOD_T], srs="EPSG:3776")
    assert any("EPSG:2955" in e and "3776" in e for e in errs)


@pytest.mark.parametrize(
    ("layer", "bad", "text"),
    [
        (
            "terraces",
            feature(LineString([(0, 0), (1, 1)]), option="A", level_m=1.0, surface="lawn"),
            "Polygon",
        ),
        ("keep", feature(Point(1, 1), kind="house"), "Polygon"),
        ("walls", feature(box(0, 0, 1, 1), option="A", type="block"), "LineString"),
    ],
)
def test_wrong_geometry_type(tmp_path, layer, bad, text) -> None:
    kw = {"terraces": [GOOD_T], "walls": [GOOD_W], "keep": [GOOD_K]}
    kw[layer] = [bad]
    errs = _errors(tmp_path, **kw)
    assert any(layer in e and text in e for e in errs)


def test_z_coordinates_are_refused(tmp_path) -> None:
    z = feature(box(0, 0, 4, 4), option="A", level_m=1.0, surface="lawn")
    z["geometry"] = {
        "type": "Polygon",
        "coordinates": [[[0, 0, 5], [4, 0, 5], [4, 4, 5], [0, 0, 5]]],
    }
    assert any("level comes from level_m" in e for e in _errors(tmp_path, terraces=[z]))


def test_invalid_geometry_is_reported_with_the_reason(tmp_path) -> None:
    bow = feature(
        box(0, 0, 1, 1).__class__([(0, 0), (4, 4), (4, 0), (0, 4)]),
        option="A",
        level_m=1.0,
        surface="lawn",
    )
    assert any(
        "terraces fid 1" in e and "Self-intersection" in e
        for e in _errors(tmp_path, terraces=[bow])
    )


@pytest.mark.parametrize(
    ("props", "text"),
    [
        ({"option": "D", "level_m": 1.0, "surface": "lawn"}, "option"),
        ({"option": "A", "level_m": 1.0, "surface": "gravel"}, "surface"),
        ({"option": "A", "level_m": None, "surface": "lawn"}, "level_m"),
        ({"option": "A", "level_m": float("inf"), "surface": "lawn"}, "level_m"),
        ({"option": None, "level_m": 1.0, "surface": "lawn"}, "option"),
    ],
)
def test_bad_terrace_fields(tmp_path, props, text) -> None:
    errs = _errors(tmp_path, terraces=[feature(box(0, 0, 4, 4), **props)])
    assert any(e.startswith("terraces fid 1:") and text in e for e in errs)


def test_bad_wall_and_keep_fields(tmp_path) -> None:
    errs = _errors(
        tmp_path,
        terraces=[GOOD_T],
        walls=[feature(LineString([(0, 0), (0, 8)]), option="A", type="brick")],
        keep=[feature(box(20, 0, 24, 4), kind="shed")],
    )
    assert any(e.startswith("walls fid 1:") and "type" in e for e in errs)
    assert any(e.startswith("keep fid 1:") and "kind" in e for e in errs)


def test_missing_field_column(tmp_path) -> None:
    t = feature(box(0, 0, 4, 4), option="A", level_m=1.0)  # no `surface` column at all
    assert any("surface" in e for e in _errors(tmp_path, terraces=[t]))


def test_overlapping_terraces_of_one_option(tmp_path) -> None:
    a = feature(box(0, 0, 10, 8), option="A", level_m=1000.0, surface="lawn")
    b = feature(box(5, 0, 15, 8), option="A", level_m=1001.0, surface="patio")
    assert any(
        "overlap" in e and "A-T1" in e and "A-T2" in e for e in _errors(tmp_path, terraces=[a, b])
    )
    b2 = feature(box(5, 0, 15, 8), option="B", level_m=1001.0, surface="patio")
    _load(tmp_path, terraces=[a, b2])  # different options may overlap


def test_short_wall_and_wall_without_terrace(tmp_path) -> None:
    short = feature(LineString([(0, 0), (0, 0.2)]), option="A", type="block")
    assert any(
        "shorter than 0.25 m" in e for e in _errors(tmp_path, terraces=[GOOD_T], walls=[short])
    )
    far = feature(LineString([(50, 0), (50, 8)]), option="A", type="block")
    assert any("terrace boundary" in e for e in _errors(tmp_path, terraces=[GOOD_T], walls=[far]))
    other = feature(LineString([(0, 0), (0, 8)]), option="C", type="block")
    assert any(
        "option C has no terraces" in e for e in _errors(tmp_path, terraces=[GOOD_T], walls=[other])
    )


def test_all_problems_are_reported_together(tmp_path) -> None:
    errs = _errors(
        tmp_path,
        terraces=[
            feature(box(0, 0, 4, 4), option="Z", level_m=1.0, surface="lawn"),
            feature(box(10, 0, 14, 4), option="A", level_m=None, surface="lawn"),
        ],
    )
    assert len(errs) >= 2


def test_the_fid_round_trip_is_preserved_by_gdalcli(tmp_path) -> None:
    path = write_options(tmp_path / "o.gpkg", terraces=[GOOD_T, GOOD_T])
    assert [f["id"] for f in gdalcli.read_layer(path, "terraces", preserve_fid=True)] == [1, 2]
    assert gdalcli.list_layers(path) == [("terraces", "Polygon")]
