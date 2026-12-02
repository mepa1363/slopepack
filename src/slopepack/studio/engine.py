"""Adapter from local Studio jobs to the existing slopepack engine."""

import json
import shlex
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from rasterio.errors import RasterioError, RasterioIOError
from shapely.geometry import shape

from slopepack.env import get_secret
from slopepack.gdalcli import GdalError
from slopepack.geodesy import DatumMismatchError
from slopepack.grids import GridError
from slopepack.observation_schema import SurfaceObservations
from slopepack.pack_structures import (
    clear_eave_confirmations,
    clear_tree_decisions,
    write_eave_confirmation,
    write_tree_decision,
)
from slopepack.project import LotPaths, ProjectConfig, hash_files
from slopepack.sources.calgary import CalgaryClient, CalgaryLookupError
from slopepack.sources.hrdem import LICENCE, HrdemClient
from slopepack.sources.township import DlsError, TownshipClient
from slopepack.steps.clip import clip, require_accepted_clip
from slopepack.steps.dem import DemSelectionError, dem
from slopepack.steps.derive import derive
from slopepack.steps.fuse import surface_inputs
from slopepack.steps.package import FLOAT_RASTERS, package
from slopepack.steps.resolve import resolve
from slopepack.steps.surfaces import acquire_surfaces
from slopepack.studio.core import (
    Job,
    StudioError,
    Transaction,
    migrate_draft_dict,
    preview_path,
    studio_dir,
    trusted,
    write_json,
)

VIEWER = Path(__file__).resolve().parents[3] / "viewer" / "dist" / "index.html"


@contextmanager
def engine_errors():
    try:
        yield
    except (DatumMismatchError, GridError) as err:
        raise StudioError("datum", str(err)) from err
    except (DemSelectionError, CalgaryLookupError, DlsError) as err:
        message = str(err).replace("pick one with --project", "select a terrain project and retry")
        raise StudioError("source", message, retryable=True) from err
    except httpx.HTTPError as err:
        raise StudioError(
            "network", "The source request failed. Check your connection and retry.", retryable=True
        ) from err
    except GdalError as err:
        if "not found; install GDAL" in str(err):
            raise StudioError("setup", "GDAL is missing. Complete Studio setup and retry.") from err
        raise


# Why a lot has no building heights is a property of the data, not a failure of the build.
HEIGHT_DATA_ERRORS = (DemSelectionError, DatumMismatchError, GridError, RasterioError, ValueError)


def acquire_structures(lot: LotPaths, hrdem: HrdemClient) -> dict:
    """Take the federal DSM and DTM pair as a height bundle, or record why there is none.

    Never raises for a data reason: the build goes on without structures and the result says
    why (ADR 0022). A bundle bound to an earlier ground is removed, because the next pack would
    refuse it.
    """
    bundle = lot.root / "observations"
    try:
        if bundle.is_dir():
            try:
                return _dsm_available(acquire_surfaces(lot, None, bundle))
            except (ValueError, OSError, RasterioError):
                # Bound to another ground revision or accuracy, or damaged: take it again.
                shutil.rmtree(bundle)
        return _dsm_available(acquire_surfaces(lot, hrdem, bundle))
    except (httpx.HTTPError, RasterioIOError):
        # RasterioIOError is how GDAL reports a remote COG it could not read (network or server).
        return {
            "status": "unavailable",
            "reason": "The height source could not be reached. Retry the build to try again.",
            "retryable": True,
        }
    except HEIGHT_DATA_ERRORS as err:
        return {"status": "unavailable", "reason": str(err), "retryable": False}


def _dsm_available(receipt: SurfaceObservations) -> dict:
    return {
        "status": "available",
        "project": receipt.project,
        "acquired": receipt.acquisition.isoformat(),
        "mode": receipt.mode,
        "vertical_accuracy_m": receipt.vertical_accuracy_m,
    }


def state(lot: LotPaths) -> dict:
    """The stored Studio state. Drafts, and the undo and redo history, open as the current draft
    version (ADR 0023); the file is rewritten as version 3 the next time state is saved."""
    path = studio_dir(lot) / "state.json"
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if "draft" in value:
        value["draft"] = migrate_draft_dict(value["draft"])
    for history in ("undo", "redo"):
        if history in value:
            value[history] = [migrate_draft_dict(draft) for draft in value[history]]
    return value


