"""The `structures` section of pack.json: heights as inferred structures with provenance."""

import json
import math
from pathlib import Path

import pytest

from slopepack.packschema import Pack
from slopepack.steps.derive import derive
from slopepack.steps.package import STEP_VERSION, package
from slopepack.steps.surfaces import VerticalAccuracy, acquire_surfaces
from tests.surface_pair import ROOF_M

ORIGIN = (705_015.0, 5_659_020.0)  # the parcel centroid, rounded
TREE = (705_026.5, 5_659_031.5, 5.0)  # a 5 m cone on a cell centre, outside the footprint


def build(lot, serve, tmp_path, accuracy: VerticalAccuracy | None) -> dict:
    bundle = tmp_path / "bundle"
    acquire_surfaces(
        lot, serve(epsg=2955, tree=TREE, neighbour=True), bundle, vertical_accuracy=accuracy
    )
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    return json.loads((lot.pack / "pack.json").read_bytes())


def test_step_version_was_bumped_for_the_new_section() -> None:
    assert STEP_VERSION == 13


def test_inferred_heights_carry_sigma_and_provenance(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    pack = build(lot, serve, tmp_path, VerticalAccuracy(0.3, "project metadata (test record)"))
    section = pack["structures"]
    assert section["status"] == "inferred" and section["reason"] is None
    assert section["height_reference"] == "accepted-ground"
    assert section["project"] == "NRCAN-Pair_utm11_2020-1m"
    assert section["acquired"] == "2020-10-08"
    sigma = math.sqrt(2) * 0.3 + 0.5  # sqrt(2) x accuracy + edge-mixing pitch x 1 m cell
    (house,) = section["buildings"]
    assert house["footprint"] == 0 and house["status"] == "inferred"
    assert house["lower_roof_m"] == pytest.approx(ROOF_M, abs=1e-6)
    assert house["upper_roof_m"] == pytest.approx(ROOF_M, abs=1e-6)
    assert house["cells"] == 100 and house["missing_cells"] == 0
    assert house["sigma_v_m"] == pytest.approx(sigma, abs=1e-4)
    (tree,) = section["trees"]  # the neighbour's roof, off the parcel, is not a second tree
    assert (tree["x"], tree["y"]) == (TREE[0] - ORIGIN[0], TREE[1] - ORIGIN[1])
    assert tree["height_m"] == pytest.approx(5.0, abs=1e-6)
    assert tree["status"] == "inferred"
    assert tree["sigma_v_m"] == pytest.approx(sigma, abs=1e-4)
    assert section["fences"] == []
    for item, key in ((house, "building"), (tree, "tree")):
        record = pack["provenance"]["structures"][key]
        assert item["prov"] == f"structures.{key}"
        assert record["status"] == "inferred" and record["sigma_from"] == "assumed"
        assert record["sigma_v_m"] == pytest.approx(sigma, abs=1e-4)
        assert record["acquired"] == "2020-10-08"
        assert "no vertical datum is mixed" in record["method"]
        assert "project metadata (test record)" in record["method"]
    Pack.model_validate(pack)  # the schema accepts it


def test_without_a_vertical_accuracy_heights_are_unknown_with_a_reason(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    pack = build(lot, serve, tmp_path, None)
    section = pack["structures"]
    assert section["status"] == "unknown"
    assert "vertical accuracy" in section["reason"]
    assert section["buildings"] == [] and section["trees"] == [] and section["fences"] == []
    assert section["vertical_accuracy_m"] is None
    assert "structures" not in pack["provenance"]  # no number, so no provenance record
    Pack.model_validate(pack)


def test_a_pack_without_a_bundle_has_no_structures_section(city_lot) -> None:
    lot, _ = city_lot
    derive(lot)
    package(lot, no_pdf=True)
    assert "structures" not in json.loads((lot.pack / "pack.json").read_bytes())


def test_a_second_package_run_is_skipped_and_the_pack_is_stable(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    bundle = tmp_path / "bundle"
    acquire_surfaces(lot, serve(epsg=2955), bundle, vertical_accuracy=VerticalAccuracy(0.3, "t"))
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    first = (lot.pack / "pack.json").read_bytes()
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is True
    assert (lot.pack / "pack.json").read_bytes() == first


def test_stale_heights_are_flagged_when_the_ground_is_newer(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    path = lot.work / "dem_sources.json"
    doc = json.loads(path.read_text())
    doc["selected"]["acquired"] = "2022"  # the City terrain is newer than the 2020 federal pair
    path.write_text(json.dumps(doc))
    from slopepack.steps.clip import clip

    clip(lot)
    pack = build(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    section = pack["structures"]
    assert section["ground_acquired"] == "2022"
    assert section["stale"] is True
    assert "2020" in section["note"] and "2022" in section["note"]


def test_heights_from_the_same_year_are_not_flagged(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    pack = build(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    assert pack["structures"]["ground_acquired"] == "2020-10-08"
    assert pack["structures"]["stale"] is False


def test_height_over_ground_leaves_the_viewer_paired_surface_layers_out(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    pack = build(lot, serve, tmp_path, VerticalAccuracy(0.3, "RMSE note"))
    assert "observations" not in pack
    assert not [b for b in pack["heightfield"]["buffers"] if b["name"].startswith("observed_")]
    assert pack["structures"]["vertical_accuracy_m"] == 0.3
    assert pack["structures"]["vertical_accuracy_source"] == "RMSE note"
