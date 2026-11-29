"""Private capture input, engine alignment and surface selection."""

import hashlib
import json
import re
import shutil
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError
from pyproj import CRS
from pyproj.exceptions import CRSError

from slopepack.project import LotPaths
from slopepack.scan_fit import ManualSeed
from slopepack.sources.hrdem import horizontal_epsg
from slopepack.steps.check import check
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.steps.fuse import ScanInfo, fuse, surface_inputs
from slopepack.steps.qa import qa
from slopepack.studio.core import Job, StudioError, Transaction, studio_dir, write_json
from slopepack.studio.design import rules_file
from slopepack.studio.engine import (
    accepted_surface,
    engine_errors,
    preview_pack,
    require_revision,
    save_preview,
    state,
)

UPLOAD_SUFFIXES = {
    "scan": {".ply", ".pcd", ".xyz", ".xyzn", ".xyzrgb", ".stl"},
    "ground": {".ply", ".pcd", ".xyz", ".xyzn", ".xyzrgb", ".stl"},
    "metadata": {".json"},
    "initial": {".json"},
    "anchors": {".json"},
    "checkpoints": {".csv"},
    "reference": {".tif", ".tiff"},
    "dem": {".asc"},
    "projection": {".prj"},
}
MAX_UPLOAD = 256 * 1024 * 1024
SMALL_UPLOAD = 2_000_000


def store_upload(lot: LotPaths, role: str, name: str, size: int, stream) -> dict:
    suffix = Path(name).suffix.lower()
    if (
        not re.fullmatch(r"[A-Za-z0-9_. -]{1,150}", name)
        or name.startswith(".")
        or suffix not in UPLOAD_SUFFIXES.get(role, set())
    ):
        raise StudioError("file_type", "Choose a supported file for this input.")
    if size == 0 or (role not in {"scan", "ground", "reference", "dem"} and size > SMALL_UPLOAD):
        raise StudioError("size", "The file is empty or too large for this input.", status=413)
    if shutil.disk_usage(lot.root).free < size + 64 * 1024 * 1024:
        raise StudioError("disk", "Free space on the project drive and retry.", status=507)
    ident = uuid4().hex
    folder = studio_dir(lot) / "uploads" / ident
    folder.mkdir(parents=True)
    path = folder / (name if role in {"dem", "projection"} else f"input{suffix}")
    digest = hashlib.sha256()
    try:
        with path.open("xb") as out:
            remaining = size
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise StudioError("upload", "The upload ended early. Try again.")
                out.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
        with path.open("rb") as file:
            header = file.read(512)
        if header.startswith((b"MZ", b"\x7fELF", b"#!")):
            raise StudioError("file_type", "Executable files cannot be uploaded.")
        if suffix == ".asc" and not header.lstrip().lower().startswith(b"ncols"):
            raise StudioError("file_type", "Use a City ASCII grid with an ncols header.")
        if suffix in {".tif", ".tiff"} and header[:4] not in {
            b"II*\0",
            b"MM\0*",
            b"II+\0",
            b"MM\0+",
        }:
            raise StudioError("file_type", "Use a local GeoTIFF for DEM comparison.")
        if role == "projection":
            try:
                epsg = horizontal_epsg(CRS.from_wkt(path.read_text()))
            except (CRSError, UnicodeError):
                epsg = None
            if epsg != 3776:
                raise StudioError(
                    "dem_projection", "The City projection file must declare EPSG:3776."
                )
        if role == "metadata":
            ScanInfo.model_validate_json(path.read_bytes())
        if role == "initial":
            ManualSeed.model_validate_json(path.read_bytes())
        record = {"id": ident, "role": role, "bytes": size, "sha256": digest.hexdigest()}
        write_json(folder / "upload.json", {**record, "file": path.name})
    except (ValidationError, OSError, StudioError):
        shutil.rmtree(folder)
        raise
    return record


def upload(lot: LotPaths, role: str, ident: str | None) -> Path | None:
    if ident is None:
        return None
    folder = studio_dir(lot) / "uploads" / ident
    try:
        data = json.loads((folder / "upload.json").read_text())
        path = folder / data["file"]
        if data["role"] != role or path.resolve().parent != folder or not path.is_file():
            raise ValueError
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != data["sha256"]:
                raise ValueError
    except (KeyError, ValueError, OSError) as err:
        raise StudioError("upload", f"Upload a valid {role} file first.") from err
    return path


def _qa_summary(report: dict | None) -> dict | None:
    if not report:
        return None
    return {
        key: report[key] for key in ("kind", "method", "classes", "excluded_count") if key in report
    }


def prepare_alignment(lot: LotPaths, job: Job, expected: int, scan: Path, metadata: Path) -> dict:
    current = require_revision(lot, expected)
    with engine_errors(), Transaction(lot) as txn:
        job.step(
            "Prepare private alignment preview",
            lambda: preview_pack(
                lot,
                fused=current.get("surface") == "fused",
                alignment_scan=scan,
                alignment_metadata=metadata,
            ),
        )
        preview = save_preview(lot, private=True)
        txn.publish(job, {**current, "alignment_id": preview})
    return {"alignment_id": preview}


