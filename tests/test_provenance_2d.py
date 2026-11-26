import pytest
from pydantic import ValidationError

from slopepack.provenance import Provenance

BASE = {
    "source": "City of Calgary",
    "acquired": "2026",
    "method": "roof outline",
    "status": "measured",
    "sigma_from": "assumed",
}


def test_2d_layer_needs_horizontal_sigma() -> None:
    Provenance.model_validate({**BASE, "sigma_h_m": 2.0, "dims": 2})
    with pytest.raises(ValidationError):
        Provenance.model_validate({**BASE, "dims": 2})


def test_sigma_h_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**BASE, "sigma_h_m": 0, "dims": 2})


def test_3d_still_requires_sigma_v() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**BASE, "sigma_h_m": 2.0})  # dims defaults to 3


def test_2d_record_has_no_vertical_datum() -> None:
    with pytest.raises(ValidationError):
        Provenance.model_validate({**BASE, "sigma_h_m": 2.0, "dims": 2, "vdatum": "CGVD2013"})
    assert Provenance.model_validate({**BASE, "sigma_h_m": 2.0, "dims": 2}).vdatum is None
