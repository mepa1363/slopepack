import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from slopepack.provenance import Provenance, read_sidecar, write_sidecar

GOOD = {
    "source": "HRDEM DTM 1 m",
    "project": "p",
    "acquired": "2018",
    "method": "clip, bilinear",
    "status": "measured",
    "sigma_v_m": 0.15,
    "sigma_from": "assumed",
    "crs": "EPSG:2955",
    "vdatum": "CGVD2013",
}


def test_valid_record() -> None:
    p = Provenance.model_validate(GOOD)
    assert p.sigma_v_m == 0.15


@pytest.mark.parametrize("missing", ["source", "method", "status", "sigma_v_m", "sigma_from"])
def test_missing_field_rejected(missing: str) -> None:
    bad = {k: v for k, v in GOOD.items() if k != missing}
    with pytest.raises(ValidationError):
        Provenance.model_validate(bad)


@pytest.mark.parametrize("sigma", [-0.1, float("nan"), float("inf")])
def test_bad_sigma_rejected(sigma: float) -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, "sigma_v_m": sigma})


@pytest.mark.parametrize(
    ("field", "value"), [("source", ""), ("method", ""), ("acquired", "last spring")]
)
def test_empty_or_undated_rejected(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, field: value})


def test_missing_date_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({k: v for k, v in GOOD.items() if k != "acquired"})


def test_zero_sigma_rejected_unless_designed() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, "status": "inferred", "sigma_v_m": 0})
    Provenance.model_validate({**GOOD, "status": "designed", "sigma_v_m": 0})


def test_hyphenated_status_round_trips(tmp_path: Path) -> None:
    f = tmp_path / "x.gpkg"
    f.write_bytes(b"x")
    prov = Provenance.model_validate({**GOOD, "status": "user-confirmed"})
    write_sidecar(f, prov)
    assert read_sidecar(f).status.value == "user-confirmed"


def test_bad_status_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, "status": "guessed"})


def test_wrong_datum_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, "vdatum": "CGVD28"})


def test_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**GOOD, "sigma_x": 1})


def test_sidecar_round_trip(tmp_path: Path) -> None:
    raster = tmp_path / "dem.tif"
    raster.write_bytes(b"x")
    prov = Provenance.model_validate(GOOD)
    side = write_sidecar(raster, prov)
    assert side.name == "dem.tif.provenance.json"
    assert json.loads(side.read_text())["status"] == "measured"
    assert read_sidecar(raster) == prov


def test_missing_sidecar_fails_loudly(tmp_path: Path) -> None:
    raster = tmp_path / "dem.tif"
    raster.write_bytes(b"x")
    with pytest.raises(FileNotFoundError, match="provenance"):
        read_sidecar(raster)
