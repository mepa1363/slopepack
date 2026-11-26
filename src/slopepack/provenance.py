"""Provenance record carried by every layer and value, and its JSON sidecar."""

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM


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
    sigma_v_m: float = Field(ge=0, allow_inf_nan=False)
    sigma_from: Literal["assumed", "measured"]
    crs: Literal["EPSG:2955"] = WORKING_CRS  # type: ignore[assignment]
    vdatum: Literal["CGVD2013"] = WORKING_VDATUM.value  # type: ignore[assignment]

    @model_validator(mode="after")
    def _sigma_positive_unless_designed(self) -> "Provenance":
        if self.status is not Status.designed and self.sigma_v_m <= 0:
            raise ValueError("sigma_v_m must be > 0 unless status is 'designed'")
        return self


def sidecar_path(data_file: Path) -> Path:
    return data_file.with_name(data_file.name + ".provenance.json")


def write_sidecar(data_file: Path, prov: Provenance) -> Path:
    side = sidecar_path(data_file)
    tmp = side.with_name(side.name + ".tmp")
    tmp.write_text(json.dumps(prov.model_dump(mode="json"), indent=2))
    os.replace(tmp, side)
    return side


def read_sidecar(data_file: Path) -> Provenance:
    side = sidecar_path(data_file)
    if not side.exists():
        raise FileNotFoundError(f"missing provenance sidecar for {data_file}: {side}")
    return Provenance.model_validate_json(side.read_text())
