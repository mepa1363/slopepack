"""Portable contract for the federal paired raster observation bundle."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

FILES = ("dtm-native.tif", "dsm-native.tif", "dtm.tif", "dsm.tif", "height.tif")


class SurfaceObservations(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    project: str = Field(min_length=1)
    acquisition: date
    collection: Literal["hrdem-lidar"] = "hrdem-lidar"
    licence: Literal["OGL-Canada-2.0"] = "OGL-Canada-2.0"
    attribution: Literal[
        "Contains information licensed under the Open Government Licence – Canada."
    ] = "Contains information licensed under the Open Government Licence – Canada."
    datum: Literal["CGVD2013"] = "CGVD2013"
    aligned_crs: Literal["EPSG:2955"] = "EPSG:2955"
    source_epsg: int
    dtm_source: HttpUrl
    dsm_source: HttpUrl
    accepted_ground: str = Field(pattern="^[a-f0-9]{64}$")
    paired_cells: int = Field(ge=0)
    missing_cells: int = Field(ge=0)
    negative_cells: int = Field(ge=0)
    hashes: dict[str, Annotated[str, Field(pattern="^[a-f0-9]{64}$")]]
    vertical_accuracy_m: float | None = Field(None, gt=0)
    horizontal_accuracy_m: float | None = Field(None, gt=0)
    method: Literal["bilinear resampling of native windows; signed DSM minus source DTM"] = (
        "bilinear resampling of native windows; signed DSM minus source DTM"
    )

    @model_validator(mode="after")
    def check_assets(self):
        if set(self.hashes) != set(FILES) or self.negative_cells > self.paired_cells:
            raise ValueError("invalid paired surface roles or counts")
        return self
