"""A user-confirmed eave height is shown instead of the inferred lower roof (ADR 0022, P1b).

Exact answers: the synthetic roof is 6.0 m over the ground, the accuracy is 0.3 m, so the
estimate has sigma sqrt(2) x 0.3 + 0.5 and the confirmed value carries the named assumed sigma.
Confirmations belong to a building by a fingerprint of its shape and place, not by list position.
"""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError
from shapely.geometry import box as shapely_box

from slopepack.pack_structures import (
    EAVE_FILE,
    MAX_EAVE_M,
    MIN_EAVE_M,
    USER_EAVE_SIGMA_M,
    clear_eave_confirmations,
    footprint_fingerprint,
    read_eave_confirmations,
    write_eave_confirmation,
)
from slopepack.packschema import Pack, PackEave, PackFence
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.surfaces import VerticalAccuracy, acquire_surfaces
from tests.conftest import FOOTPRINT
from tests.conftest import box as geojson_box

DAY = date(2026, 12, 1)
# The house is (705010, 5659010)-(705020, 5659020): area 100.0, centroid (705015.0, 5659015.0).
HOUSE = hashlib.sha256(b"100.0|705015.0|5659015.0").hexdigest()[:16]
# A second roof east of the parcel, on the synthetic neighbour's DSM cells.
NEIGHBOUR_BOX = (705_037.0, 5_659_011.0, 705_045.0, 5_659_019.0)
NEIGHBOUR = hashlib.sha256(b"64.0|705041.0|5659015.0").hexdigest()[:16]


def built(lot, serve, tmp_path: Path, accuracy: VerticalAccuracy | None) -> tuple[dict, Path]:
    bundle = tmp_path / "bundle"
    acquire_surfaces(lot, serve(epsg=2955, neighbour=True), bundle, vertical_accuracy=accuracy)
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    return json.loads((lot.pack / "pack.json").read_bytes()), bundle


def set_footprints(lot, boxes: list[tuple[float, float, float, float]]) -> None:
    path = lot.work / "site.json"
    site = json.loads(path.read_text())
    site["footprints"] = [
        {"kind": "house", "area_m2": 0.0, "geometry": geojson_box(b)} for b in boxes
    ]
    path.write_text(json.dumps(site))
    clip(lot)  # the accepted clip is bound to site.json


def test_constants_are_named() -> None:
    assert USER_EAVE_SIGMA_M == 0.1
    assert (MIN_EAVE_M, MAX_EAVE_M) == (1.5, 15.0)


def test_the_fingerprint_is_the_hash_of_rounded_area_and_centroid() -> None:
    assert footprint_fingerprint(shapely_box(*FOOTPRINT)) == HOUSE
    assert footprint_fingerprint(shapely_box(*NEIGHBOUR_BOX)) == NEIGHBOUR
    # a shift of 0.04 m is under the rounding; a shift of a metre is a different building
    same = shapely_box(705_010.04, 5_659_010.0, 705_020.04, 5_659_020.0)
    other = shapely_box(705_011.0, 5_659_010.0, 705_021.0, 5_659_020.0)
    assert footprint_fingerprint(same) == HOUSE
    assert footprint_fingerprint(other) != HOUSE


def test_confirmations_round_trip_and_clear(tmp_path: Path) -> None:
    assert read_eave_confirmations(tmp_path) == {}
    write_eave_confirmation(tmp_path, "aaaa", 6.25, DAY)
    write_eave_confirmation(tmp_path, "bbbb", 3.5, DAY)
    found = read_eave_confirmations(tmp_path)
    assert {k: (v.height_m, v.confirmed) for k, v in found.items()} == {
        "aaaa": (6.25, DAY),
        "bbbb": (3.5, DAY),
    }
    assert json.loads((tmp_path / EAVE_FILE).read_text())["confirmations"]["aaaa"] == {
        "height_m": 6.25,
        "confirmed": "2026-12-01",
    }
    write_eave_confirmation(tmp_path, "aaaa", None, DAY)
    assert list(read_eave_confirmations(tmp_path)) == ["bbbb"]
    clear_eave_confirmations(tmp_path)
    assert not (tmp_path / EAVE_FILE).exists()


@pytest.mark.parametrize("bad", [0.0, 1.49, 15.01, float("nan"), float("inf"), -3.0])
def test_a_height_outside_the_plausible_range_is_refused(tmp_path: Path, bad: float) -> None:
    with pytest.raises(ValueError, match="eave height"):
        write_eave_confirmation(tmp_path, "aaaa", bad, DAY)
    assert not (tmp_path / EAVE_FILE).exists()


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        json.dumps({"version": 1}),  # no confirmations key
        json.dumps({"confirmations": []}),
        json.dumps({"confirmations": {"a": {"height_m": 99.0, "confirmed": "2026-12-01"}}}),
        json.dumps({"confirmations": {"a": {"height_m": 0.2, "confirmed": "2026-12-01"}}}),
        json.dumps({"confirmations": {"a": {"height_m": 6.0, "confirmed": "last week"}}}),
        json.dumps({"confirmations": {"a": {"height_m": 6.0, "confirmed": "2026-12-01", "x": 1}}}),
    ],
)
def test_a_damaged_confirmation_file_raises_value_error(tmp_path: Path, text: str) -> None:
    (tmp_path / EAVE_FILE).write_text(text)
    with pytest.raises(ValueError):
        read_eave_confirmations(tmp_path)


