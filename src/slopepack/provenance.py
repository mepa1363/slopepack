"""Provenance record carried by every layer and value, and its JSON sidecar."""

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Status(StrEnum):
    measured = "measured"
    user_confirmed = "user-confirmed"
    inferred = "inferred"
    designed = "designed"


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    project: str | None = None
    acquired: str | None = None
    method: str
    status: Status
    sigma_v_m: float = Field(ge=0, allow_inf_nan=False)
    sigma_from: Literal["assumed", "measured"]
    crs: Literal["EPSG:2955"] = "EPSG:2955"
    vdatum: Literal["CGVD2013"] = "CGVD2013"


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
