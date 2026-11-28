"""Provenance record carried by every layer and value, and its JSON sidecar."""

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM
from slopepack.project import atomic_write


class Status(StrEnum):
    measured = "measured"
    user_confirmed = "user-confirmed"
    inferred = "inferred"
    designed = "designed"


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    project: str | None = None
    acquired: str = Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")  # YYYY[-MM[-DD]]
    method: str = Field(min_length=1)
    status: Status
    sigma_v_m: float | None = Field(None, ge=0, allow_inf_nan=False)
    sigma_h_m: float | None = Field(None, gt=0, allow_inf_nan=False)
    # Cell-to-cell random part of sigma_v_m (the rest is a shared offset). Slope and aspect noise
    # use this; contour intervals and heights use the total. None means "same as sigma_v_m".
    sigma_random_m: float | None = Field(None, gt=0, allow_inf_nan=False)
    sigma_from: Literal["assumed", "measured"]
    crs: Literal["EPSG:2955"] = WORKING_CRS  # type: ignore[assignment]
    vdatum: Literal["CGVD2013"] | None = None
    dims: Literal[2, 3] = 3
    quantity: str | None = None  # what `sigma` is in, for derived layers (e.g. "slope_pct")
    sigma: float | None = Field(None, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _check_dims(self) -> "Provenance":
        if self.dims == 3:
            if self.sigma_v_m is None:
                raise ValueError("sigma_v_m is required for 3D (dims=3) records")
            if self.status is not Status.designed and self.sigma_v_m <= 0:
                raise ValueError("sigma_v_m must be > 0 unless status is 'designed'")
            if self.vdatum is None:
                self.vdatum = WORKING_VDATUM.value  # type: ignore[assignment]
        else:
            if self.sigma_h_m is None and self.status is not Status.designed:
                raise ValueError("sigma_h_m is required for 2D (dims=2) records")
            if self.vdatum is not None:
                raise ValueError("2D records carry no vertical datum")
        return self


def sidecar_path(data_file: Path) -> Path:
    return data_file.with_name(data_file.name + ".provenance.json")


def write_sidecar(data_file: Path, prov: Provenance) -> Path:
    side = sidecar_path(data_file)
    atomic_write(side, json.dumps(prov.model_dump(mode="json"), indent=2))
    return side


def read_sidecar(data_file: Path) -> Provenance:
    side = sidecar_path(data_file)
    if not side.exists():
        raise FileNotFoundError(f"missing provenance sidecar for {data_file}: {side}")
    return Provenance.model_validate_json(side.read_text())


class RasterProvenance(BaseModel):
    """Sidecar of a raster: one Provenance per cell class, plus the mask that tells them apart."""

    model_config = ConfigDict(extra="forbid")

    cells: dict[str, Provenance]
    mask_file: str
    mask_values: dict[str, int]
    qa_reports: dict[str, Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(
        default_factory=dict
    )


def write_raster_sidecar(data_file: Path, prov: RasterProvenance) -> Path:
    side = sidecar_path(data_file)
    record = prov.model_dump(mode="json")
    if not prov.qa_reports:
        record.pop("qa_reports")
    atomic_write(side, json.dumps(record, indent=2))
    return side


def read_raster_sidecar(data_file: Path) -> RasterProvenance:
    side = sidecar_path(data_file)
    if not side.exists():
        raise FileNotFoundError(f"missing provenance sidecar for {data_file}: {side}")
    return RasterProvenance.model_validate_json(side.read_text())


def write_layer_provenance(path: Path, layers: dict[str, dict[str, Provenance]]) -> None:
    """Provenance of vector layers: layer name -> cell class -> record."""
    doc = {k: {c: p.model_dump(mode="json") for c, p in v.items()} for k, v in layers.items()}
    atomic_write(path, json.dumps(doc, indent=2))


def read_layer_provenance(path: Path) -> dict[str, dict[str, Provenance]]:
    raw = json.loads(path.read_text())
    return {k: {c: Provenance.model_validate(p) for c, p in v.items()} for k, v in raw.items()}
