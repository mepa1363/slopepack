"""House heights and tree candidates from a height raster, against exact synthetic answers.

Heights are metres above the lot's accepted ground (ADR 0022). The rasters here are on
EPSG:2955 so positions need no transform; one test uses a projected native CRS.
"""

import math

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Polygon, box

from slopepack.observation_schema import FILES, SurfaceObservations
from slopepack.pack_structures import build_structures
from slopepack.structures import (
    EDGE_MIXING_PITCH,
    HeightRaster,
    building_heights,
    footprint_mask,
    height_sigma_m,
    read_height_raster,
    tree_candidates,
    tree_search_area,
)

X0, Y0 = 705_000.0, 5_659_100.0  # north-west corner of every synthetic raster


def raster(values: np.ndarray, cell: float = 1.0, accuracy: float | None = 0.1) -> HeightRaster:
    return HeightRaster(
        values=values.astype("float64"),
        transform=from_origin(X0, Y0, cell, cell),
        epsg=2955,
        vertical_accuracy_m=accuracy,
    )


def gable(cell: float) -> tuple[np.ndarray, Polygon]:
    """An 8 m (north-south) by 10 m (east-west) box. Ridge runs east-west, eave 5 m, ridge 8 m.

    Height = 5 + 3 * (1 - |y - 4| / 4) across the 8 m width: uniform from eave to ridge.
    Everything outside the box is 0 (bare ground).
    """
    n = round(30 / cell)
    values = np.zeros((n, n))
    ys = Y0 - (np.arange(n) + 0.5) * cell  # northings of the cell centres
    xs = X0 + (np.arange(n) + 0.5) * cell
    south = Y0 - 20.0  # box spans northings [south, south + 8], eastings [X0 + 10, X0 + 20]
    inside_x = (xs > X0 + 10) & (xs < X0 + 20)
    for r, y in enumerate(ys):
        if south < y < south + 8:
            values[r, inside_x] = 5 + 3 * (1 - abs(y - (south + 4)) / 4)
    return values, box(X0 + 10, south, X0 + 20, south + 8)


def test_gable_percentiles_match_the_adr_answers_on_a_fine_grid() -> None:
    # ADR 0022: lower roof = eave + 0.25 x rise = 5.75 m, upper roof = ridge - 0.05 x rise = 7.85 m
    values, footprint = gable(0.25)
    result = building_heights(footprint, raster(values, cell=0.25))
    assert result.status == "inferred"
    assert result.lower_roof_m == pytest.approx(5.75, abs=0.15)
    assert result.upper_roof_m == pytest.approx(7.85, abs=0.15)
    assert result.cells == 32 * 40


def test_gable_on_one_metre_cells_is_within_the_cell_rise() -> None:
    # 1 m native cells sample the 0.75 m rise per cell coarsely: the error bound is 0.4 m, which
    # is why sigma carries an edge term (docs/adr/0022).
    values, footprint = gable(1.0)
    result = building_heights(footprint, raster(values))
    assert result.cells == 80
    assert result.lower_roof_m == pytest.approx(5.75, abs=0.4)
    assert result.upper_roof_m == pytest.approx(7.85, abs=0.4)


def test_flat_box_has_equal_lower_and_upper_roof() -> None:
    values = np.zeros((30, 30))
    values[5:15, 5:15] = 6.0
    footprint = box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5)
    result = building_heights(footprint, raster(values))
    assert result.lower_roof_m == 6.0
    assert result.upper_roof_m == 6.0
    assert result.median_m == 6.0 and result.max_m == 6.0
    assert result.cells == 100 and result.missing_cells == 0


def test_sigma_is_root_two_accuracy_plus_the_edge_term() -> None:
    assert height_sigma_m(0.1, 1.0) == pytest.approx(math.sqrt(2) * 0.1 + EDGE_MIXING_PITCH * 1.0)
    assert EDGE_MIXING_PITCH == 0.5  # assumed (owner decision); changing it changes every sigma
    assert height_sigma_m(0.1, 1.0) == pytest.approx(0.6414, abs=1e-4)
    # The edge term grows with the cell: a 2 m cell mixes twice as far across a roofline.
    assert height_sigma_m(0.1, 2.0) == pytest.approx(math.sqrt(2) * 0.1 + 1.0)


