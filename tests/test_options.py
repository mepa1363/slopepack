import datetime as dt
import hashlib
import os

import pytest
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon, box

from slopepack import gdalcli
from slopepack.options import OptionsError, finite_level, load_options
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
    path = write_options(
        tmp_path / "options.gpkg", terraces=[GOOD_T], walls=[GOOD_W], keep=[GOOD_K]
    )
    # 02:00 UTC is still the previous date in Calgary.
    modified = dt.datetime(2026, 1, 15, 2, tzinfo=dt.UTC).timestamp()
    os.utime(path, (modified, modified))
    opts = load_options(path)
    (t,), (w,), (k,) = opts.terraces, opts.walls, opts.keep
    assert (t.id, t.option, t.level_m, t.surface) == ("A-T1", "A", 1000.5, "patio")
    assert t.geometry.equals_exact(box(0, 0, 10, 8), 1e-3)
    assert (w.id, w.type) == ("A-1", "block") and w.geometry.length == pytest.approx(8.0)
    assert (k.id, k.kind) == ("K1", "house")
    assert opts.source_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert opts.file_date == "2026-01-14"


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
        Polygon([(0, 0), (4, 4), (4, 0), (0, 4)]),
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


def test_all_problems_are_reported_together_with_exact_text(tmp_path) -> None:
    errs = _errors(
        tmp_path,
        terraces=[
            feature(box(0, 0, 4, 4), option="Z", level_m=1.0, surface="lawn"),
            feature(box(10, 0, 14, 4), option="A", level_m=None, surface="lawn"),
        ],
    )
    assert errs == [
        "terraces fid 1: field `option` is 'Z'; allowed: A, B, C",
        "terraces fid 2: field `level_m` is None; it must be a finite number (CGVD2013 m)",
    ]


def test_the_fid_round_trip_is_preserved_by_gdalcli(tmp_path) -> None:
    path = write_options(tmp_path / "o.gpkg", terraces=[GOOD_T, GOOD_T])
    assert [f["id"] for f in gdalcli.read_layer(path, "terraces", preserve_fid=True)] == [1, 2]
    assert gdalcli.list_layers(path) == [("terraces", "Polygon")]


def test_an_empty_terraces_layer_is_refused(tmp_path) -> None:
    path = write_options(tmp_path / "options.gpkg", terraces=[GOOD_T])
    gdalcli.run("ogrinfo", [str(path), "-dialect", "sqlite", "-sql", "DELETE FROM terraces"])
    with pytest.raises(OptionsError) as e:
        load_options(path)
    assert e.value.problems == ["`terraces` layer is empty: draw at least one terrace polygon"]


def test_unsaved_qgis_edits_in_the_wal_file_are_refused(tmp_path) -> None:
    path = write_options(tmp_path / "options.gpkg", terraces=[GOOD_T])
    (tmp_path / "options.gpkg-wal").write_bytes(b"pending edits")
    with pytest.raises(OptionsError, match="unsaved changes"):
        load_options(path)
    (tmp_path / "options.gpkg-wal").write_bytes(b"")  # an empty WAL is fine
    load_options(path)


def test_multipolygon_terraces_holes_and_multipolygon_keep(tmp_path) -> None:
    donut = Polygon(box(0, 0, 10, 10).exterior.coords, [box(4, 4, 6, 6).exterior.coords])
    two = MultiPolygon([box(20, 0, 24, 4), box(30, 0, 34, 4)])
    opts = _load(
        tmp_path,
        terraces=[
            feature(MultiPolygon([donut]), option="A", level_m=1000.0, surface="lawn"),
            feature(two, option="B", level_m=1001.0, surface="bed"),
        ],
        keep=[feature(two, kind="tree")],
    )
    assert opts.terraces[0].geometry.area == pytest.approx(96.0)  # the hole is excluded
    assert opts.terraces[1].geometry.geom_type == "MultiPolygon"
    assert opts.keep[0].geometry.geom_type == "MultiPolygon"


def test_wall_on_the_shared_edge_of_two_same_option_terraces_passes(tmp_path) -> None:
    low = feature(box(0, 0, 10, 8), option="A", level_m=1000.0, surface="lawn")
    high = feature(box(10, 0, 20, 8), option="A", level_m=1001.3, surface="patio")
    wall = feature(LineString([(10, 0), (10, 8)]), option="A", type="block")
    assert len(_load(tmp_path, terraces=[low, high], walls=[wall]).walls) == 1


