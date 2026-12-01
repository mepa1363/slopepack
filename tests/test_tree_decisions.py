"""The homeowner confirms or removes a tree candidate (P1b follow-up).

A decision is stored per candidate, keyed by where the tree is (not its list position), shown in
the pack with provenance, and a candidate whose centre is off the parcel says by how much.
"""

import json
from datetime import date
from pathlib import Path

import pytest
from shapely.geometry import Point

from slopepack.pack_structures import (
    TREES_FILE,
    clear_tree_decisions,
    read_tree_decisions,
    tree_fingerprint,
    write_tree_decision,
)
from slopepack.packschema import Pack
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.surfaces import VerticalAccuracy, acquire_surfaces

DAY = date(2026, 12, 1)
INSIDE = (705_026.5, 5_659_031.5, 5.0)  # on the parcel (it ends at easting 705030)
OUTSIDE = (705_031.5, 5_659_031.5, 5.0)  # 1.5 m east of the parcel edge
ORIGIN = (705_015.0, 5_659_020.0)


def build(lot, serve, tmp_path: Path, tree=INSIDE) -> dict:
    bundle = tmp_path / "bundle"
    acquire_surfaces(
        lot,
        serve(epsg=2955, tree=tree),
        bundle,
        vertical_accuracy=VerticalAccuracy(0.3, "project metadata (test record)"),
    )
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    return json.loads((lot.pack / "pack.json").read_bytes())


def test_the_fingerprint_is_the_place_to_a_tenth_of_a_metre() -> None:
    a = tree_fingerprint(705_026.5, 5_659_031.5)
    assert a == tree_fingerprint(705_026.51, 5_659_031.49)
    assert a != tree_fingerprint(705_026.7, 5_659_031.5)
    assert len(a) == 16


def test_decisions_round_trip_and_clear(tmp_path) -> None:
    fp = tree_fingerprint(1.0, 2.0)
    write_tree_decision(tmp_path, fp, "removed", DAY)
    assert read_tree_decisions(tmp_path)[fp].status == "removed"
    write_tree_decision(tmp_path, fp, "user-confirmed", DAY)
    assert read_tree_decisions(tmp_path)[fp].status == "user-confirmed"
    write_tree_decision(tmp_path, fp, None, DAY)
    assert not (tmp_path / TREES_FILE).exists()
    write_tree_decision(tmp_path, fp, "removed", DAY)
    clear_tree_decisions(tmp_path)
    assert read_tree_decisions(tmp_path) == {}
    with pytest.raises(ValueError, match="decision"):
        write_tree_decision(tmp_path, fp, "maybe", DAY)  # type: ignore[arg-type]


def test_a_tree_off_the_parcel_says_by_how_much_and_one_on_it_does_not(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    (tree,) = build(lot, serve, tmp_path, OUTSIDE)["structures"]["trees"]
    assert tree["outside_parcel_m"] == 1.5 and tree["status"] == "inferred"
    assert (
        tree["parcel_sigma_h_m"] == 2.0
    )  # the parcel line's own uncertainty, so 1.5 m is "near the line"
    assert tree["fingerprint"] == tree_fingerprint(OUTSIDE[0], OUTSIDE[1])


def test_a_tree_on_the_parcel_has_no_outside_distance(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    (tree,) = build(lot, serve, tmp_path)["structures"]["trees"]
    assert tree["outside_parcel_m"] is None and tree["decided"] is None


def test_a_confirmed_tree_carries_user_confirmed_provenance(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    fp = tree_fingerprint(INSIDE[0], INSIDE[1])
    write_tree_decision(lot.root, fp, "user-confirmed", DAY)
    pack = build(lot, serve, tmp_path)
    (tree,) = pack["structures"]["trees"]
    assert tree["status"] == "user-confirmed" and tree["decided"] == "2026-12-01"
    assert tree["prov"] == "structures.tree_confirmed"
    record = pack["provenance"]["structures"]["tree_confirmed"]
    assert record["status"] == "user-confirmed" and record["acquired"] == "2026-12-01"
    assert record["sigma_v_m"] == pytest.approx(
        tree["sigma_v_m"]
    )  # the height is still an estimate
    Pack.model_validate(pack)


def test_a_removed_tree_stays_in_the_pack_marked_removed(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    write_tree_decision(lot.root, tree_fingerprint(INSIDE[0], INSIDE[1]), "removed", DAY)
    pack = build(lot, serve, tmp_path)
    (tree,) = pack["structures"]["trees"]
    assert tree["status"] == "removed" and tree["decided"] == "2026-12-01"
    Pack.model_validate(pack)


def test_a_decision_matching_no_candidate_is_reported_not_dropped(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    write_tree_decision(lot.root, tree_fingerprint(1.0, 2.0), "removed", DAY)
    section = build(lot, serve, tmp_path)["structures"]
    assert section["trees"][0]["status"] == "inferred"
    assert "tree decision" in section["note"] and "matches no tree candidate" in section["note"]
    assert section["unapplied_trees"] == [
        {"fingerprint": tree_fingerprint(1.0, 2.0), "status": "removed", "decided": "2026-12-01"}
    ]


def test_changing_the_decisions_file_rebuilds_the_pack(city_lot, tmp_path) -> None:
    lot, serve = city_lot
    build(lot, serve, tmp_path)
    write_tree_decision(lot.root, tree_fingerprint(INSIDE[0], INSIDE[1]), "removed", DAY)
    package(lot, no_pdf=True, observations=tmp_path / "bundle")
    pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert pack["structures"]["trees"][0]["status"] == "removed"


def test_the_parcel_distance_is_measured_to_the_boundary() -> None:
    from shapely.geometry import box

    from slopepack.pack_structures import outside_parcel_m

    parcel = box(0, 0, 10, 10)
    assert outside_parcel_m(parcel, 5.0, 5.0) is None
    assert outside_parcel_m(parcel, 11.0, 5.0) == 1.0
    assert outside_parcel_m(parcel, 13.0, 14.0) == 5.0  # 3-4-5 from the corner
    assert outside_parcel_m(parcel, 10.04, 5.0) is None  # rounds to 0.0 m: on the line
    assert Point(0, 0).distance(parcel) == 0
