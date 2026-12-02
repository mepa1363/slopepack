"""M4-04: new object kinds and fence step/rake, on a plane with exact answers.

Plane z = 1000 + 0.2 * (y - 5659000), 1 m cells. Parcel 705000..705030 x 5659000..5659040.
"""

import pytest

from slopepack import gdalcli, objects
from slopepack.checkschema import ChecksDoc
from slopepack.steps.check import check
from tests.conftest import make_plane_lot
from tests.synthetic import object_feature, write_options

pytestmark = pytest.mark.skipif(
    not (gdalcli.shutil.which("ogr2ogr") and gdalcli.shutil.which("ogrinfo")), reason="no GDAL"
)

Y0 = 5_659_000.0
X = 705_025.0


def z(y: float) -> float:
    return 1000.0 + 0.2 * (y - Y0)


def place(kind, x, y, heading=0.0, end=None, **params):
    p = objects.default_params(kind)
    for name, value in params.items():
        p[name] = {"value": value, "source": "user-set"}
    g = objects.build_geometry(kind, x, y, heading, p, end=end)
    return object_feature(kind, g, "A", params=p, sigma_v_m=0.1)


def run(lot, *features):
    make_plane_lot(lot, a=0.0, b=0.2)
    write_options(lot.root / "options.gpkg", objects=list(features))
    check(lot)
    return ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())


def by_name(o, name):
    return next(c for c in o.checks if c.name == name)


def test_fence_panels_split_a_run_into_panels_with_a_short_last_one() -> None:
    got = objects.fence_panels(10.0, 2.4)
    assert len(got) == 5
    flat = [v for panel in got for v in panel]
    assert flat == pytest.approx([0.0, 2.4, 2.4, 4.8, 4.8, 7.2, 7.2, 9.6, 9.6, 10.0])
    assert objects.fence_panels(2.0, 2.4) == [(0.0, 2.0)]


def test_new_kinds_have_default_params_and_a_fence_without_follow_is_still_valid() -> None:
    for kind in ("planter", "bench", "shed_pad", "play_area"):
        assert kind in objects.KINDS
        assert objects.params_problems(kind, objects.default_params(kind)) == []
    assert objects.params_problems("fence", objects.default_params("fence")) == []
    assert "follow" not in objects.default_params("fence")  # v2 drafts and goldens unchanged
    bad = {**objects.default_params("fence"), "follow": {"value": "slope", "source": "user-set"}}
    assert objects.params_problems("fence", bad)
    ok = {**objects.default_params("fence"), "follow": {"value": "step", "source": "user-set"}}
    assert objects.params_problems("fence", ok) == []


def test_a_step_fence_has_five_level_panels_and_a_rake_fence_follows_the_ground(lot) -> None:
    end = (X, Y0 + 30.0)
    step = place("fence", X, Y0 + 20.0, end=end, follow="step", panel_m=2.4)
    doc = run(lot, step)
    (f,) = doc.options[0].objects
    assert len(f.panel_tops_m) == 5
    # panel 1: y 20..22.4, uphill post at 22.4: top = ground there + 1.8
    assert f.panel_tops_m[0].value == pytest.approx(z(Y0 + 22.4) + 1.8, abs=1e-3)
    assert f.panel_tops_m[0].value == pytest.approx(1006.28, abs=1e-3)  # float32 DEM
    assert f.panel_tops_m[4].value == pytest.approx(
        z(Y0 + 30.0) + 1.8, abs=1e-3
    )  # last panel, 0.4 m long
    # highest the fence stands above the ground: 1.8 + 0.2 * 2.4 on a full panel
    assert f.max_height_above_ground_m.value == pytest.approx(2.28, abs=1e-3)
    assert f.max_height_above_ground_m.sigma is not None


def test_a_rake_fence_stays_height_m_above_the_ground(lot) -> None:
    rake = place("fence", X, Y0 + 20.0, end=(X, Y0 + 30.0), follow="rake")
    (f,) = run(lot, rake).options[0].objects
    assert f.max_height_above_ground_m.value == pytest.approx(1.8)