def require_revision(lot: LotPaths, expected: int) -> dict:
    current = state(lot)
    if current.get("revision", 0) != expected:
        raise StudioError(
            "stale_revision",
            "This project changed. Refresh and try again.",
            status=409,
            extra={"current": current.get("revision", 0)},
        )
    return current


def save_state(lot: LotPaths, value: dict) -> None:
    write_json(studio_dir(lot) / "state.json", value)


def save_preview(lot: LotPaths, *, private: bool = False) -> str:
    identifier = uuid4().hex
    dest = studio_dir(lot) / ("alignment-previews" if private else "previews") / identifier
    dest.mkdir(parents=True)
    for file in ("index.html", "pack.json", "terrain.bin.gz", "terrain.bin"):
        source = _preview_work(lot, private) / file
        if source.is_file():
            shutil.copyfile(source, dest / file)
    return identifier


def _preview_work(lot: LotPaths, private: bool) -> Path:
    return studio_dir(lot) / ("alignment-work" if private else "preview-work")


def preview_pack(
    lot: LotPaths,
    *,
    fused: bool = False,
    alignment_scan: Path | None = None,
    alignment_metadata: Path | None = None,
    rules: Path | None = None,
) -> dict:
    if not VIEWER.is_file():
        raise StudioError("setup", "The viewer build is missing. Run the Studio setup.")
    preview = LotPaths(lot.root)
    preview.pack = _preview_work(lot, alignment_scan is not None)
    preview.pack.mkdir(parents=True, exist_ok=True)
    observation_bundle = lot.root / "observations"
    return package(
        preview,
        viewer_html=VIEWER,
        no_pdf=True,
        fused=fused,
        alignment_scan=alignment_scan,
        alignment_metadata=alignment_metadata,
        lock_path=preview.pack / "package.lock",
        rules=rules,
        observations=observation_bundle if not fused and observation_bundle.is_dir() else None,
    )


def accepted_surface(lot: LotPaths, fused: bool) -> str:
    work = lot.work
    paths = [
        *surface_inputs(lot, fused),
        work / "site.json",
        lot.project_yaml,
        *(
            work / name
            for name in (
                "derive_surface.sha256",
                "derive_mask.tif",
                "flow_mask.tif",
                "terrain.gpkg",
                "terrain.provenance.json",
                *FLOAT_RASTERS.values(),
                *(f"{name}.provenance.json" for name in FLOAT_RASTERS.values()),
            )
        ),
    ]
    if (lot.root / "project.json").is_file():
        paths.append(lot.root / "project.json")
    return hash_files(paths, lot.root)


def require_spatial_surface(lot: LotPaths, current: dict) -> tuple[bool, str]:
    fused = current.get("surface") == "fused"
    with engine_errors():
        require_accepted_clip(lot, surface_inputs(lot, False))
        signature = accepted_surface(lot, fused)
    if current.get("surface_fingerprint") not in (None, signature):
        raise StudioError(
            "stale_surface", "Refresh the site before validating this design.", status=409
        )
    return fused, signature


def candidates(lot: LotPaths) -> dict:
    path = studio_dir(lot) / "candidates.json"
    if not path.exists():
        return {}
    return {key: value["preview"] for key, value in json.loads(path.read_text()).items()}


def _candidate_pairs(city: CalgaryClient, address: str, parcel_id: str | None):
    if parcel_id:
        for row in city.parcel_by_id(parcel_id):
            point = shape(row["multipolygon"]).centroid
            hit = {
                "address": row.get("address"),
                "longitude": point.x,
                "latitude": point.y,
                "source": "City of Calgary Property Assessments (Parcel) (4bsw-nn7w)",
                "method": "assessment parcel centroid for selected parcel ID",
            }
            yield hit, row
    else:
        for hit in city.address_points(address):
            for row in city.parcels_at(float(hit["longitude"]), float(hit["latitude"])):
                yield hit, row