def test_the_pack_reports_the_confirmed_value_with_its_status(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, HOUSE, 6.25, DAY)
    pack, _ = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "test record"))
    (house,) = pack["structures"]["buildings"]
    assert house["fingerprint"] == HOUSE
    assert house["eave"] == {
        "value_m": 6.25,
        "sigma_v_m": 0.1,
        "status": "user-confirmed",
        "confirmed": "2026-12-01",
        "estimate_m": 6.0,
        "prov": "structures.eave",
    }
    # The estimate stays in the record, still inferred.
    assert house["status"] == "inferred" and house["lower_roof_m"] == pytest.approx(6.0)
    record = pack["provenance"]["structures"]["eave"]
    assert record["status"] == "user-confirmed" and record["sigma_v_m"] == 0.1
    assert record["acquired"] == "2026-12-01" and record["sigma_from"] == "assumed"
    assert "assumed" in record["method"] and "not the eave" in record["method"]
    assert pack["structures"]["note"] is None and pack["structures"]["unapplied_eaves"] == []
    Pack.model_validate(pack)


def test_without_a_confirmation_there_is_no_eave(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    pack, _ = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    assert pack["structures"]["buildings"][0]["eave"] is None
    assert "eave" not in pack["provenance"]["structures"]


def test_changing_the_confirmation_repackages(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    _, bundle = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is True
    write_eave_confirmation(lot.root, HOUSE, 7.0, DAY)
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is False
    pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert pack["structures"]["buildings"][0]["eave"]["value_m"] == 7.0
    write_eave_confirmation(lot.root, HOUSE, None, DAY)
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is False
    after = json.loads((lot.pack / "pack.json").read_bytes())
    assert after["structures"]["buildings"][0]["eave"] is None


def test_reordering_the_footprints_keeps_the_confirmation_with_its_building(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, NEIGHBOUR, 4.5, DAY)
    set_footprints(lot, [FOOTPRINT, NEIGHBOUR_BOX])
    pack, bundle = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    first = pack["structures"]["buildings"]
    assert [b["fingerprint"] for b in first] == [HOUSE, NEIGHBOUR]
    assert [b["eave"] and b["eave"]["value_m"] for b in first] == [None, 4.5]
    set_footprints(lot, [NEIGHBOUR_BOX, FOOTPRINT])  # the City API returned them the other way
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    second = json.loads((lot.pack / "pack.json").read_bytes())["structures"]["buildings"]
    assert [b["fingerprint"] for b in second] == [NEIGHBOUR, HOUSE]
    assert [b["eave"] and b["eave"]["value_m"] for b in second] == [4.5, None]


def test_a_confirmation_for_another_building_is_unapplied_not_moved(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, "0123456789abcdef", 6.0, DAY)  # matches nothing
    pack, _ = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    section = pack["structures"]
    assert section["buildings"][0]["eave"] is None
    assert section["unapplied_eaves"] == [{"height_m": 6.0, "confirmed": "2026-12-01"}]
    assert section["note"] == (
        "Your confirmed eave height (6 m on 2026-12-01) was not applied: no building in this "
        "pack matches the one you confirmed, or it has no height estimate."
    )
    assert "eave" not in pack["provenance"]["structures"]
    Pack.model_validate(pack)


def test_unknown_heights_stay_unknown_and_list_the_unapplied_confirmation(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, HOUSE, 6.0, DAY)
    pack, _ = built(lot, serve, tmp_path, None)
    section = pack["structures"]
    assert section["status"] == "unknown" and section["buildings"] == []
    assert section["unapplied_eaves"] == [{"height_m": 6.0, "confirmed": "2026-12-01"}]
    assert "not applied" in section["note"]
    Pack.model_validate(pack)


def test_the_schema_refuses_a_zero_eave_sigma_and_an_incomplete_confirmed_fence() -> None:
    good = {
        "value_m": 6.0,
        "sigma_v_m": 0.1,
        "confirmed": "2026-12-01",
        "estimate_m": 5.9,
        "prov": "structures.eave",
    }
    assert PackEave.model_validate(good).sigma_v_m == 0.1
    for sigma in (0, -0.1):
        with pytest.raises(ValidationError):
            PackEave.model_validate({**good, "sigma_v_m": sigma})
    fence = {"id": "f", "coords": [(0, 0), (5, 0)], "status": "user-confirmed", "prov": "p"}
    for missing in ({}, {"height_m": 1.8}, {"height_m": 1.8, "sigma_v_m": 0.1}):
        with pytest.raises(ValidationError):
            PackFence.model_validate({**fence, **missing})
    complete = {**fence, "height_m": 1.8, "sigma_v_m": 0.1, "dated": "2026-12-01"}
    assert PackFence.model_validate(complete).dated == DAY
    # an inferred fence needs none of them
    assert PackFence.model_validate({**fence, "status": "inferred"}).sigma_v_m is None