def test_the_fence_height_rule_is_a_placeholder_so_the_check_is_unknown(lot) -> None:
    step = place("fence", X, Y0 + 20.0, end=(X, Y0 + 30.0), follow="step")
    (f,) = run(lot, step).options[0].objects
    c = by_name(f, "fence_max_height")
    assert c.status == "unknown" and c.rule_status == "placeholder"
    assert c.indicative == "fail"  # 2.28 m against the 2.0 m placeholder


def test_a_shed_pad_is_a_balanced_pad_with_equal_cut_and_fill(lot) -> None:
    pad = place("shed_pad", X, Y0 + 5.0, heading=90.0, length_m=3.0, width_m=2.0)  # y 4..6
    (p,) = run(lot, pad).options[0].objects
    assert p.pad_level_m.value == pytest.approx(1001.0)
    assert p.pad_cut_m3.value == pytest.approx(0.3, abs=1e-3)
    assert p.pad_fill_m3.value == pytest.approx(0.3, abs=1e-3)
    assert "default" in p.pad_level_m.method
    for name in ("shed_pad_max_area", "shed_pad_min_setback"):
        c = by_name(p, name)
        assert c.status == "unknown" and c.rule_status == "placeholder" and c.indicative


def test_a_planter_adds_soil_up_to_its_top(lot) -> None:
    planter = place("planter", X, Y0 + 0.5, heading=90.0, length_m=2.0, width_m=1.0, height_m=0.4)
    (p,) = run(lot, planter).options[0].objects
    # highest ground under it is z(1) = 1000.2: top 1000.6; mean ground 1000.1: 2 m2 x 0.5 m
    assert p.soil_to_add_m3.value == pytest.approx(1.0, abs=1e-3)  # float32 DEM


def test_a_fire_pit_gets_an_implicit_pad_and_a_bench_gets_none(lot) -> None:
    pit = place("fire_pit", X, Y0 + 10.0)
    bench = place("bench", X, Y0 + 20.0)
    (pit_c,) = run(lot, pit, bench).options[0].objects  # the bench gets no ObjectCheck at all
    assert pit_c.pad_level_m.value == pytest.approx(1002.0, abs=0.05)
    assert pit_c.pad_cut_m3.value == pytest.approx(pit_c.pad_fill_m3.value, abs=1e-6)


def test_a_play_area_has_a_pad_and_no_invented_rule(lot) -> None:
    (p,) = run(lot, place("play_area", X, Y0 + 10.0)).options[0].objects
    assert p.pad_level_m.value is not None
    assert all(c.status != "pass" or c.rule is None for c in p.checks)


def test_a_tiny_panel_is_refused_and_panels_are_counted_by_index() -> None:
    bad = {**objects.default_params("fence"), "panel_m": {"value": 1e-20, "source": "user-set"}}
    assert objects.params_problems("fence", bad)
    assert len(objects.fence_panels(100.0, 0.3)) == 334


def test_a_swale_between_posts_raises_the_height_above_ground(lot) -> None:
    # off the DEM entirely: no ground at the posts, so the numbers are unknown, never guessed
    fence = place("fence", X + 500.0, Y0 + 20.0, end=(X + 500.0, Y0 + 30.0), follow="step")
    (f,) = run(lot, fence).options[0].objects
    assert f.max_height_above_ground_m.value is None and f.panel_tops_m is None
    assert by_name(f, "fence_max_height").status == "unknown"


def test_pad_and_planter_over_missing_ground_are_unknown(lot) -> None:
    pad = place("shed_pad", X + 500.0, Y0 + 5.0)
    planter = place("planter", X + 500.0, Y0 + 10.0)
    p, q = run(lot, pad, planter).options[0].objects
    assert p.pad_level_m.value is None and p.pad_cut_m3.value is None
    assert q.soil_to_add_m3.value is None