def find(
    lot: LotPaths, job: Job, parcel_id: str | None, expected: int, address: str | None = None
) -> dict:
    trusted(lot)
    require_revision(lot, expected)
    cfg = ProjectConfig.load(lot.project_yaml)
    cfg.dem.source = "hrdem"
    found = {}
    seen = set()
    with engine_errors(), httpx.Client(timeout=45) as http:
        city, hrdem = CalgaryClient(http), HrdemClient(http)
        pairs = job.step(
            "Find City parcels",
            lambda: list(_candidate_pairs(city, address or cfg.address, parcel_id)),
        )
        if not pairs:
            raise StudioError(
                "no_match", "No Calgary parcel matched. Correct the address or parcel ID and retry."
            )
        for hit, row in pairs:
            identifier = str(row.get("cpid") or row.get("roll_number") or "")
            if not identifier or identifier in seen:
                continue
            job.checkpoint()
            seen.add(identifier)
            with TemporaryDirectory(dir=studio_dir(lot)) as directory:
                scratch = LotPaths(Path(directory))
                scratch.ensure()
                cfg.save(scratch.project_yaml)
                site = resolve(scratch, city, candidate=(hit, row))
                try:
                    terrain = dem(scratch, hrdem, check=True)["items"]
                    coverage_error = None
                except DemSelectionError as err:
                    terrain = []
                    coverage_error = str(err)
                found[uuid4().hex] = {
                    "hit": hit,
                    "row": row,
                    "preview": {
                        "parcel": site["parcel"],
                        "footprints": site["footprints"],
                        "provenance": site["provenance"],
                        "terrain": terrain,
                        "coverage_error": coverage_error,
                        "licence": LICENCE,
                    },
                }
    if not found:
        raise StudioError("no_match", "Matching City records have no usable parcel ID.")
    job.checkpoint()
    write_json(studio_dir(lot) / "candidates.json", found)
    return {"candidates": len(found)}


def _outside_library_message(lot: LotPaths, file: Path) -> str:
    """Name the DEM file Studio will not read and give the exact fix. Studio changes nothing."""
    target = lot.root / "raw" / "dem" / file.name
    projection = file.with_suffix(".prj")
    return (
        f"This project's DEM file {file} is outside the project folder {lot.root}, so Studio "
        "will not rebuild from it. Copy the grid and its projection file into the project "
        f"(cp {shlex.quote(str(file))} {shlex.quote(str(target))} and cp "
        f"{shlex.quote(str(projection))} {shlex.quote(str(target.with_suffix('.prj')))}), then set "
        f"dem.file: {target} in {lot.project_yaml}. Or open Capture and upload the same .asc "
        "and .prj files. Nothing was changed."
    )


def _select(
    lot: LotPaths,
    candidate_id: str | None,
    terrain_id: str | None,
    city: CalgaryClient,
    township: TownshipClient | None,
    city_dem: tuple[Path, Path, str] | None,
    previous_candidate: str | None,
) -> dict:
    cfg = ProjectConfig.load(lot.project_yaml)
    candidate = None
    candidate_id = candidate_id or previous_candidate
    if candidate_id:
        try:
            choices = json.loads((studio_dir(lot) / "candidates.json").read_text())
            selected = choices.get(candidate_id)
            if selected is None:
                confirmed = studio_dir(lot) / "confirmed-parcel.json"
                saved = json.loads(confirmed.read_text())
                selected = saved[candidate_id]
        except (FileNotFoundError, KeyError) as err:
            raise StudioError("no_candidate", "Find and confirm a parcel before building.") from err
        cfg.address = selected["hit"]["address"] or cfg.address
        cfg.parcel_id = str(selected["row"].get("cpid") or selected["row"]["roll_number"])
        candidate = (selected["hit"], selected["row"])
    elif not (lot.work / "site.json").is_file():
        raise StudioError("no_candidate", "Find and confirm a parcel before building.")
    if city_dem:
        cfg.dem.source = "city20"
        tile, projection, datum = city_dem
        target = tile.with_suffix(".prj")
        if target.exists() and target.read_bytes() != projection.read_bytes():
            raise StudioError(
                "dem_projection",
                "This City grid has a different projection file. Upload the grid again.",
            )
        if not target.exists():
            shutil.copyfile(projection, target)
        cfg.dem.file = str(tile)
        cfg.dem.vertical_datum = datum
    if terrain_id:
        cfg.dem.source = "hrdem"
        cfg.dem.project = terrain_id
        cfg.dem.file = None
        cfg.dem.vertical_datum = None
    if cfg.dem.file and not Path(cfg.dem.file).resolve().is_relative_to(lot.root):
        raise StudioError("dem_path", _outside_library_message(lot, Path(cfg.dem.file)))
    if cfg != ProjectConfig.load(lot.project_yaml):
        cfg.save(lot.project_yaml)
    if candidate is None and not cfg.address:
        raise StudioError("no_candidate", "Find and confirm the parcel again.")
    return resolve(lot, city, township=township, candidate=candidate)


