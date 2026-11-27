"""Compare a surface against measured checkpoints, relative tapes, or a second DEM."""

import csv
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from pyproj import CRS

from slopepack.geodesy import (
    WGS84,
    WORKING_CRS,
    WORKING_VDATUM,
    DatumMismatchError,
    cgvd28_to_cgvd2013,
    declared_vertical_datum,
    get_transformer,
    require_single_datum,
)
from slopepack.project import Lock, LotPaths, atomic_write, fingerprint, hash_files
from slopepack.provenance import RasterProvenance, sidecar_path
from slopepack.qa_calibration import (
    Calibration,
    Evidence,
    content_sha256,
    evidence_path,
    read_evidence,
)
from slopepack.terrain import sample_bilinear

MIN_POINTS = 5
RELATIVE_COLUMNS = {"id", "set", "tape_m_from_start", "height_m_above_first_point"}


class TapeAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    x: float
    y: float
    bearings_deg: dict[str, float]
    max_shift_m: float = Field(gt=0, le=5)
    shift_step_m: float = Field(gt=0, ge=0.01)


class Grid:
    def __init__(self, path: Path) -> None:
        with rasterio.Env(GTIFF_REPORT_COMPD_CS="YES"), rasterio.open(path) as src:
            if src.crs is None or src.count != 1:
                raise ValueError(f"{path.name} needs one band and a CRS")
            self.crs = CRS.from_wkt(src.crs.to_wkt())
            if not self.crs.is_compound and len(self.crs.axis_info) > 2:
                raise DatumMismatchError(
                    "a three-dimensional CRS must declare an orthometric datum"
                )
            unit = (src.units[0] or "").strip().lower()
            vertical = [crs for crs in self.crs.sub_crs_list if crs.is_vertical]
            if (unit and unit not in {"m", "meter", "metre", "meters", "metres"}) or any(
                crs.axis_info[0].unit_conversion_factor != 1 for crs in vertical
            ):
                raise ValueError(f"{path.name} heights must be in metres")
            scale, offset = src.scales[0], src.offsets[0]
            if not (math.isfinite(scale) and scale > 0 and math.isfinite(offset)):
                raise ValueError(f"{path.name} has an invalid elevation scale or offset")
            self.transform = src.transform
            self.z = src.read(1, masked=True).astype("float64").filled(np.nan) * scale + offset
            self.tags = src.tags()

    @property
    def horizontal(self) -> str:
        if not self.crs.is_compound:
            return self.crs.to_string()
        return next(crs.to_string() for crs in self.crs.sub_crs_list if not crs.is_vertical)

    def sample(self, x: float, y: float) -> float:
        return sample_bilinear(self.z, self.transform, x, y)


class TestedSurface:
    def __init__(self, dem: Path) -> None:
        self.grid = Grid(dem)
        record = json.loads(sidecar_path(dem).read_text())
        datums = [p.get("vdatum") or "" for p in record["cells"].values()]
        declared = declared_vertical_datum(self.grid.crs)
        tag = self.grid.tags.get("VERTICAL_DATUM", "").strip().upper()
        require_single_datum([*datums, *filter(None, (declared, tag))])
        self.provenance = RasterProvenance.model_validate(record)
        self.mask_path = dem.with_name(self.provenance.mask_file)
        with rasterio.open(self.mask_path) as src:
            if (
                src.transform != self.grid.transform
                or src.shape != self.grid.z.shape
                or src.crs is None
                or src.crs.to_epsg() != 2955
            ):
                raise ValueError(
                    "the tested DEM and its source mask must share a grid in EPSG:2955"
                )
            self.mask = src.read(1)
        if self.grid.horizontal != WORKING_CRS:
            raise ValueError("the tested DEM must be in EPSG:2955")
        self.codes = {self.provenance.mask_values[name]: name for name in self.provenance.cells}
        if len(self.codes) != len(self.provenance.cells) or 0 in self.codes:
            raise ValueError("the tested DEM has ambiguous provenance mask codes")
        if not set(np.unique(self.mask)) <= {0, *self.codes}:
            raise ValueError("the tested DEM has an unknown source mask code")

    def sample(self, x: float, y: float) -> tuple[float, str | None]:
        value = self.grid.sample(x, y)
        if not math.isfinite(value):
            return value, None
        col, row = (~self.grid.transform) @ (x, y)
        i, j = math.floor(row - 0.5), math.floor(col - 0.5)
        codes = self.mask[i : i + 2, j : j + 2]
        if np.any(codes == 0):
            return math.nan, None
        keys = {self.codes[int(code)] for code in codes.flat}
        if len(keys) == 1:
            return value, keys.pop()
        if keys <= {"measured", "inferred"}:
            return value, "inferred"
        return math.nan, None