def fit(
    lot: LotPaths,
    job: Job,
    expected: int,
    scan: Path,
    metadata: Path,
    initial: Path | None,
    ground: Path | None,
    checkpoints: Path | None,
    gps: str | None,
) -> dict:
    current = require_revision(lot, expected)
    if current.get("surface") == "fused":
        raise StudioError("active_fused", "Activate the base surface before running a new fit.")
    with engine_errors(), Transaction(lot) as txn:
        try:
            report = job.step(
                "Fit metric scan and test ground support",
                lambda: fuse(
                    lot,
                    scan,
                    metadata,
                    initial=initial,
                    ground_path=ground,
                    checkpoints=checkpoints,
                    gps=gps,
                ),
            )
        except (ValueError, RuntimeError) as err:
            raise StudioError(
                "scan_fit", str(err).replace("--ground-scan", "classified ground")
            ) from err
        public = {
            key: report[key]
            for key in (
                "status",
                "reason",
                "registration_rms_m",
                "inliers",
                "independent_accuracy_status",
            )
        }
        public["qa"] = _qa_summary(report["independent_checkpoints"])
        txn.publish(job, {**current, "candidate_fit": public, "qa_fused": None})
    return public


def verify_surface(
    lot: LotPaths,
    job: Job,
    expected: int,
    reference: Path,
    datum: str | None,
    anchors: Path | None,
    surface: str,
    calibrate: list[str],
) -> dict:
    current = require_revision(lot, expected)
    target, _, _ = surface_inputs(lot, surface == "fused")
    if calibrate and surface != "base":
        raise StudioError("calibration", "Calibrate base source classes with independent evidence.")
    if calibrate and current.get("surface") == "fused":
        raise StudioError("calibration", "Activate base before changing its uncertainty.")
    with engine_errors(), Transaction(lot) as txn:
        try:
            report = job.step(
                "Evaluate reference evidence",
                lambda: qa(
                    lot,
                    reference,
                    datum=datum,
                    anchors=anchors,
                    target=target,
                    save_classes=tuple(calibrate),
                ),
            )
        except ValueError as err:
            raise StudioError("qa", str(err)) from err
        preview = current.get("preview_id")
        if calibrate:
            job.step("Apply calibrated base uncertainty", lambda: clip(lot))
            preview = _refresh(lot, job, False)
        public = _qa_summary(report)
        updated = {**current, f"qa_{surface}": public}
        if calibrate:
            updated.update(
                revision=expected + 1,
                preview_id=preview,
                candidate_fit=None,
                qa_fused=None,
                surface_fingerprint=accepted_surface(lot, False),
            )
        txn.publish(job, updated)
    return public or {}


def _refresh(lot: LotPaths, job: Job, fused: bool) -> str:
    job.step("Derive selected terrain", lambda: derive(lot, fused=fused))
    if (lot.root / "options.gpkg").exists():
        job.step(
            "Refresh preview checks", lambda: check(lot, rules_path=rules_file(lot), fused=fused)
        )
    job.step("Prepare surface preview", lambda: preview_pack(lot, fused=fused))
    return save_preview(lot)


def activate(lot: LotPaths, job: Job, expected: int, surface: str) -> dict:
    current = require_revision(lot, expected)
    if surface == current.get("surface", "base"):
        return {"surface": surface}
    if surface == "fused" and (current.get("candidate_fit") or {}).get("status") != "pass":
        raise StudioError("no_candidate", "A supported registered surface is required.")
    with engine_errors(), Transaction(lot) as txn:
        try:
            surface_inputs(lot, surface == "fused")
        except ValueError as err:
            raise StudioError(
                "stale_surface", "The fitted surface is stale. Fit the scan again."
            ) from err
        preview = _refresh(lot, job, surface == "fused")
        txn.publish(
            job,
            {
                **current,
                "surface": surface,
                "revision": expected + 1,
                "preview_id": preview,
                "surface_fingerprint": accepted_surface(lot, surface == "fused"),
            },
        )
    return {"surface": surface, "preview_id": preview}


def surfaces(lot: LotPaths) -> dict:
    current = state(lot)
    return {
        key: current.get(key)
        for key in ("surface", "candidate_fit", "qa_base", "qa_fused", "alignment_id")
    }


def surface_mask(lot: LotPaths) -> dict:
    import math

    import numpy as np
    import rasterio

    from slopepack.provenance import read_raster_sidecar

    current = state(lot)
    if (current.get("candidate_fit") or {}).get("status") != "pass":
        raise StudioError("no_candidate", "A supported fused candidate is required.", status=404)
    try:
        dem, _, _ = surface_inputs(lot, True)
    except ValueError as err:
        raise StudioError(
            "stale_surface", "The fitted surface is stale. Fit the scan again."
        ) from err
    provenance = read_raster_sidecar(dem)
    with rasterio.open(lot.work / provenance.mask_file) as mask:
        source = mask.read(1)
        stride = max(1, math.ceil(max(source.shape) / 280))
        image = source[::stride, ::stride]
        classes = [
            {
                "name": name,
                "code": code,
                "cells": int(np.count_nonzero(source == code)),
                "evidence": provenance.cells[name].model_dump(mode="json"),
            }
            for name, code in provenance.mask_values.items()
            if name in provenance.cells
        ]
        return {
            "width": image.shape[1],
            "height": image.shape[0],
            "values": image.ravel().tolist(),
            "cell_m": mask.res[0],
            "stride": stride,
            "classes": classes,
        }