def _tracked_result(path: Path, work):
    before = path.stat().st_ino if path.is_file() else None
    result = work()
    return {**result, "skipped": before is not None and path.stat().st_ino == before}


def build(
    lot: LotPaths,
    job: Job,
    expected: int,
    candidate_id: str | None,
    terrain_id: str | None,
    city_dem: tuple[Path, Path, str] | None = None,
) -> dict:
    trusted(lot)
    current = require_revision(lot, expected)
    key = get_secret("TOWNSHIP_CANADA_API_KEY")
    with engine_errors(), Transaction(lot) as txn, httpx.Client(timeout=45) as http:
        city, hrdem = CalgaryClient(http), HrdemClient(http)
        township = TownshipClient(http, key) if key else None
        site = job.step(
            "Resolve parcel",
            lambda: _tracked_result(
                lot.work / "site.json",
                lambda: _select(
                    lot,
                    candidate_id,
                    terrain_id,
                    city,
                    township,
                    city_dem,
                    current.get("confirmed_candidate"),
                ),
            ),
        )
        job.step(
            "Acquire DEM",
            lambda: _tracked_result(lot.work / "dem_sources.json", lambda: dem(lot, hrdem)),
        )
        job.step("Clip and verify datum", lambda: clip(lot))
        job.step("Derive terrain", lambda: derive(lot))
        if (lot.root / "options.gpkg").exists():
            from slopepack.steps.check import check
            from slopepack.studio.design import rules_file

            job.step("Refresh engine checks", lambda: check(lot, rules_path=rules_file(lot)))
        dsm = job.step("Acquire building heights", lambda: acquire_structures(lot, hrdem))
        job.step("Prepare site viewer", lambda: preview_pack(lot))
        preview_id = save_preview(lot)
        if candidate_id:
            choices = json.loads((studio_dir(lot) / "candidates.json").read_text())
            confirmations_path = studio_dir(lot) / "confirmed-parcel.json"
            confirmations = (
                json.loads(confirmations_path.read_text()) if confirmations_path.exists() else {}
            )
            if candidate_id in choices:
                write_json(
                    confirmations_path, {**confirmations, candidate_id: choices[candidate_id]}
                )
        txn.publish(
            job,
            {
                **current,
                "surface": "base",
                "revision": expected + 1,
                "preview_id": preview_id,
                "surface_fingerprint": accepted_surface(lot, False),
                "confirmed_candidate": candidate_id or current.get("confirmed_candidate"),
                "dls": site["dls"],
                "dsm": dsm,
                "candidate_fit": None,
                "alignment_id": None,
                "qa_base": None,
                "qa_fused": None,
            },
        )
    return {"preview_id": preview_id, "dls": site["dls"], "dsm": dsm}


def _preview_structures(lot: LotPaths, current: dict) -> dict | None:
    path = preview_path(lot, current["preview_id"]) / "pack.json"
    return json.loads(path.read_bytes()).get("structures")


def confirm_eave(
    lot: LotPaths,
    job: Job,
    expected: int,
    footprint: int | None,
    height_m: float | None,
    *,
    today: date | None = None,
) -> dict:
    """Store the homeowner's eave height, or with None clear it, and rebuild the preview.

    Setting needs a footprint with an inferred height estimate: with unknown heights the pack
    draws no numbers, so there is nothing to show instead. Clearing never needs heights, so a
    stale confirmation can always be removed: with a footprint it removes that building's, with
    None it removes all of them. The value is `user-confirmed` with an assumed sigma
    (pack_structures.USER_EAVE_SIGMA_M).
    """
    trusted(lot)
    current = require_revision(lot, expected)
    if current.get("surface") == "fused":
        raise StudioError(
            "fused_surface",
            "Building heights are not available on scan-refined terrain. "
            "Switch to standard terrain, then confirm the eave.",
        )
    if not current.get("preview_id"):
        raise StudioError("no_preview", "This project has no site preview yet. Build it first.")
    section = _preview_structures(lot, current)
    fingerprint, building = None, None
    if footprint is not None:
        building = next(
            (b for b in (section or {}).get("buildings", []) if b["footprint"] == footprint), None
        )
        fingerprint = building and building.get("fingerprint")
    if height_m is not None:
        if section is None or section["status"] != "inferred":
            why = (section or {}).get("reason") or "this project has no building heights"
            raise StudioError(
                "no_heights",
                f"Building heights are unknown for this property, so there is no lower roof "
                f"to show an eave instead of yet: {why}",
            )
        if footprint is None or not fingerprint or building["status"] != "inferred":
            raise StudioError(
                "no_heights", "There is no height estimate for that building to compare with."
            )
    with engine_errors(), Transaction(lot) as txn:
        try:
            if height_m is None and fingerprint is None:
                clear_eave_confirmations(lot.root)
            else:
                write_eave_confirmation(lot.root, fingerprint, height_m, today or date.today())
        except ValueError as err:
            raise StudioError("invalid", str(err)) from err
        job.step("Prepare site viewer", lambda: preview_pack(lot))
        preview_id = save_preview(lot)
        txn.publish(job, {**current, "revision": expected + 1, "preview_id": preview_id})
    return {"preview_id": preview_id}


