"""Freehand drawing to geometry (ADR 0024): simplify, close, square, snap, with exact answers.

All numbers are EPSG:2955 metres in doubles. A stroke is built in a house frame (x along the
house's main edge) so the expected polygon is known exactly, then rotated into ENU.
"""

import math
import random

import pytest
from shapely.geometry import LineString, Point, Polygon

from slopepack import drawing as d

ORIGIN = (705_000.0, 5_659_000.0)
FRAME_HEADING = 20.0  # the house frame is rotated 20 degrees from ENU: ENU snapping would break
FRAME = d.HouseFrame(origin=ORIGIN, heading_deg=FRAME_HEADING)


def ring_equal(poly: Polygon, expected: list[tuple[float, float]]) -> bool:
    exp = Polygon(expected)
    return poly.symmetric_difference(exp).area < 1e-6 and len(poly.exterior.coords) == len(
        exp.exterior.coords
    )


def frame_rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [FRAME.from_frame(p) for p in [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]


def walk(corners: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    """Points every ``step`` metres along the closed path through ``corners``, corners included."""
    out: list[tuple[float, float]] = []
    for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out


def rotate_about(pts, centre, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [
        (
            centre[0] + c * (x - centre[0]) - s * (y - centre[1]),
            centre[1] + s * (x - centre[0]) + c * (y - centre[1]),
        )
        for x, y in pts
    ]


def noisy_rect_stroke(rotation_deg: float, gap_m: float, noise_m: float = 0.03):
    """A 4 m by 6 m rectangle drawn once round from its first corner, stopping gap_m short."""
    corners = frame_rect(2.0, 1.0, 6.0, 7.0)
    centre = (sum(c[0] for c in corners) / 4, sum(c[1] for c in corners) / 4)
    pts = rotate_about(walk(corners, 0.5), centre, rotation_deg)
    start = pts[0]
    while math.dist(pts[-1], start) <= gap_m:  # lift the pen gap_m short of the start
        pts.pop()
    ux, uy = pts[-1][0] - start[0], pts[-1][1] - start[1]
    scale = gap_m / math.hypot(ux, uy)
    pts.append((start[0] + ux * scale, start[1] + uy * scale))
    rng = random.Random(24)
    return [
        (x + rng.uniform(-noise_m, noise_m), y + rng.uniform(-noise_m, noise_m)) for x, y in pts
    ]


# ---- constants are the ADR's -------------------------------------------------------------------


def test_constants_are_the_adr_values() -> None:
    assert d.SIMPLIFY_TOLERANCE_M == 0.10
    assert d.CLOSE_GAP_M == 0.5
    assert d.SQUARE_TOLERANCE_DEG == 7.5
    assert d.GRID_M == 0.25
    assert d.FLAG_CHANGE_M == 0.25


# ---- the frame ---------------------------------------------------------------------------------


def test_frame_round_trips_exactly_and_axis_one_runs_along_the_heading() -> None:
    p = (705_012.3, 5_659_007.7)
    back = FRAME.from_frame(FRAME.to_frame(p))
    assert back == pytest.approx(p, abs=1e-6)
    x_axis_end = FRAME.from_frame((10.0, 0.0))
    heading = math.degrees(math.atan2(x_axis_end[0] - ORIGIN[0], x_axis_end[1] - ORIGIN[1]))
    assert heading == pytest.approx(FRAME_HEADING, abs=1e-6)


def test_house_frame_from_a_rotated_rectangular_footprint() -> None:
    pts = rotate_about([(0, 0), (12, 0), (12, 8), (0, 8)], (0, 0), 20.0)  # long side at 70 deg
    house = Polygon([(ORIGIN[0] + x, ORIGIN[1] + y) for x, y in pts])
    frame = d.house_frame([house])
    assert frame is not None
    # the long side runs 12 m at 70 degrees clockwise from north (20 degrees below east)
    assert frame.heading_deg == pytest.approx(70.0, abs=1e-6)
    # the origin is a corner of the house
    assert min(math.dist(frame.origin, c) for c in house.exterior.coords) == pytest.approx(
        0.0, abs=1e-6
    )


def test_no_house_means_no_frame() -> None:
    assert d.house_frame([]) is None


# ---- simplify ----------------------------------------------------------------------------------


def test_simplify_drops_a_small_bump_and_keeps_a_large_one_exactly() -> None:
    small = [(0.0, 0.0), (1.0, 0.05), (2.0, 0.0), (3.0, 0.0)]
    assert d.simplify(small, 0.10) == [(0.0, 0.0), (3.0, 0.0)]
    large = [(0.0, 0.0), (1.0, 0.20), (2.0, 0.0), (3.0, 0.0)]
    assert d.simplify(large, 0.10) == [(0.0, 0.0), (1.0, 0.20), (3.0, 0.0)]  # (2, 0) is 0.0995 off


def test_simplify_keeps_the_ends_and_a_deviation_exactly_at_the_tolerance_is_dropped() -> None:
    pts = [(0.0, 0.0), (1.0, 0.10), (2.0, 0.0)]
    assert d.simplify(pts, 0.10) == [(0.0, 0.0), (2.0, 0.0)]


# ---- close -------------------------------------------------------------------------------------


def test_a_gap_of_exactly_half_a_metre_closes_and_more_does_not() -> None:
    base = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)]
    closing = [*base, (0.0, 0.5)]
    ring, gap = d.close(closing)
    assert gap == pytest.approx(0.5)
    assert ring is not None and (0.0, 0.0) in ring
    open_ = [*base, (0.0, 0.5000001)]
    ring, gap = d.close(open_)
    assert ring is None and gap == pytest.approx(0.5000001)


def test_close_does_not_make_a_polygon_from_two_points() -> None:
    ring, _ = d.close([(0.0, 0.0), (0.1, 0.0)])
    assert ring is None


# ---- square ------------------------------------------------------------------------------------


def test_square_turns_edges_within_the_tolerance_to_the_frame_axes() -> None:
    corners = frame_rect(2.0, 1.0, 6.0, 7.0)
    centre = (705_004.0, 5_659_004.0)
    turned = rotate_about(corners, centre, 5.0)
    out, turns = d.square(turned, closed=True, frame=FRAME)
    assert len(turns) == 4
    assert all(abs(t.degrees) == pytest.approx(5.0, abs=1e-6) for t in turns)
    # the result is an exact rectangle in the frame: every edge is along an axis
    f = [FRAME.to_frame(p) for p in out]
    for a, b in zip(f, [*f[1:], f[0]], strict=True):
        assert min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 1e-6


def test_square_leaves_an_edge_ten_degrees_off_alone() -> None:
    turned = rotate_about(frame_rect(2.0, 1.0, 6.0, 7.0), (705_004.0, 5_659_004.0), 10.0)
    out, turns = d.square(turned, closed=True, frame=FRAME)
    assert turns == []
    assert out == turned


def test_square_tolerance_is_inclusive_at_7_5_degrees_and_covers_the_perpendicular() -> None:
    turned = rotate_about(frame_rect(2.0, 1.0, 6.0, 7.0), (705_004.0, 5_659_004.0), 7.5)
    _, turns = d.square(turned, closed=True, frame=FRAME)
    assert len(turns) == 4  # long edges are near the perpendicular axis, short near the main one
    turned = rotate_about(frame_rect(2.0, 1.0, 6.0, 7.0), (705_004.0, 5_659_004.0), 7.6)
    _, turns = d.square(turned, closed=True, frame=FRAME)
    assert turns == []


def test_square_an_open_line_turns_its_edges_and_keeps_it_open() -> None:
    line = rotate_about([(0, 0), (6, 0), (6, 4)], (0, 0), 4.0)
    pts = [FRAME.from_frame(p) for p in line]
    out, turns = d.square(pts, closed=False, frame=FRAME)
    assert len(out) == 3 and len(turns) == 2
    f = [FRAME.to_frame(p) for p in out]
    assert abs(f[0][1] - f[1][1]) < 1e-6 and abs(f[1][0] - f[2][0]) < 1e-6


# ---- snap --------------------------------------------------------------------------------------


def test_grid_snap_is_in_the_house_frame_not_enu() -> None:
    inside = FRAME.from_frame((1.12, 2.13))
    (snapped,), worst = d.snap_to_grid([inside], FRAME)
    assert FRAME.to_frame(snapped) == pytest.approx((1.0, 2.25), abs=1e-6)
    assert worst == pytest.approx(math.hypot(0.12, 0.12), abs=1e-6)
    # an ENU 0.25 m snap would land somewhere else
    enu = (round(inside[0] / 0.25) * 0.25, round(inside[1] / 0.25) * 0.25)
    assert math.dist(enu, snapped) > 0.01


def test_snap_to_references_moves_close_vertices_onto_the_line_and_names_it() -> None:
    lot_line = LineString([(0.0, 0.0), (20.0, 0.0)])
    refs = [d.Reference("the lot line", lot_line)]
    pts = [(1.0, 0.12), (4.0, 0.12), (4.0, 3.0), (1.0, 3.0)]
    out, moves = d.attach(pts, refs, closed=True)
    assert out[0] == pytest.approx((1.0, 0.0)) and out[1] == pytest.approx((4.0, 0.0))
    assert out[2] == (4.0, 3.0)
    assert [(m.to, round(m.distance_m, 6)) for m in moves] == [("the lot line", 0.12)] * 2


def test_snap_to_references_leaves_far_vertices_alone() -> None:
    refs = [d.Reference("the lot line", LineString([(0.0, 0.0), (20.0, 0.0)]))]
    pts = [(1.0, d.ATTACH_M + 0.01), (4.0, 1.0), (4.0, 3.0)]
    out, moves = d.attach(pts, refs, closed=True)
    assert out == pts and moves == []


# ---- the whole pipeline, with the ADR's exact answers -------------------------------------------


def test_noisy_rectangle_with_a_gap_and_five_degrees_comes_back_exactly_4_by_6_and_square() -> None:
    stroke = noisy_rect_stroke(rotation_deg=5.0, gap_m=0.3)
    result = d.clean_stroke(stroke, frame=FRAME)
    assert isinstance(result.geometry, Polygon)
    assert result.closed
    assert ring_equal(result.geometry, frame_rect(2.0, 1.0, 6.0, 7.0))
    assert result.geometry.area == pytest.approx(24.0, abs=1e-6)
    # every edge lies along a frame axis
    f = [FRAME.to_frame(p) for p in list(result.geometry.exterior.coords)[:-1]]
    for a, b in zip(f, [*f[1:], f[0]], strict=True):
        assert min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 1e-6
    r = result.report
    assert r.closed and r.gap_m == pytest.approx(0.3, abs=0.1)
    assert len(r.squared_edges) == 4
    assert r.simplify_tolerance_m == 0.10 and r.points_dropped > 10
    assert r.snap_max_m > 0.0
    assert r.headline.endswith("We cleaned the edges.")


def test_a_stroke_ten_degrees_off_is_not_squared() -> None:
    stroke = noisy_rect_stroke(rotation_deg=10.0, gap_m=0.3)
    result = d.clean_stroke(stroke, frame=FRAME)
    assert result.report.squared_edges == []
    assert result.closed
    assert "square" not in " ".join(c.step for c in result.report.corrections)


def test_a_gap_of_0_6_m_stays_open_and_is_a_line() -> None:
    stroke = noisy_rect_stroke(rotation_deg=5.0, gap_m=0.6)
    result = d.clean_stroke(stroke, frame=FRAME)
    assert not result.closed
    assert isinstance(result.geometry, LineString)
    assert result.report.gap_m == pytest.approx(0.6, abs=0.1)
    assert result.allowed_kinds == ("fence",)


def test_closed_shapes_allow_every_polygon_kind_and_not_a_fence() -> None:
    result = d.clean_stroke(noisy_rect_stroke(5.0, 0.3), frame=FRAME)
    assert result.allowed_kinds == ("deck", "pergola", "fire_pit", "planting")


def test_a_polygon_kind_with_an_open_stroke_is_refused_in_words() -> None:
    with pytest.raises(d.DrawingError) as err:
        d.clean_stroke(noisy_rect_stroke(5.0, 0.6), frame=FRAME, want="polygon")
    assert "0.6" in str(err.value) and err.value.code == "not_closed"


def test_the_headline_gives_the_raw_width_in_metres_to_one_decimal() -> None:
    # exactly 2.6 m by 4.0 m, on the frame axes, no noise, started at a corner
    corners = frame_rect(1.0, 1.0, 3.6, 5.0)
    stroke = [*walk(corners, 0.5), corners[0]]
    result = d.clean_stroke(stroke, frame=FRAME)
    assert result.report.headline == "Your sketch is 2.6 m wide. We cleaned the edges."
    assert result.report.sketch_width_m == pytest.approx(2.6, abs=1e-6)
    # 3.6 snaps to 3.5: the corners moved 0.10 m, and the report says so
    assert result.report.snap_max_m == pytest.approx(0.10, abs=1e-6)


def test_an_already_clean_stroke_is_reported_as_kept_as_drawn() -> None:
    corners = frame_rect(1.0, 1.0, 3.5, 5.0)
    stroke = [*walk(corners, 0.5), corners[0]]
    result = d.clean_stroke(stroke, frame=FRAME)
    assert result.report.headline == "Your sketch is 2.5 m wide. We kept it as drawn."
    assert result.report.total_change_m < 1e-6
    assert result.report.flags == []


def test_a_large_change_is_flagged_in_words() -> None:
    # a long thin shape: turning a 6.5 degree edge about its midpoint moves its ends over 0.25 m
    corners = rotate_about(frame_rect(1.0, 1.0, 9.0, 2.0), FRAME.from_frame((5.0, 1.5)), 6.5)
    stroke = [*walk(corners, 0.5), corners[0]]
    result = d.clean_stroke(stroke, frame=FRAME)
    assert result.report.squared_edges
    assert any("0.25" in f for f in result.report.flags)
    assert result.report.total_change_m > d.FLAG_CHANGE_M


def test_the_report_records_every_correction_with_its_size() -> None:
    result = d.clean_stroke(noisy_rect_stroke(5.0, 0.3), frame=FRAME)
    steps = [c.step for c in result.report.corrections]
    assert steps == ["simplify", "close", "square", "snap"]
    assert all(c.words and c.size_m >= 0.0 for c in result.report.corrections)
    as_json = result.report.to_dict()
    assert as_json["headline"] == result.report.headline
    assert [c["step"] for c in as_json["corrections"]] == steps


def test_cleaning_is_deterministic() -> None:
    a = d.clean_stroke(noisy_rect_stroke(5.0, 0.3), frame=FRAME)
    b = d.clean_stroke(noisy_rect_stroke(5.0, 0.3), frame=FRAME)
    assert a.geometry.equals_exact(b.geometry, 0.0)
    assert a.report.to_dict() == b.report.to_dict()


def test_keep_raw_changes_nothing_but_closing() -> None:
    stroke = noisy_rect_stroke(5.0, 0.3)
    result = d.clean_stroke(stroke, frame=FRAME, cleanup=False)
    assert result.closed and isinstance(result.geometry, Polygon)
    assert [c.step for c in result.report.corrections] == ["close"]
    assert len(result.geometry.exterior.coords) - 1 == len(stroke)
    assert result.report.headline.endswith("We kept your stroke as you drew it.")


def test_no_house_means_no_squaring_and_the_report_says_why() -> None:
    corners = [(10.0, 10.0), (14.0, 10.0), (14.0, 16.0), (10.0, 16.0)]
    stroke = [*walk(corners, 0.5), corners[0]]
    result = d.clean_stroke(stroke, frame=None)
    assert result.report.squared_edges == []
    assert any("house" in c.words for c in result.report.corrections)
    assert result.geometry.area == pytest.approx(24.0, abs=1e-6)


def test_references_snap_the_cleaned_shape_to_the_lot_line() -> None:
    # a 3 m by 2 m shape whose lower edge is 0.1 m from a lot line that is off the grid
    line = LineString([FRAME.from_frame((0.0, 1.02)), FRAME.from_frame((20.0, 1.02))])
    corners = frame_rect(2.0, 1.12, 5.0, 3.0)
    stroke = [*walk(corners, 0.5), corners[0]]
    result = d.clean_stroke(stroke, frame=FRAME, references=[d.Reference("the lot line", line)])
    lower = sorted(FRAME.to_frame(p)[1] for p in list(result.geometry.exterior.coords)[:-1])[:2]
    assert lower == pytest.approx([1.02, 1.02], abs=1e-6)
    assert result.report.attached and result.report.attached[0].to == "the lot line"
    assert "lot line" in " ".join(c.words for c in result.report.corrections)


def test_too_few_points_too_small_and_non_finite_are_refused() -> None:
    with pytest.raises(d.DrawingError) as e1:
        d.clean_stroke([(0.0, 0.0), (1.0, 1.0)], frame=FRAME)
    assert e1.value.code == "too_few_points"
    tiny = [(0.0, 0.0), (0.2, 0.0), (0.2, 0.2), (0.0, 0.2), (0.0, 0.0)]
    with pytest.raises(d.DrawingError) as e2:
        d.clean_stroke(tiny, frame=FRAME)
    assert e2.value.code == "too_small"
    with pytest.raises(d.DrawingError) as e3:
        d.clean_stroke([(0.0, 0.0), (math.nan, 1.0), (2.0, 2.0)], frame=FRAME)
    assert e3.value.code == "bad_point"


def test_a_figure_eight_is_refused() -> None:
    bow = [(0.0, 0.0), (4.0, 4.0), (4.0, 0.0), (0.0, 4.0), (0.0, 0.3)]
    with pytest.raises(d.DrawingError) as err:
        d.clean_stroke(bow, frame=None)
    assert err.value.code == "crosses_itself"


# ---- sizes for the object ----------------------------------------------------------------------


def test_drawn_size_of_a_rectangle_is_its_exact_length_and_width_and_heading() -> None:
    poly = Polygon(frame_rect(2.0, 1.0, 6.0, 7.0))
    size = d.drawn_size(poly)
    assert size.length_m == pytest.approx(6.0, abs=1e-6)
    assert size.width_m == pytest.approx(4.0, abs=1e-6)
    assert size.heading_deg == pytest.approx(110.0, abs=1e-6)  # the long side, mod 180
    x0, y0, x1, y1 = poly.bounds  # the 4 by 6 rectangle sits 20 degrees off the axes
    assert size.diameter_m == pytest.approx(max(x1 - x0, y1 - y0), abs=1e-6)


def test_a_straight_stroke_has_a_length_and_no_width() -> None:
    line = [(float(i), 0.0) for i in range(5)]
    result = d.clean_stroke(line, frame=None, want="line")
    assert result.report.sketch_width_m == 0.0
    assert result.report.headline == "Your sketch is 4.0 m long. We kept it as drawn."


# ---- review fixes: real City data, overshoot, limits, change measured both ways -----------------


def test_a_multipolygon_house_and_lot_work_like_polygons() -> None:
    """The City's parcel and footprints arrive as MultiPolygon (steps/resolve.py)."""
    from shapely.geometry import MultiPolygon

    pts = rotate_about([(0, 0), (12, 0), (12, 8), (0, 8)], (0, 0), 20.0)
    house = Polygon([(ORIGIN[0] + x, ORIGIN[1] + y) for x, y in pts])
    assert d.house_frame([MultiPolygon([house])]) is not None
    assert d.house_frame([MultiPolygon([house])]).heading_deg == pytest.approx(  # type: ignore[union-attr]
        d.house_frame([house]).heading_deg,  # type: ignore[union-attr]
        abs=1e-9,
    )
    lot = MultiPolygon([Polygon([(0, 0), (20, 0), (20, 20), (0, 20)])])
    inside = [(1.0, 0.12), (4.0, 0.12), (4.0, 3.0), (1.0, 3.0)]  # 0.12 m inside the lot line
    out, moves = d.attach(inside, [d.Reference("the lot line", lot)], closed=True)
    assert out[0] == pytest.approx((1.0, 0.0)) and len(moves) == 2


def overshoot_stroke(seed: int, along_first_edge: bool, noise_m: float = 0.03):
    """From corner A round the 4 m by 6 m frame rectangle and 0.3 m past A."""
    corners = frame_rect(2.0, 1.0, 6.0, 7.0)
    pts = [*walk(corners, 0.5), corners[0]]
    a, b, d_ = corners[0], corners[1], corners[3]
    target = b if along_first_edge else (2 * a[0] - d_[0], 2 * a[1] - d_[1])  # on, or past, A
    u = (target[0] - a[0], target[1] - a[1])
    scale = 0.3 / math.hypot(*u)
    pts.append((a[0] + u[0] * scale, a[1] + u[1] * scale))
    rng = random.Random(seed)
    return [
        (x + rng.uniform(-noise_m, noise_m), y + rng.uniform(-noise_m, noise_m)) for x, y in pts
    ]


@pytest.mark.parametrize("along_first_edge", [True, False])
def test_a_stroke_that_overshoots_its_start_still_comes_back_as_the_exact_rectangle(
    along_first_edge: bool,
) -> None:
    for seed in range(40):
        result = d.clean_stroke(overshoot_stroke(seed, along_first_edge), frame=FRAME)
        assert result.closed, seed
        assert ring_equal(result.geometry, frame_rect(2.0, 1.0, 6.0, 7.0)), seed  # type: ignore[arg-type]


def test_an_overshoot_is_reported_as_ignored_points() -> None:
    result = d.clean_stroke(overshoot_stroke(1, True), frame=FRAME)
    close = next(c for c in result.report.corrections if c.step == "close")
    assert "Ignored the last" in close.words and "past your start" in close.words


def test_a_path_over_the_length_limit_is_refused() -> None:
    zigzag = [(0.0 if i % 2 else 300.0, float(i)) for i in range(10)]  # 9 legs of about 300 m
    with pytest.raises(d.DrawingError) as err:
        d.clean_stroke(zigzag, frame=None)
    assert err.value.code == "too_long"


def test_the_reported_change_counts_a_corner_pushed_out_from_the_stroke() -> None:
    """A stroke whose squaring moves a corner far from every raw point still reports it."""
    stroke = [FRAME.from_frame(p) for p in [(0, 0), (6, 0.6), (6.3, 2.6), (0, 2.0), (0, 0.1)]]
    result = d.clean_stroke(stroke, frame=FRAME)
    to_result = max(result.geometry.boundary.distance(Point(p)) for p in stroke)
    assert result.report.total_change_m >= to_result - 1e-9
    assert result.report.total_change_m > 0.0
