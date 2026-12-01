"""A user-confirmed eave height replaces the inferred lower roof in the pack (ADR 0022, P1b).

Exact answers: the synthetic roof is 6.0 m over the ground, the accuracy is 0.3 m, so the
estimate has sigma sqrt(2) x 0.3 + 0.5 and the confirmed value carries the named assumed sigma.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from slopepack.packschema import Pack
from slopepack.pack_structures import (
    EAVE_FILE,
    MAX_EAVE_M,
    MIN_EAVE_M,
    USER_EAVE_SIGMA_M,
    read_eave_confirmations,
    write_eave_confirmation,
)
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.surfaces import VerticalAccuracy, acquire_surfaces

DAY = date(2026, 12, 1)


def built(lot, serve, tmp_path: Path, accuracy: VerticalAccuracy | None) -> tuple[dict, Path]:
    bundle = tmp_path / "bundle"
    acquire_surfaces(lot, serve(epsg=2955), bundle, vertical_accuracy=accuracy)
    derive(lot)
    package(lot, no_pdf=True, observations=bundle)
    return json.loads((lot.pack / "pack.json").read_bytes()), bundle


def test_the_assumed_sigma_is_a_named_constant() -> None:
    assert USER_EAVE_SIGMA_M == 0.1
    assert (MIN_EAVE_M, MAX_EAVE_M) == (1.5, 15.0)


def test_confirmations_round_trip_and_clear(tmp_path: Path) -> None:
    assert read_eave_confirmations(tmp_path) == {}
    write_eave_confirmation(tmp_path, 0, 6.25, DAY)
    write_eave_confirmation(tmp_path, 2, 3.5, DAY)
    found = read_eave_confirmations(tmp_path)
    assert {k: (v.height_m, v.confirmed) for k, v in found.items()} == {
        0: (6.25, "2026-12-01"),
        2: (3.5, "2026-12-01"),
    }
    write_eave_confirmation(tmp_path, 0, None, DAY)
    assert list(read_eave_confirmations(tmp_path)) == [2]
    write_eave_confirmation(tmp_path, 2, None, DAY)
    assert not (tmp_path / EAVE_FILE).exists()


@pytest.mark.parametrize("bad", [0.0, 1.49, 15.01, float("nan"), float("inf"), -3.0])
def test_a_height_outside_the_plausible_range_is_refused(tmp_path: Path, bad: float) -> None:
    with pytest.raises(ValueError, match="eave height"):
        write_eave_confirmation(tmp_path, 0, bad, DAY)
    assert not (tmp_path / EAVE_FILE).exists()


def test_a_damaged_confirmation_file_fails_loudly(tmp_path: Path) -> None:
    (tmp_path / EAVE_FILE).write_text("{not json")
    with pytest.raises(ValueError):
        read_eave_confirmations(tmp_path)


def test_the_pack_reports_the_confirmed_value_with_its_status(city_lot, tmp_path: Path) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, 0, 6.25, DAY)
    pack, _ = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "test record"))
    (house,) = pack["structures"]["buildings"]
    assert house["eave"] == {
        "value_m": 6.25,
        "sigma_v_m": 0.1,
        "status": "user-confirmed",
        "confirmed": "2026-12-01",
        "estimate_m": 6.0,
        "prov": "structures.eave",
    }
    # The estimate stays beside it, still inferred, so the viewer can show both.
    assert house["status"] == "inferred" and house["lower_roof_m"] == pytest.approx(6.0)
    record = pack["provenance"]["structures"]["eave"]
    assert record["status"] == "user-confirmed" and record["sigma_v_m"] == 0.1
    assert record["acquired"] == "2026-12-01" and record["sigma_from"] == "assumed"
    assert "assumed" in record["method"]
    assert pack["structures"]["note"] is None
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
    write_eave_confirmation(lot.root, 0, 7.0, DAY)
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is False
    pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert pack["structures"]["buildings"][0]["eave"]["value_m"] == 7.0
    write_eave_confirmation(lot.root, 0, None, DAY)
    assert package(lot, no_pdf=True, observations=bundle)["skipped"] is False
    assert (
        json.loads((lot.pack / "pack.json").read_bytes())["structures"]["buildings"][0]["eave"]
        is None
    )


def test_a_confirmation_that_cannot_be_applied_is_named_not_dropped(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, 4, 6.0, DAY)  # the lot has one footprint, index 0
    pack, _ = built(lot, serve, tmp_path, VerticalAccuracy(0.3, "t"))
    assert pack["structures"]["buildings"][0]["eave"] is None
    assert "footprint 4" in pack["structures"]["note"]
    assert "not applied" in pack["structures"]["note"]
    Pack.model_validate(pack)


def test_unknown_heights_stay_unknown_and_say_a_confirmation_was_not_applied(
    city_lot, tmp_path: Path
) -> None:
    lot, serve = city_lot
    write_eave_confirmation(lot.root, 0, 6.0, DAY)
    pack, _ = built(lot, serve, tmp_path, None)
    section = pack["structures"]
    assert section["status"] == "unknown" and section["buildings"] == []
    assert "footprint 0" in section["note"] and "not applied" in section["note"]
    Pack.model_validate(pack)