def _number(row: dict[str, str], field: str) -> float:
    try:
        value = float(row[field])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"checkpoint {row.get('id')!r} needs a numeric {field}") from exc
    if not math.isfinite(value):
        raise ValueError(f"checkpoint {row.get('id')!r} has non-finite {field}")
    return value


def _datum(values: list[str]) -> str:
    declared = {value.strip().upper() for value in values if value and value.strip()}
    if not declared:
        raise DatumMismatchError("no vertical datum declared for the reference")
    if len(declared) > 1:
        raise DatumMismatchError(
            f"conflicting reference vertical datum declarations: {sorted(declared)}"
        )
    (datum,) = declared
    if datum not in {WORKING_VDATUM, "CGVD28"}:
        raise DatumMismatchError(f"unsupported reference vertical datum {datum!r}")
    return datum


def _converted(x: np.ndarray, y: np.ndarray, z: np.ndarray, datum: str) -> np.ndarray:
    if datum == "CGVD28" and z.size:
        return cgvd28_to_cgvd2013(x, y, z, src_crs=WORKING_CRS)
    return z


def _metrics(
    errors: list[float],
    threshold: float | None,
    *,
    diagnostic: str | None = None,
    reference_count: int | None = None,
) -> dict:
    n = len(errors)
    abs_errors = sorted(abs(x) for x in errors)
    rms = math.sqrt(math.fsum(x * x for x in errors) / n) if n else None
    reason = None
    if n < MIN_POINTS:
        reason = "at least five usable observations are required"
    elif reference_count is not None and reference_count < MIN_POINTS:
        reason = "at least five distinct reference DEM cells are required"
    elif diagnostic:
        reason = diagnostic
    elif threshold is None:
        reason = "no absolute vertical uncertainty is stated for this class"
    status = "unknown" if reason else ("pass" if rms <= threshold else "fail")
    return {
        "n": n,
        "mean_bias_m": math.fsum(errors) / n if n else None,
        "rmse_m": rms,
        "max_abs_m": abs_errors[-1] if n else None,
        "p95_abs_m": abs_errors[math.ceil(0.95 * n) - 1] if n else None,
        "stated_sigma_v_m": threshold,
        "status": status,
        "reason": reason,
        **({"n_reference_cells": reference_count} if reference_count is not None else {}),
    }


def _absolute(
    surface: TestedSurface, rows: list[dict[str, str]]
) -> tuple[dict[str, list[float]], list[dict]]:
    results: dict[str, list[float]] = defaultdict(list)
    samples = []
    coordinates = set()
    converted = []
    for row in rows:
        datum = _datum([row.get("vertical_datum", "")])
        projected = bool(row.get("x") or row.get("y"))
        geographic = bool(row.get("lat") or row.get("lon"))
        if projected == geographic:
            raise ValueError(
                f"checkpoint {row['id']!r} needs exactly one coordinate pair (x/y or lat/lon)"
            )
        if projected:
            x, y = _number(row, "x"), _number(row, "y")
        else:
            x, y = get_transformer(WGS84, WORKING_CRS).transform(
                _number(row, "lon"), _number(row, "lat"), errcheck=True
            )
        coordinate = round(x, 6), round(y, 6)
        if coordinate in coordinates:
            raise ValueError(f"checkpoint {row['id']!r} duplicates another checkpoint position")
        coordinates.add(coordinate)
        converted.append((x, y, _number(row, "height_m"), datum))
    heights = np.array([item[2] for item in converted], dtype=float)
    indices = [index for index, item in enumerate(converted) if item[3] == "CGVD28"]
    if indices:
        x, y = (np.array([converted[index][axis] for index in indices]) for axis in (0, 1))
        heights[indices] = _converted(x, y, heights[indices], "CGVD28")
    for row, (x, y, _, datum), height in zip(rows, converted, heights, strict=True):
        value, cls = surface.sample(x, y)
        residual = value - float(height) if cls else None
        if cls:
            results[cls].append(residual)
        samples.append(
            {
                "id": row["id"],
                "x": x,
                "y": y,
                "reference_datum": datum,
                "reference_cgvd2013_m": height,
                "class": cls,
                "error_m": residual,
                "reason": None if cls else "outside the usable DEM or mixed unsupported classes",
            }
        )
    return results, samples


