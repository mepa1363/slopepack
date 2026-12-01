"""Portable contract for the federal paired raster observation bundle."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

FILES = ("dtm-native.tif", "dsm-native.tif", "dtm.tif", "dsm.tif", "height.tif")
PAIR_METHOD = "bilinear resampling of native windows; signed DSM minus source DTM"
HEIGHT_METHOD = (
    "signed DSM minus DTM of one federal pair on the native grid, then bilinear alignment of the "
    "height (not of the elevations) to the accepted grid; applied as a height over the accepted "
    "ground"
)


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
    # "hrdem-ground": the accepted ground is this HRDEM project's DTM. "height-over-ground": the
    # accepted ground is another source (City 20 cm); only the height (DSM minus DTM, one pair,
    # no vertical datum involved) is used, over that ground (ADR 0022).
    mode: Literal["hrdem-ground", "height-over-ground"] = "hrdem-ground"
    ground_source: str | None = None
    vertical_accuracy_source: str | None = None
    method: Literal[
        "bilinear resampling of native windows; signed DSM minus source DTM",
        "signed DSM minus DTM of one federal pair on the native grid, then bilinear alignment of "
        "the height (not of the elevations) to the accepted grid; applied as a height over the "
        "accepted ground",
    ] = PAIR_METHOD

    @model_validator(mode="after")
    def check_assets(self):
        if set(self.hashes) != set(FILES) or self.negative_cells > self.paired_cells:
            raise ValueError("invalid paired surface roles or counts")
        if (self.vertical_accuracy_m is None) != (self.vertical_accuracy_source is None):
            raise ValueError("a vertical accuracy and its source are recorded together")
        if (self.mode == "height-over-ground") != (self.method == HEIGHT_METHOD):
            raise ValueError("the acquisition mode and its method disagree")
        return self