def test_wall_on_another_options_terrace_edge_is_refused(tmp_path) -> None:
    a = feature(box(0, 0, 10, 8), option="A", level_m=1000.0, surface="lawn")
    b = feature(box(50, 0, 60, 8), option="B", level_m=1001.0, surface="lawn")
    wall = feature(LineString([(0, 0), (0, 8)]), option="B", type="block")  # A's edge, B's tag
    errs = _errors(tmp_path, terraces=[a, b], walls=[wall])
    assert any("not within 0.25 m of a terrace boundary of option B" in e for e in errs)


@pytest.mark.parametrize(("offset", "ok"), [(0.2, True), (0.3, False)])
def test_wall_boundary_tolerance_is_exact(tmp_path, offset: float, ok: bool) -> None:
    wall = feature(LineString([(offset, 0), (offset, 8)]), option="A", type="block")
    if ok:
        _load(tmp_path, terraces=[GOOD_T], walls=[wall])
    else:
        assert any(
            "terrace boundary" in e for e in _errors(tmp_path, terraces=[GOOD_T], walls=[wall])
        )


@pytest.mark.parametrize(("width", "ok"), [(0.0005, True), (0.002, False)])
def test_overlap_tolerance_is_exact(tmp_path, width: float, ok: bool) -> None:
    a = feature(box(0, 0, 10, 8), option="A", level_m=1000.0, surface="lawn")
    b = feature(box(10 - width, 0, 20, 8), option="A", level_m=1001.0, surface="patio")  # 8 m long
    if ok:
        _load(tmp_path, terraces=[a, b])  # 0.004 m2
    else:
        assert any("overlap by 0.02 m2" in e for e in _errors(tmp_path, terraces=[a, b]))


@pytest.mark.parametrize(
    ("value", "expect"),
    [(1000.5, 1000.5), (1000, 1000.0), (float("nan"), None), (float("inf"), None),
     (True, None), ("1000.5", None), (None, None)],
)  # fmt: skip
def test_level_must_be_a_finite_number(value, expect) -> None:
    assert finite_level(value) == expect


def test_null_geometry_and_degenerate_geometry_are_reported_by_fid(tmp_path) -> None:
    nogeom = {
        "type": "Feature",
        "geometry": None,
        "properties": {"option": "A", "level_m": 1.0, "surface": "lawn"},
    }
    errs = _errors(tmp_path, terraces=[GOOD_T, nogeom])
    assert errs == ["terraces fid 2: no geometry"]


def test_layer_and_column_names_match_case_insensitively(tmp_path) -> None:
    path = tmp_path / "o.gpkg"
    gdalcli.write_layers(
        path,
        {"Terraces": [feature(box(0, 0, 4, 4), Option="A", LEVEL_M=1000.0, Surface="lawn")]},
    )
    assert load_options(path).terraces[0].level_m == 1000.0


def test_a_missing_column_names_the_columns_that_exist(tmp_path) -> None:
    t = feature(box(0, 0, 4, 4), option="A", level_m=1.0)
    assert any(
        "column `surface` is missing (found: level_m, option)" in e
        for e in _errors(tmp_path, terraces=[t])
    )


def test_an_entered_wall_height_is_warned_about_and_ignored(tmp_path) -> None:
    w = feature(LineString([(0, 0), (0, 8)]), option="A", type="block", height_m=1.5)
    opts = _load(tmp_path, terraces=[GOOD_T], walls=[w])
    assert opts.warnings == [
        "walls fid 1: a height was entered but is ignored; wall height is derived"
    ]


def test_single_part_multilinestring_walls_are_accepted(tmp_path) -> None:
    w = feature(MultiLineString([[(0, 0), (0, 8)]]), option="A", type="timber")
    assert _load(tmp_path, terraces=[GOOD_T], walls=[w]).walls[0].geometry.length == 8.0


def test_a_wall_of_an_option_whose_terrace_was_rejected_has_no_cascade_error(tmp_path) -> None:
    bad_t = feature(box(0, 0, 10, 8), option="A", level_m=1.0, surface="gravel")
    errs = _errors(tmp_path, terraces=[bad_t], walls=[GOOD_W])
    assert not any("has no terraces" in e for e in errs)
    assert any("surface" in e for e in errs)


def test_messages_name_the_fid_next_to_the_derived_id(tmp_path) -> None:
    a = feature(box(0, 0, 10, 8), option="A", level_m=1000.0, surface="lawn")
    b = feature(box(5, 0, 15, 8), option="A", level_m=1001.0, surface="patio")
    assert any(
        "A-T1 (fid 1) and A-T2 (fid 2) overlap by 40.00 m2" in e
        for e in _errors(tmp_path, terraces=[a, b])
    )