def _second_dem(
    surface: TestedSurface, path: Path, datum_option: str | None, target: Path
) -> tuple[dict[str, list[float]], dict[str, int], str, bool]:
    reference = Grid(path)
    embedded = declared_vertical_datum(reference.crs)
    datum = _datum([embedded or "", reference.tags.get("VERTICAL_DATUM", ""), datum_option or ""])
    r, c = np.nonzero((surface.mask > 0) & np.isfinite(surface.grid.z))
    x, y = surface.grid.transform @ (c + 0.5, r + 0.5)
    sx, sy = get_transformer(WORKING_CRS, reference.horizontal).transform(x, y, errcheck=True)
    if (
        reference.transform == surface.grid.transform
        and reference.horizontal == WORKING_CRS
        and (reference.z.shape == surface.grid.z.shape)
    ):
        z = reference.z[r, c]
    else:
        z = np.array([reference.sample(a, b) for a, b in zip(sx, sy, strict=True)])
    valid = np.isfinite(z)
    z[valid] = _converted(x[valid], y[valid], z[valid], datum)
    error = surface.grid.z[r, c] - z
    codes = surface.mask[r, c]
    ref_col, ref_row = (~reference.transform) @ (sx, sy)
    ref_cells = np.floor(np.column_stack((ref_col, ref_row))).astype("int64")
    supported = {
        name: len(np.unique(ref_cells[valid & (codes == code)], axis=0))
        for code, name in surface.codes.items()
    }
    same = path.samefile(target) or np.array_equal(reference.z, surface.grid.z, equal_nan=True)
    return (
        {name: error[valid & (codes == code)].tolist() for code, name in surface.codes.items()},
        supported,
        datum,
        same,
    )


def _relative(surface: TestedSurface, rows: list[dict[str, str]], anchors_path: Path) -> dict:
    anchors = TypeAdapter(dict[str, TapeAnchor]).validate_json(anchors_path.read_text())
    groups = defaultdict(list)
    for row in rows:
        groups[row["set"]].append(row)
    reports = {}
    for group, members in groups.items():
        if group not in anchors:
            raise ValueError(f"relative tape set {group!r} needs a surveyed anchor")
        anchor = anchors[group]
        shifts = [
            i * anchor.shift_step_m
            for i in range(
                -int(anchor.max_shift_m / anchor.shift_step_m),
                int(anchor.max_shift_m / anchor.shift_step_m) + 1,
            )
        ]
        if len(shifts) < 3:
            raise ValueError(
                f"relative tape set {group!r} needs a shift step within its shift bound"
            )
        vectors = []
        origin_count = 0
        for row in members:
            distance = _number(row, "tape_m_from_start")
            height = _number(row, "height_m_above_first_point")
            if distance < 0:
                raise ValueError("relative tape distances must be nonnegative")
            if distance == 0:
                if height != 0:
                    raise ValueError("relative tape reference row must have zero relative height")
                origin_count += 1
                continue
            if row["id"] not in anchor.bearings_deg:
                raise ValueError(f"relative checkpoint {row['id']!r} needs a surveyed grid bearing")
            bearing = math.radians(anchor.bearings_deg[row["id"]])
            vectors.append((distance, height, math.sin(bearing), math.cos(bearing)))
        if origin_count != 1:
            raise ValueError(f"relative tape set {group!r} needs exactly one reference row")
        if len({(distance, dx, dy) for distance, _, dx, dy in vectors}) != len(vectors):
            raise ValueError(f"relative tape set {group!r} repeats a station position")
        tests = []
        for shift in shifts:
            values = []
            for distance, height, dx, dy in vectors:
                start = surface.sample(anchor.x + shift * dx, anchor.y + shift * dy)[0]
                end = surface.sample(
                    anchor.x + (shift + distance) * dx, anchor.y + (shift + distance) * dy
                )[0]
                values.append(end - start - height)
            tests.append(values)
        usable = [
            i
            for i, series in enumerate(zip(*tests, strict=True))
            if all(math.isfinite(v) for v in series)
        ]
        compared = [
            _metrics([scores[i] for i in usable], None, diagnostic="relative heights only")
            for scores in tests
        ]
        nominal = compared[shifts.index(0)]
        best = {"status": "unknown", "reason": "at least five usable observations are required"}
        if len(usable) >= MIN_POINTS:
            ranking = sorted(range(len(compared)), key=lambda i: compared[i]["rmse_m"])
            index, runner_up = ranking[:2]
            if index in (0, len(shifts) - 1) or math.isclose(
                compared[index]["rmse_m"], compared[runner_up]["rmse_m"], abs_tol=1e-9
            ):
                best = {
                    "status": "unknown",
                    "reason": "best shift is tied or on the search boundary",
                }
            else:
                best = {"shift_m": shifts[index], **compared[index]}
        reports[group] = {
            "nominal": nominal,
            "best_fit": best,
            "excluded_count": len(vectors) - len(usable),
            "shift_step_m": anchor.shift_step_m,
            "max_shift_m": anchor.max_shift_m,
        }
    return reports