def test_building_sigma_uses_the_raster_accuracy() -> None:
    values = np.full((30, 30), 6.0)
    result = building_heights(box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5), raster(values, accuracy=0.2))
    assert result.sigma_v_m == pytest.approx(math.sqrt(2) * 0.2 + 0.5)


def test_no_height_raster_is_unknown_with_a_reason() -> None:
    result = building_heights(box(0, 0, 10, 10), None)
    assert result.status == "unknown"
    assert result.basis == "unavailable"
    assert "no DSM" in (result.reason or "")
    assert result.lower_roof_m is None and result.upper_roof_m is None
    assert result.sigma_v_m is None


def test_null_vertical_accuracy_is_unknown_not_a_guessed_sigma() -> None:
    values = np.full((30, 30), 6.0)
    result = building_heights(box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5), raster(values, accuracy=None))
    assert result.status == "unknown"
    assert result.basis == "unavailable"
    assert "vertical accuracy" in (result.reason or "")
    assert result.lower_roof_m is None and result.sigma_v_m is None


def test_footprint_mostly_without_data_is_unknown() -> None:
    values = np.full((30, 30), np.nan)
    values[5:7, 5:15] = 6.0  # 20 of 100 footprint cells have data
    result = building_heights(box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5), raster(values))
    assert result.status == "unknown"
    assert "20 of 100" in (result.reason or "")


def test_footprint_outside_the_raster_is_unknown() -> None:
    result = building_heights(box(0, 0, 10, 10), raster(np.zeros((30, 30))))
    assert result.status == "unknown"
    assert "no cells" in (result.reason or "")


def cone(shape: tuple[int, int], row: int, col: int, peak: float, radius: float) -> np.ndarray:
    rows, cols = np.indices(shape)
    r = np.hypot(rows - row, cols - col)
    return np.where(r < radius, peak * (1 - r / radius), 0.0)


def test_a_five_metre_cone_gives_one_candidate_at_its_cell_with_height_five() -> None:
    values = cone((40, 40), 10, 12, 5.0, 5.0)
    found = tree_candidates(raster(values), np.zeros((40, 40), dtype=bool))
    assert len(found) == 1
    tree = found[0]
    assert tree.height_m == 5.00
    assert tree.x == X0 + 12.5 and tree.y == Y0 - 10.5  # the centre of cell (row 10, col 12)
    assert tree.status == "inferred"
    assert tree.sigma_v_m == pytest.approx(height_sigma_m(0.1, 1.0))
    # Cells at least half the peak height (2.5 m): 21 one-metre cells, r = sqrt(21 / pi).
    assert tree.crown_radius_m == pytest.approx(math.sqrt(21 / math.pi))


def test_two_separate_cones_give_two_candidates() -> None:
    values = np.maximum(cone((40, 40), 10, 10, 5.0, 5.0), cone((40, 40), 30, 30, 8.0, 5.0))
    found = tree_candidates(raster(values), np.zeros((40, 40), dtype=bool))
    assert sorted((round(t.x - X0 - 0.5), round(Y0 - 0.5 - t.y), t.height_m) for t in found) == [
        (10, 10, 5.0),
        (30, 30, 8.0),
    ]


def test_candidates_below_the_minimum_height_are_dropped() -> None:
    values = cone((40, 40), 10, 12, 1.9, 5.0)
    assert tree_candidates(raster(values), np.zeros((40, 40), dtype=bool)) == []
    assert len(tree_candidates(raster(values), np.zeros((40, 40), dtype=bool), min_h=1.5)) == 1


def test_a_peak_inside_a_footprint_is_not_a_tree() -> None:
    values = cone((40, 40), 10, 12, 5.0, 5.0)
    mask = np.zeros((40, 40), dtype=bool)
    mask[8:13, 10:15] = True
    assert tree_candidates(raster(values), mask) == []