def confirm_tree(
    lot: LotPaths,
    job: Job,
    expected: int,
    fingerprint: str | None,
    decision: str | None,
    *,
    clear_all: bool = False,
    today: date | None = None,
) -> dict:
    """Confirm or remove one tree candidate, or with None take a decision back, and rebuild.

    A decision needs a candidate in the current preview (found by its fingerprint). Taking one
    back never needs the candidate, so a stale decision can always be removed. Clearing every
    stored decision must be asked for with ``clear_all``: a missing fingerprint is not that.
    """
    if fingerprint is None and not clear_all:
        raise StudioError("invalid", "Name the tree, or pass clear_all to clear every decision.")
    trusted(lot)
    current = require_revision(lot, expected)
    if current.get("surface") == "fused":
        raise StudioError(
            "fused_surface",
            "Tree candidates are not available on scan-refined terrain. "
            "Switch to standard terrain.",
        )
    if not current.get("preview_id"):
        raise StudioError("no_preview", "This project has no site preview yet. Build it first.")
    if decision is not None:
        section = _preview_structures(lot, current)
        known = {t.get("fingerprint") for t in (section or {}).get("trees", [])}
        if fingerprint not in known:
            raise StudioError(
                "no_tree", "That tree candidate is not in this project's site preview."
            )
    with engine_errors(), Transaction(lot) as txn:
        try:
            if clear_all:
                clear_tree_decisions(lot.root)
            else:
                write_tree_decision(lot.root, fingerprint, decision, today or date.today())  # type: ignore[arg-type]
        except ValueError as err:
            raise StudioError("invalid", str(err)) from err
        job.step("Prepare site viewer", lambda: preview_pack(lot))
        preview_id = save_preview(lot)
        txn.publish(job, {**current, "revision": expected + 1, "preview_id": preview_id})
    return {"preview_id": preview_id}


def adopt(lot: LotPaths, job: Job, expected: int) -> dict:
    """Make a command-line lot a Studio project without any network access."""
    trusted(lot)
    current = require_revision(lot, expected)
    with engine_errors():
        try:
            require_accepted_clip(lot, surface_inputs(lot, False))
        except (ValueError, OSError, KeyError) as err:
            raise StudioError(
                "stale_clip",
                "This project's clipped terrain is missing or out of date. "
                "Run slopepack clip, or rebuild terrain in Studio, then try again.",
            ) from err
    with engine_errors(), Transaction(lot) as txn:
        job.step("Derive terrain", lambda: derive(lot))
        if (lot.root / "options.gpkg").exists():
            from slopepack.steps.check import check
            from slopepack.studio.design import rules_file

            job.step("Refresh engine checks", lambda: check(lot, rules_path=rules_file(lot)))
        job.step("Prepare site viewer", lambda: preview_pack(lot))
        preview_id = save_preview(lot)
        dls = json.loads((lot.work / "site.json").read_text()).get("dls")
        txn.publish(
            job,
            {
                **current,
                "surface": "base",
                "revision": expected + 1,
                "preview_id": preview_id,
                "surface_fingerprint": accepted_surface(lot, False),
                "dls": dls,
                "candidate_fit": None,
                "alignment_id": None,
                "qa_base": None,
                "qa_fused": None,
            },
        )
    return {"preview_id": preview_id, "dls": dls}