def _reused_calibration(saved: dict, name: str, reference_sha: str, samples: list[dict]) -> bool:
    if saved["reference"]["sha256"] == reference_sha:
        return True
    checked = {(round(s["x"], 6), round(s["y"], 6)) for s in saved["samples"] if s["class"] == name}
    current = {(round(s["x"], 6), round(s["y"], 6)) for s in samples if s["class"] == name}
    return bool(checked & current)


def qa(
    lot: LotPaths,
    reference: Path,
    *,
    datum: str | None = None,
    target: Path | None = None,
    anchors: Path | None = None,
    save_classes: tuple[str, ...] = (),
) -> dict:
    target = (target or lot.work / "dem.tif").resolve()
    reference = reference.resolve()
    if not target.is_file() or not reference.is_file():
        raise FileNotFoundError("QA needs a prepared DEM and a local reference file")
    if anchors and reference.suffix.lower() != ".csv":
        raise ValueError("--anchors applies only to a relative checkpoint CSV")
    surface = TestedSurface(target)
    out = lot.work / "qa.json"
    today = date.today()
    surface_sha = hash_files([target, surface.mask_path], lot.root)
    reference_sha = content_sha256(reference)
    inputs = [target, surface.mask_path, sidecar_path(target), reference]
    if anchors:
        inputs.append(anchors)
    evidence = surface.provenance.qa_reports
    inputs.extend({evidence_path(target.parent, digest) for digest in evidence.values()})
    fp = fingerprint(inputs, {"version": 3, "datum": datum, "date": today}, lot.root)
    lock = Lock(lot.lock)
    if not lock.is_stale("qa", fp, [out]):
        report = json.loads(out.read_text())
    else:
        lock.invalidate("qa")
        out.unlink(missing_ok=True)
        result: dict[str, Any] = {}
        errors = {}
        diagnostic = None
        support = {}
        samples = []
        if reference.suffix.lower() == ".csv":
            if datum:
                raise ValueError("absolute checkpoint datum must be declared per CSV row")
            with reference.open(newline="") as file:
                reader = csv.DictReader(file)
                rows = list(reader)
                headers = set(reader.fieldnames or [])
            ids = [row.get("id") for row in rows]
            if not ids or any(not ident for ident in ids) or len(ids) != len(set(ids)):
                raise ValueError("checkpoint rows must have nonempty unique IDs")
            if RELATIVE_COLUMNS <= headers:
                if anchors is None:
                    raise ValueError("relative checkpoint template needs surveyed --anchors")
                result = {"kind": "relative_tape", "sets": _relative(surface, rows, anchors)}
                result["method"] = (
                    "bilinear relative height differences across declared grid shifts"
                )
                diagnostic = "relative heights only"
            else:
                if anchors:
                    raise ValueError("--anchors applies only to the relative checkpoint template")
                errors, samples = _absolute(surface, rows)
                result = {
                    "kind": "absolute_checkpoints",
                    "method": "bilinear samples at checkpoint positions with datum conversion",
                    "samples": samples,
                    "excluded_count": sum(sample["class"] is None for sample in samples),
                }
        elif reference.suffix.lower() in {".tif", ".tiff"}:
            errors, support, declared, same = _second_dem(surface, reference, datum, target)
            diagnostic = "the reference duplicates the tested surface" if same else None
            result = {
                "kind": "reference_dem",
                "method": "bilinear reference heights at tested cell centres with datum conversion",
                "reference_vertical_datum": declared,
                "same_surface": same,
            }
        else:
            raise ValueError("QA reference must be a checkpoint CSV or a GeoTIFF")
        reused = set()
        for name, digest in evidence.items():
            saved = read_evidence(target.parent, digest)
            if (
                saved["kind"] != "absolute_checkpoints"
                or saved["surface"]["sha256"] != surface_sha
                or saved["classes"][name]["rmse_m"] != surface.provenance.cells[name].sigma_v_m
            ):
                raise ValueError(f"{name} surface sigma does not match its archived QA evidence")
            if result["kind"] == "absolute_checkpoints" and _reused_calibration(
                saved, name, reference_sha, samples
            ):
                reused.add(name)
        report = {
            "version": 1,
            "assessed": today.isoformat(),
            "horizontal_crs": WORKING_CRS,
            "vertical_datum": WORKING_VDATUM,
            "error_sign": "tested surface minus reference",
            "reference": {
                "source": reference.name,
                "sha256": reference_sha,
                "anchor_sha256": content_sha256(anchors) if anchors else None,
            },
            "surface": {
                "sha256": surface_sha,
                "classes": {
                    name: item.model_dump(mode="json")
                    for name, item in surface.provenance.cells.items()
                },
            },
            "classes": {
                name: _metrics(
                    errors.get(name, []),
                    item.sigma_v_m,
                    diagnostic="these checkpoints overlap the sigma calibration"
                    if name in reused
                    else diagnostic,
                    reference_count=support.get(name),
                )
                for name, item in surface.provenance.cells.items()
            },
            **result,
        }
        atomic_write(out, json.dumps(report, indent=2, allow_nan=False))
        lock.record("qa", fp, [out])
    if save_classes:
        _record_calibration(lot, target, surface, report, out, save_classes)
    return report