def test_a_flat_plateau_is_one_candidate_at_its_centre() -> None:
    values = np.zeros((40, 40))
    values[10:13, 10:13] = 4.0
    found = tree_candidates(raster(values), np.zeros((40, 40), dtype=bool))
    assert len(found) == 1
    assert (found[0].x, found[0].y) == (X0 + 11.5, Y0 - 11.5)  # centre of the 3 x 3 block


def test_a_roof_rim_just_outside_a_slightly_small_footprint_is_not_a_tree() -> None:
    # The City roofline is uncertain by about a metre (clip uses the same margin), so cells
    # within FOOTPRINT_EXCLUSION_M of a footprint are not tree candidates.
    values = np.zeros((40, 40))
    values[10:20, 10:20] = 6.0
    mask = np.zeros((40, 40), dtype=bool)
    mask[11:19, 11:19] = True  # one cell smaller on every side
    assert tree_candidates(raster(values), mask) == []


def test_a_tree_beyond_the_exclusion_margin_is_kept() -> None:
    values = cone((40, 40), 10, 12, 5.0, 5.0)
    mask = np.zeros((40, 40), dtype=bool)
    mask[10, 15] = True  # three cells east of the peak, beyond the one-cell margin
    assert len(tree_candidates(raster(values), mask)) == 1


def test_tree_candidates_refuse_a_raster_without_accuracy() -> None:
    values = cone((40, 40), 10, 12, 5.0, 5.0)
    with pytest.raises(ValueError, match="vertical accuracy"):
        tree_candidates(raster(values, accuracy=None), np.zeros((40, 40), dtype=bool))


def test_footprint_mask_marks_cells_whose_centre_is_inside() -> None:
    mask = footprint_mask([box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5)], raster(np.zeros((30, 30))))
    assert mask.sum() == 100
    assert mask[5:15, 5:15].all()


def test_positions_are_transformed_from_the_native_crs_to_epsg_2955() -> None:
    from slopepack.geodesy import get_transformer

    t = get_transformer("EPSG:2955", "EPSG:3979")
    x, y = t.transform(X0 + 12.5, Y0 - 10.5)
    west, north = math.floor(x) - 12.0, math.ceil(y) + 10.0
    values = np.zeros((30, 30))
    values[10, 12] = 5.0
    native = HeightRaster(
        values=values,
        transform=from_origin(west, north, 1.0, 1.0),
        epsg=3979,
        vertical_accuracy_m=0.1,
    )
    (tree,) = tree_candidates(native, np.zeros((30, 30), dtype=bool))
    back = get_transformer("EPSG:3979", "EPSG:2955").transform(west + 12.5, north - 10.5)
    assert (tree.x, tree.y) == pytest.approx(back, abs=1e-6)
    assert tree.height_m == 5.0


def write_native_pair(folder, offset: float, *, shift_dsm: bool = False):
    """A 1 m DTM and DSM (DTM plus a 6 m roof on cells 5:15) with ``offset`` added to both."""
    folder.mkdir()
    dtm = 1000.0 + 0.1 * np.arange(30)[None, :] + np.zeros((30, 30)) + offset
    dsm = dtm.copy()
    dsm[5:15, 5:15] += 6.0
    for name, data in (("dtm", dtm), ("dsm", dsm)):
        west = X0 + (0.5 if name == "dsm" and shift_dsm else 0.0)
        with rasterio.open(
            folder / f"{name}-native.tif", "w", driver="GTiff", width=30, height=30, count=1,
            dtype="float32", crs="EPSG:2955", nodata=-32767.0,
            transform=from_origin(west, Y0, 1, 1),
        ) as out:  # fmt: skip
            out.write(data.astype("float32"), 1)
    return folder


def receipt(accuracy: float | None = 0.3) -> SurfaceObservations:
    return SurfaceObservations(
        project="NRCAN-Test_utm11_2020-1m",
        acquisition="2020-10-08",
        source_epsg=2955,
        dtm_source="https://example.org/dtm.tif",
        dsm_source="https://example.org/dsm.tif",
        accepted_ground="a" * 64,
        paired_cells=900,
        missing_cells=0,
        negative_cells=0,
        hashes={name: "b" * 64 for name in FILES},
        vertical_accuracy_m=accuracy,
        vertical_accuracy_source="test statistic RMSE" if accuracy else None,
    )


