"""Explicit, immutable QA evidence applied to the same clipped surface."""

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from slopepack.project import hash_files
from slopepack.provenance import RasterProvenance


def content_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def evidence_path(work: Path, sha256: str) -> Path:
    return work / "qa_evidence" / f"{sha256}.json"


def read_evidence(work: Path, sha256: str) -> dict:
    path = evidence_path(work, sha256)
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError(f"archived QA evidence {path.name} failed its SHA-256 check")
    return json.loads(content)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sigma_v_m: float = Field(gt=0, allow_inf_nan=False)
    previous_sigma_v_m: float = Field(gt=0, allow_inf_nan=False)
    observations: int = Field(ge=5)
    source: str
    source_sha256: str
    report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    assessed: date

    def archive(self, work: Path) -> Path:
        return evidence_path(work, self.report_sha256)


class Calibration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    surface_sha256: str
    source_project: str | None
    acquired: str
    classes: dict[Literal["measured", "inferred"], Evidence]

    def apply(self, root: Path, dem: Path, mask: Path, provenance: RasterProvenance) -> None:
        base = provenance.cells["measured"]
        if (
            self.surface_sha256 != hash_files([dem, mask], root)
            or self.source_project != base.project
            or self.acquired != base.acquired
        ):
            raise ValueError("project.json QA sigma override does not match this DEM and mask")
        for name, evidence in self.classes.items():
            report = read_evidence(dem.parent, evidence.report_sha256)
            metrics = report["classes"][name]
            if (
                report["kind"] != "absolute_checkpoints"
                or report["surface"]["sha256"] != self.surface_sha256
                or report["reference"]["sha256"] != evidence.source_sha256
                or report["reference"]["source"] != evidence.source
                or report["assessed"] != evidence.assessed.isoformat()
                or metrics["n"] != evidence.observations
                or metrics["rmse_m"] != evidence.sigma_v_m
                or metrics["stated_sigma_v_m"] != evidence.previous_sigma_v_m
            ):
                raise ValueError(
                    f"project.json override for {name} does not match its archived QA evidence"
                )
            source = provenance.cells[name]
            if source.sigma_random_m is not None and source.sigma_random_m > evidence.sigma_v_m:
                raise ValueError(f"QA sigma for {name} is below the source's stated random sigma")
            provenance.cells[name] = source.model_copy(
                update={
                    "sigma_v_m": evidence.sigma_v_m,
                    "sigma_from": "measured",
                    "method": (
                        f"{source.method}. QA absolute-checkpoint RMSE from {evidence.source}, "
                        f"{evidence.assessed.isoformat()}, n={evidence.observations}, "
                        f"QA report SHA-256 {evidence.report_sha256}."
                    ),
                }
            )
            provenance.qa_reports[name] = evidence.report_sha256