def _record_calibration(
    lot: LotPaths,
    target: Path,
    surface: TestedSurface,
    report: dict,
    out: Path,
    classes: tuple[str, ...],
) -> None:
    if report["kind"] != "absolute_checkpoints" or target.resolve() != (lot.work / "dem.tif"):
        raise ValueError(
            "sigma override requires absolute checkpoints against the base clipped DEM"
        )
    path = lot.root / "project.json"
    base = surface.provenance.cells["measured"]
    source_sha = report["surface"]["sha256"]
    source = report["reference"]
    if path.exists():
        previous = Calibration.model_validate_json(path.read_text())
        if previous.surface_sha256 != source_sha:
            raise ValueError("project.json already has a sigma override for a different surface")
        chosen = dict(previous.classes)
    else:
        chosen = {}
    report_sha = content_sha256(out)
    for name in classes:
        if name not in {"measured", "inferred"}:
            raise ValueError(f"unknown QA calibration class {name!r}")
        metrics = report["classes"][name]
        if metrics["n"] < MIN_POINTS:
            raise ValueError(f"{name} needs at least five usable absolute checkpoint observations")
        sigma = metrics["rmse_m"]
        record = surface.provenance.cells[name]
        if (
            sigma is None
            or sigma <= 0
            or (record.sigma_random_m is not None and record.sigma_random_m > sigma)
        ):
            raise ValueError(f"{name} RMSE cannot establish a positive compatible absolute sigma")
        chosen[name] = Evidence(
            sigma_v_m=sigma,
            previous_sigma_v_m=record.sigma_v_m,
            observations=metrics["n"],
            source=source["source"],
            source_sha256=source["sha256"],
            report_sha256=report_sha,
            assessed=date.fromisoformat(report["assessed"]),
        )
    override = Calibration(
        surface_sha256=source_sha,
        source_project=base.project,
        acquired=base.acquired,
        classes=chosen,
    )
    archive = chosen[classes[0]].archive(lot.work)
    archive.parent.mkdir(exist_ok=True)
    atomic_write(archive, out.read_text())
    atomic_write(path, override.model_dump_json(indent=2))