HOUSE = {"geometry": box(X0 + 5, Y0 - 15, X0 + 15, Y0 - 5).__geo_interface__}
PARCEL = box(X0, Y0 - 30, X0 + 30, Y0)


def build(bundle):
    return build_structures(
        bundle,
        receipt(),
        [HOUSE],
        (X0, Y0),
        None,
        parcel=PARCEL,
        ground_status=np.ones((30, 30), dtype="uint8"),
        ground_transform=from_origin(X0, Y0, 1, 1),
    )


def test_a_common_offset_on_both_native_rasters_cannot_reach_the_height(tmp_path) -> None:
    low = write_native_pair(tmp_path / "low", 3.0)
    high = write_native_pair(tmp_path / "high", 250.0)
    a, b = read_height_raster(low, 0.3), read_height_raster(high, 0.3)
    assert np.array_equal(a.values, b.values)
    assert a.values[10, 10] == 6.0 and a.values[0, 0] == 0.0
    section_low, prov_low = build(low)
    section_high, prov_high = build(high)
    assert section_low == section_high and prov_low == prov_high
    assert section_low.buildings[0].lower_roof_m == 6.0


def test_native_rasters_on_different_grids_give_unknown_not_an_error(tmp_path) -> None:
    section, provenance = build(write_native_pair(tmp_path / "bad", 3.0, shift_dsm=True))
    assert section.status == "unknown" and "same grid" in (section.reason or "")
    assert section.buildings == [] and section.trees == [] and provenance == {}


def test_a_neighbours_roof_outside_the_search_area_is_not_a_tree() -> None:
    values = np.zeros((40, 40))
    values[20:30, 20:30] = 6.0  # a neighbour's flat roof, not one of this lot's footprints
    no_footprints = np.zeros((40, 40), dtype=bool)
    allowed = np.zeros((40, 40), dtype=bool)
    allowed[:, :15] = True  # the parcel plus margin lies to the west
    found = tree_candidates(raster(values), no_footprints, allowed=allowed)
    assert found == []
    assert len(tree_candidates(raster(values), no_footprints)) == 1  # without the area: a "tree"


def test_a_crown_cut_by_the_window_edge_is_not_a_peak() -> None:
    values = cone((40, 40), 10, 0, 6.0, 5.0)  # the crown continues west of the window
    assert tree_candidates(raster(values), np.zeros((40, 40), dtype=bool)) == []
    near_edge = cone((40, 40), 10, 1, 6.0, 5.0)  # peak within the 2 m window of the edge
    assert tree_candidates(raster(near_edge), np.zeros((40, 40), dtype=bool)) == []


def test_a_peak_beside_a_hole_in_the_data_is_not_a_tree() -> None:
    values = cone((40, 40), 10, 12, 5.0, 5.0)
    values[10, 14] = np.nan  # a void two cells from the peak
    assert tree_candidates(raster(values), np.zeros((40, 40), dtype=bool)) == []


def test_the_search_area_is_the_buffered_parcel_on_measured_ground() -> None:
    values = np.zeros((40, 40))
    parcel = box(X0 + 10, Y0 - 30, X0 + 30, Y0 - 10)  # x 10..30, 10 m to 30 m south
    status = np.ones((40, 40), dtype="uint8")
    status[:, 20:] = 0  # no accepted ground east of column 20
    area = tree_search_area(raster(values), parcel, status, from_origin(X0, Y0, 1, 1))
    assert area[20, 15]  # inside the parcel, on ground
    assert area[20, 8]  # two metres west of the parcel: inside the 2 m buffer
    assert not area[20, 7]  # beyond the buffer
    assert not area[20, 25]  # inside the parcel but off the accepted ground
    assert not area[5, 15]  # north of the parcel
