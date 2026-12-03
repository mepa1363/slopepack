"""package: write pack/pack.json and pack/terrain.bin (and index.html if a viewer is built).

terrain.bin layout (little endian, row-major, row 0 = north): buffers `z` (float32, height minus
origin.h, NaN = no data), `status` (uint8: 0 outside, 1 measured, 2 inferred), then float32
`slope_pct`, `aspect_deg`, `flow_dir_deg`, `flow_acc_m2` (NaN = no data). Every buffer starts
on a 4-byte boundary. See docs/adr/0005.
"""

import base64
import gzip
import json
import math
import re
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from shapely.affinity import translate
from shapely.geometry import LineString, Polygon, box, shape

from slopepack import gdalcli
from slopepack.checkschema import ChecksDoc
from slopepack.design import Surface
from slopepack.observation_schema import FILES as SURFACE_FILES
from slopepack.options import Options, load_options, refuse_unsaved_edits
from slopepack.pack_structures import (
    EAVE_FILE,
    TREES_FILE,
    build_structures,
    read_eave_confirmations,
    read_tree_decisions,
)
from slopepack.packschema import (
    MAX_PREVIEW_POINTS,
    AlignmentScan,
    BufferView,
    ClassBuffer,
    ContourLine,
    ExplorationLayout,
    FittedScan,
    FittedScanPose,
    Heightfield,
    Layers,
    Origin,
    Pack,
    PackKeep,
    PackOption,
    PackTerrace,
    PackWall,
    PolygonLayer,
    Site,
    Spot,
)
from slopepack.project import Lock, LotPaths, ProjectConfig, atomic_write, fingerprint, hash_files
from slopepack.provenance import (
    Provenance,
    RasterProvenance,
    read_layer_provenance,
    read_raster_sidecar,
)
from slopepack.qa_calibration import content_sha256
from slopepack.raster import NODATA
from slopepack.rules_model import resolve_rules_path
from slopepack.scan_fit import MAX_RMS_M, Pose
from slopepack.spatial_integrity import validate_exploration_ground, validate_grading
from slopepack.steps.check import _surface, check_fingerprint
from slopepack.steps.dxf import write_dxf
from slopepack.steps.exports import FILES as DATA_FILES
from slopepack.steps.exports import write_exports
from slopepack.steps.fuse import ScanInfo, read_scan, surface_inputs
from slopepack.steps.sheet import write_sheet
from slopepack.steps.surfaces import read_surfaces

STEP = "package"
STEP_VERSION = 13
ROUND_M = 0.01  # vector coordinates are rounded to a centimetre
ORIGIN_METHOD = "parcel centroid rounded to 1 m; height = mean measured cell rounded to 1 m"
FLOAT_RASTERS = {
    "slope_pct": "slope_pct.tif",
    "aspect_deg": "aspect_deg.tif",
    "flow_dir_deg": "flow_dir_deg.tif",
    "flow_acc_m2": "flow_acc_m2.tif",
}


def _local(coords: Any, e: float, n: float) -> list[tuple[float, float]]:
    return [(round(float(x) - e, 2), round(float(y) - n, 2)) for x, y, *_ in coords]


def _polygons(geom: Any, e: float, n: float) -> list[list[list[tuple[float, float]]]]:
    polys = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    return [
        [
            [(float(x) - e, float(y) - n) for x, y, *_ in ring.coords]
            for ring in (p.exterior, *p.interiors)
        ]
        for p in polys
    ]


def _same_grid(ds: Any, ref: tuple[Any, Any, tuple[int, int]]) -> None:
    """Every raster must sit on dem.tif's grid; otherwise a step was not rerun after `clip`."""
    if (ds.transform, ds.crs, ds.shape) != ref:
        raise ValueError(f"{Path(ds.name).name} is not on dem.tif's grid; rerun `slopepack derive`")


def _ground_acquired(work: Path) -> str | None:
    """Acquisition of the accepted ground as dem_sources.json records it (a date or a year)."""
    sources = json.loads((work / "dem_sources.json").read_text(encoding="utf-8"))
    value = sources.get("selected", {}).get("acquired")
    return str(value) if value else None


def exploration_platform(layout: ExplorationLayout, depth: float) -> Polygon:
    x, y = layout.deck_start
    dx, dy = layout.direction
    wx, wy = -dy * layout.width_m / 2, dx * layout.width_m / 2
    return Polygon(
        [
            (x + wx, y + wy),
            (x - wx, y - wy),
            (x + dx * depth - wx, y + dy * depth - wy),
            (x + dx * depth + wx, y + dy * depth + wy),
        ]
    )


def origin_height(dem: np.ndarray, mask: np.ndarray) -> float:
    valid = (mask > 0) & np.isfinite(dem) & (dem != NODATA)
    measured = valid & (mask == 1)
    if not valid.any():
        raise ValueError("accepted DEM has no valid elevations")
    selected = dem[measured] if measured.any() else dem[valid]
    return float(round(float(selected.mean(dtype=np.float64))))


def _validate_exploration(
    layout: ExplorationLayout, site: dict[str, Any], e: float, n: float
) -> None:
    parcel = translate(shape(site["parcel"]["geometry"]), -e, -n)
    roofs = [translate(shape(f["geometry"]), -e, -n) for f in site["footprints"]]
    planting, play, route = box(*layout.planting), box(*layout.play), LineString(layout.route)
    for label, feature in (
        ("deck", exploration_platform(layout, layout.extended_depth_m)),
        ("planting", planting),
        ("play area", play),
        ("route", route),
    ):
        if not parcel.covers(feature) or any(roof.intersects(feature) for roof in roofs):
            raise ValueError(
                f"exploration {label} must stay inside the parcel and outside rooflines"
            )
    hybrid = exploration_platform(layout, layout.hybrid_depth_m)
    if any(hybrid.intersects(feature) for feature in (planting, play, route)):
        raise ValueError("exploration hybrid deck intersects the garden, route or play area")


def validate_layout_surface(
    layout: ExplorationLayout,
    surface: Surface,
    origin: Origin,
    options: Options | None,
    idea: str,
    depth: float | None,
) -> None:
    keep = (
        [(k.id, translate(k.geometry, -origin.e, -origin.n)) for k in options.keep]
        if options
        else []
    )
    features = []
    if idea in ("deck", "hybrid"):
        assert depth is not None
        features.append(("deck", exploration_platform(layout, depth)))
    if idea in ("garden", "hybrid"):
        features.extend(
            [
                ("planting", box(*layout.planting)),
                ("play", box(*layout.play)),
                ("route", LineString(layout.route)),
            ]
        )
    validate_exploration_ground(surface, origin, features, keep, layout.deck_start)


def _embed_viewer(html: str, pack_text: str, terrain_bytes: bytes, compact: bool) -> str:
    # JSON inside <script>: escape what could end the element or the string (JSON.parse
    # reads \u003c as "<", so the data is unchanged).
    safe_json = (
        pack_text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )  # fmt: skip
    if compact:
        safe_json = base64.b64encode(gzip.compress(pack_text.encode(), mtime=0)).decode()
    for tag, payload in (
        ("pack", safe_json),
        ("terrain", base64.b64encode(terrain_bytes).decode()),
    ):
        pat = re.compile(rf'(<script[^>]*id="{tag}"[^>]*>)(.*?)(</script>)', re.S)
        if not pat.search(html):
            raise ValueError(f"viewer template has no script slot with id {tag!r}")
        html = pat.sub(lambda m, p=payload: m.group(1) + p + m.group(3), html, count=1)
    return html


def write_scan_workspace(pack_dir: Path, viewer: Path, output: Path) -> None:
    """Create a private, offline placement page from an existing site pack."""
    if output.suffix.lower() != ".html":
        raise ValueError("scan workspace output must be an HTML file")
    html = viewer.read_text(encoding="utf-8")
    if "<body>" not in html or 'id="scan-placement"' not in html:
        raise ValueError("build the current viewer before generating a scan workspace")
    pack_text = (pack_dir / "pack.json").read_text(encoding="utf-8")
    site_pack = Pack.model_validate_json(pack_text)
    compact = site_pack.heightfield.encoding == "gzip"
    terrain = (pack_dir / ("terrain.bin.gz" if compact else "terrain.bin")).read_bytes()
    if not compact:
        terrain = gzip.compress(terrain, compresslevel=6, mtime=0)
    html = _embed_viewer(
        html.replace("<body>", "<body data-scan-workspace>", 1), pack_text, terrain, True
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:
        file.write(html)


def _fit_inputs(lot: LotPaths, fused: bool) -> tuple[dict[str, Any], Path, Path] | None:
    """The accepted fit report with its scan and metadata paths, or None without a fused surface."""
    report_path = lot.work / "scan_fit.json"
    if not fused or not report_path.is_file():
        return None
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report["status"] != "pass":
        return None
    cached = report["parameters_for_cache"]
    return report, Path(cached["scan"]), Path(cached["metadata"])


def _fitted_scan(
    report: dict[str, Any],
    scan: Path,
    metadata: Path,
    origin: tuple[float, float, float],
    fused_dem: Path,
) -> FittedScan:
    """Place the scan with the solved pose (float64), relative to the pack origin."""
    info = ScanInfo.model_validate_json(metadata.read_text(encoding="utf-8"))
    pose = Pose.model_validate(report["parameters"])
    points = read_scan(scan, info.up_axis)
    if content_sha256(scan) != report["scan_sha256"]:
        raise ValueError("the fitted scan changed since the fit. Rerun slopepack fuse.")
    placed = pose.forward(points) - np.array(origin)
    stride = max(1, math.ceil(len(placed) / MAX_PREVIEW_POINTS))
    rms = float(report["registration_rms_m"])
    cell = read_raster_sidecar(fused_dem).cells["scan_measured"]
    return FittedScan(
        sha256=report["scan_sha256"],
        points=np.round(placed[::stride], 3).tolist(),
        source=info.source,
        acquired=info.acquired,
        # The same sigma the fused DEM gives these scan cells (reference, scan, fit and walls).
        sigma_v_m=cell.sigma_v_m,
        sigma_h_m=cell.sigma_h_m,
        parameters=FittedScanPose(**pose.model_dump()),
        registration_rms_m=rms,
        independent_accuracy_status=report["independent_accuracy_status"],
        method="4-parameter fit (x, y, z, heading), no scale or tilt; deterministic stride",
    )


def package(
    lot: LotPaths,
    viewer_html: Path | None = None,
    *,
    no_pdf: bool = False,
    fused: bool = False,
    alignment_scan: Path | None = None,
    alignment_metadata: Path | None = None,
    observations: Path | None = None,
    rules: Path | None = None,
    lock_path: Path | None = None,
) -> dict[str, Any]:
    if (alignment_scan is None) != (alignment_metadata is None):
        raise ValueError("provide --alignment-scan and --alignment-metadata together")
    if alignment_scan and viewer_html is None:
        raise ValueError("scan alignment requires the built viewer")
    work = lot.work
    exploration_path = lot.root / "exploration.json"
    exploration = (
        ExplorationLayout.model_validate_json(exploration_path.read_text(encoding="utf-8"))
        if exploration_path.is_file()
        else None
    )
    dem_path, mask_path, dem_sidecar = surface_inputs(lot, fused)
    needed = {
        dem_path.name: "clip",
        mask_path.name: "clip",
        "derive_mask.tif": "derive",
        "flow_mask.tif": "derive",
        "site.json": "resolve",
        "terrain.gpkg": "derive",
        "terrain.provenance.json": "derive",
        **{v: "derive" for v in FLOAT_RASTERS.values()},
    }
    for name, hint in needed.items():
        if not (work / name).exists():
            raise FileNotFoundError(f"{work / name} missing; run `slopepack {hint}` first")
    sidecars = [dem_sidecar, *(work / f"{n}.provenance.json" for n in FLOAT_RASTERS.values())]
    options_gpkg = lot.root / "options.gpkg"
    refuse_unsaved_edits(options_gpkg)
    has_checks = (work / "checks.json").exists() and (work / "options.json").exists()
    if options_gpkg.exists() and not has_checks:
        raise FileNotFoundError(
            f"{options_gpkg.name} exists but {work / 'checks.json'} does not: run `slopepack check`"
        )
    if has_checks and not options_gpkg.exists():
        raise FileNotFoundError(
            f"{work / 'checks.json'} exists but {options_gpkg.name} does not: "
            "remove the stale check outputs or restore the options file"
        )
    if has_checks and options_gpkg.stat().st_mtime > (work / "checks.json").stat().st_mtime:
        raise ValueError(f"{options_gpkg.name} is newer than checks.json: run `slopepack check`")
    extra = [work / "checks.json", work / "options.json", options_gpkg] if has_checks else []
    stamps = {"derive": work / "derive_surface.sha256"}
    if has_checks:
        stamps["check"] = work / "check_surface.sha256"
    surface_sha = hash_files([dem_path, mask_path, dem_sidecar], lot.root)
    for step, stamp in stamps.items():
        if stamp.is_file():
            if stamp.read_text() != surface_sha:
                raise ValueError(f"work outputs use a different DEM. Rerun slopepack {step}.")
            extra.append(stamp)
        elif fused:
            raise ValueError(
                f"work outputs do not identify the fused DEM. Rerun slopepack {step} --fused."
            )
    inputs = [work / n for n in needed] + sidecars + extra + ([viewer_html] if viewer_html else [])
    if exploration is not None:
        inputs.append(exploration_path)
    if alignment_scan and alignment_metadata:
        inputs.extend((alignment_scan, alignment_metadata))
    fitted = _fit_inputs(lot, fused)
    if fitted is not None:
        inputs.extend((lot.work / "scan_fit.json", fitted[1], fitted[2]))
    receipt = None
    if observations is not None:
        receipt = read_surfaces(observations, surface_sha)
        inputs.extend(observations / name for name in (*SURFACE_FILES, "observations.json"))
        inputs.append(work / "dem_sources.json")  # the ground's date feeds the stale flag
        if (lot.root / EAVE_FILE).is_file():
            inputs.append(lot.root / EAVE_FILE)  # the homeowner's confirmed eave heights
        if (lot.root / TREES_FILE).is_file():
            inputs.append(lot.root / TREES_FILE)  # the homeowner's tree decisions
    if has_checks:
        rule_pack = rules or resolve_rules_path(
            ProjectConfig.load(lot.project_yaml).rules, lot.root
        )
        check_inputs = [
            dem_path,
            mask_path,
            dem_sidecar,
            work / "site.json",
            options_gpkg,
            rule_pack,
        ]
        check_outputs = [work / "checks.json", work / "options.json", stamps["check"]]
        if Lock(lot.lock).is_stale("check", check_fingerprint(lot, check_inputs), check_outputs):
            raise ValueError(
                "design geometry or check results are stale. Run slopepack check first."
            )
        inputs.append(rule_pack)
    html = viewer_html.read_text(encoding="utf-8") if viewer_html else None
    compact = html is not None and 'id="terrain" data-encoding="gzip"' in html
    out_json, raw_bin, out_html = (
        lot.pack / "pack.json",
        lot.pack / "terrain.bin",
        lot.pack / "index.html",
    )
    gzip_bin = lot.pack / "terrain.bin.gz"
    out_bin = gzip_bin if compact else raw_bin
    out_dxf = lot.pack / "site.dxf"
    out_pdf = lot.pack / "sheet.pdf"
    data = lot.pack / "data"
    data_files = [data / name for name in DATA_FILES]
    produced = [out_json, out_bin, out_dxf, *data_files] + ([out_html] if viewer_html else [])
    if not no_pdf:
        produced.append(out_pdf)
    lock = Lock(lock_path or lot.lock)
    params = {
        "step": STEP,
        "version": STEP_VERSION,
        "viewer": viewer_html is not None,
        "playwright": None if no_pdf else version("playwright"),
        "alignment_scan": alignment_scan,
        "alignment_metadata": alignment_metadata,
    }
    fp = fingerprint(inputs, params, lot.root)
    notes: list[str] = []
    if not lock.is_stale(STEP, fp, produced):
        return {"skipped": True, "notes": notes}
    site = json.loads((work / "site.json").read_text(encoding="utf-8"))
    parcel = shape(site["parcel"]["geometry"])
    e, n = float(round(parcel.centroid.x)), float(round(parcel.centroid.y))
    options = load_options(options_gpkg) if has_checks else None
    surface = _surface(lot, fused)[0] if options is not None or exploration is not None else None
    if options is not None:
        assert surface is not None
        validate_grading(options, site, surface)
    if exploration is not None:
        _validate_exploration(exploration, site, e, n)
        assert surface is not None
        origin = Origin(e=e, n=n, h=origin_height(surface.z, surface.mask), method=ORIGIN_METHOD)
        # Every slider position shares the start edge, top and width and lies inside
        # the maximum rectangle. Check the union before shipping an interactive pack.
        validate_layout_surface(
            exploration, surface, origin, options, "hybrid", exploration.extended_depth_m
        )
    lock.invalidate(STEP)
    lot.pack.mkdir(parents=True, exist_ok=True)
    for f in (out_json, raw_bin, gzip_bin, out_html, out_dxf, out_pdf, *data_files):
        f.unlink(missing_ok=True)

    with rasterio.open(dem_path) as d:
        dem, transform = d.read(1), d.transform
        cell = float(d.res[0])
        d_ref = (d.transform, d.crs, d.shape)
    with rasterio.open(mask_path) as m:
        mask = m.read(1)
        _same_grid(m, d_ref)
    valid = (mask > 0) & (dem != NODATA)
    h0 = origin_height(dem, mask)

    with rasterio.open(work / "flow_mask.tif") as fm:
        flow_status = fm.read(1)
        _same_grid(fm, d_ref)
    with rasterio.open(work / "derive_mask.tif") as dm:
        derive_status = dm.read(1)
        _same_grid(dm, d_ref)
    arrays: list[tuple[str, np.ndarray]] = [
        ("z", np.where(valid, dem.astype("float64") - h0, np.nan).astype("float32")),
        ("status", mask.astype("uint8")),
        ("derive_status", derive_status.astype("uint8")),
        ("flow_status", flow_status.astype("uint8")),
    ]
    # The full-grid observed_* buffers serve the viewer's paired-surface layers, which assume the
    # federal DTM is the ground. In height-over-ground mode the federal DTM is a different
    # surface from the ground, so the buffers and the receipt are left out of the pack; the
    # `structures` section carries the project, date and accuracy it needs.
    show_observations = receipt is not None and receipt.mode == "hrdem-ground"
    if observations is not None and show_observations:
        for name in ("dtm", "dsm", "height"):
            with rasterio.open(observations / f"{name}.tif") as src:
                _same_grid(src, d_ref)
                values = src.read(1)
                values[values == src.nodata] = np.nan
                arrays.append((f"observed_{name}", values))
    if observations is not None:
        read_surfaces(observations, surface_sha)  # unchanged while it was read
    for name, tif in FLOAT_RASTERS.items():
        with rasterio.open(work / tif) as r:
            _same_grid(r, d_ref)
            a = r.read(1).astype("float32")
            a[a == r.nodata] = np.nan
        arrays.append((name, a))

    blob = bytearray()
    views: list[BufferView] = []
    for name, a in arrays:
        if a.shape != dem.shape:
            raise ValueError(f"{name} has shape {a.shape}, expected {dem.shape}")
        blob += b"\0" * (-len(blob) % 4)
        views.append(
            BufferView(name=name, dtype=str(a.dtype), offset=len(blob), length=int(a.size))  # type: ignore[arg-type]
        )
        blob += np.ascontiguousarray(a).astype(a.dtype.newbyteorder("<")).tobytes()

    contour_features = gdalcli.read_layer(work / "terrain.gpkg", "contours")
    contours = []
    for f in contour_features:
        p = f["properties"]
        contours.append(
            ContourLine(
                elev=round(p["elev"], 3),
                interval_m=p["interval_m"],
                index=bool(p["index"]),
                status=p["status"],
                prov=p["prov"],
                line=_local(f["geometry"]["coordinates"], e, n),
            )  # fmt: skip
        )
    spot_features = gdalcli.read_layer(work / "terrain.gpkg", "spots")
    spots = []
    for f in spot_features:
        p, (x, y) = f["properties"], f["geometry"]["coordinates"][:2]
        spots.append(
            Spot(kind=p["kind"], x=round(x - e, 2), y=round(y - n, 2), h=round(p["z"], 3),
                 sigma_v_m=p["sigma_v_m"], status=p["status"], prov=p["prov"])
        )  # fmt: skip

    provenance: dict[str, dict[str, Provenance]] = {}
    provenance["dem"] = dict(RasterProvenance.model_validate_json(dem_sidecar.read_text()).cells)
    for name, tif in FLOAT_RASTERS.items():
        provenance[name] = dict(read_raster_sidecar(work / tif).cells)
    provenance |= read_layer_provenance(work / "terrain.provenance.json")
    for key in ("parcel", "footprints", "dls"):
        if key in site["provenance"]:
            provenance[key] = {"all": Provenance.model_validate(site["provenance"][key])}
        elif key != "dls":
            raise ValueError(f"site.json has no provenance record for {key!r}; rerun `resolve`")
    values = {"measured": 1, "inferred": 2}
    class_buffers = {"dem": ClassBuffer(buffer="status", values=values)}
    for name in FLOAT_RASTERS:
        buf = "derive_status" if name in ("slope_pct", "aspect_deg") else "flow_status"
        class_buffers[name] = ClassBuffer(buffer=buf, values=values)

    dls = {k: str(v) for k, v in site["dls"].items() if v is not None}
    options_out: list[PackOption] = []
    keep_out: list[PackKeep] = []
    checks: ChecksDoc | None = None
    oj = None
    if has_checks:
        checks = ChecksDoc.model_validate_json((work / "checks.json").read_text(encoding="utf-8"))
        oj = json.loads((work / "options.json").read_text(encoding="utf-8"))
        for o in oj["options"]:
            options_out.append(
                PackOption(
                    option=o["option"],
                    terraces=[
                        PackTerrace(
                            id=t["id"],
                            level_m=round(t["level_m"], 3),
                            surface=t["surface"],
                            polygons=_polygons(shape(t["geometry"]), e, n),
                        )
                        for t in o["terraces"]
                    ],
                    walls=[
                        PackWall(
                            id=w["id"],
                            type=w["type"],
                            coords=[(x - e, y - n) for x, y in w["coords"]],
                            samples=[tuple(x) for x in w["samples"]],  # type: ignore[misc]
                        )
                        for w in o["walls"]
                    ],
                )
            )
        for k in oj["keep"]:
            keep_out.append(
                PackKeep(id=k["id"], kind=k["kind"], polygons=_polygons(shape(k["geometry"]), e, n))
            )
    structures = None
    if receipt is not None and observations is not None:
        structures, extra_provenance = build_structures(
            observations,
            receipt,
            site["footprints"],
            (e, n),
            _ground_acquired(work),
            parcel=parcel,
            ground_status=mask,
            ground_transform=transform,
            confirmed=read_eave_confirmations(lot.root),
            tree_decisions=read_tree_decisions(lot.root),
            parcel_sigma_h_m=site["provenance"]["parcel"].get("sigma_h_m"),
        )
        provenance |= extra_provenance
    preview = None
    if alignment_scan and alignment_metadata:
        info = ScanInfo.model_validate_json(alignment_metadata.read_text())
        scan_sha = content_sha256(alignment_scan)
        points = read_scan(alignment_scan, info.up_axis)
        if scan_sha != content_sha256(alignment_scan):
            raise ValueError("alignment scan changed while it was being read")
        stride = max(1, math.ceil(len(points) / MAX_PREVIEW_POINTS))
        preview = AlignmentScan(
            sha256=scan_sha,
            points=points[::stride].tolist(),
            input_up_axis=info.up_axis,
            source=info.source,
            acquired=info.acquired,
            sigma_v_m=info.sigma_v_m,
            sigma_h_m=info.sigma_h_m,
            method="metric Z-up conversion, deterministic stride through raw vertices",
            rms_limit_m=MAX_RMS_M,
        )
    fitted_layer = (
        _fitted_scan(fitted[0], fitted[1], fitted[2], (e, n, h0), dem_path) if fitted else None
    )
    pack = Pack(
        origin=Origin(
            e=e, n=n, h=h0,
            method=ORIGIN_METHOD,
        ),
        heightfield=Heightfield(
            width=dem.shape[1], height=dem.shape[0], cell_m=cell,
            x0=round(transform.c + cell / 2 - e, 6), y0=round(transform.f - cell / 2 - n, 6),
            buffers=views,
            encoding="gzip" if compact else "raw",
        ),
        layers=Layers(
            contours=contours,
            spots=spots,
            parcel=PolygonLayer(polygons=_polygons(parcel, e, n)),
            footprints=[
                PolygonLayer(polygons=_polygons(shape(f["geometry"]), e, n), kind=f.get("kind"),
                             area_m2=f.get("area_m2"))
                for f in site["footprints"]
            ],
        ),
        site=Site(
            name=site["name"],
            address=(site.get("address") or {}).get("matched"),
            roll_number=site["parcel"].get("roll_number"),
            dls=dls,
        ),
        options=options_out,
        keep=keep_out,
        checks=checks,
        provenance=provenance,
        class_buffers=class_buffers,
        alignment_scan=preview,
        fitted_scan=fitted_layer,
        exploration=exploration,
        observations=receipt if show_observations else None,
        structures=structures,
    )  # fmt: skip
    exclude = {
        k
        for k, v in (
            ("alignment_scan", preview),
            ("fitted_scan", fitted_layer),
            ("exploration", exploration),
            ("observations", receipt if show_observations else None),
            ("structures", structures),
        )
        if v is None
    }
    pack_text = pack.model_dump_json(exclude=exclude)
    atomic_write(out_json, pack_text)
    write_dxf(pack, out_dxf)
    if not no_pdf:
        write_sheet(pack, out_pdf)
    write_exports(data, pack, site, contour_features, spot_features, oj)
    terrain_bytes = gzip.compress(blob, compresslevel=6, mtime=0) if compact else bytes(blob)
    tmp = out_bin.with_name(out_bin.name + ".tmp")
    tmp.write_bytes(terrain_bytes)
    tmp.replace(out_bin)

    if html is not None:
        html = _embed_viewer(html, pack_text, terrain_bytes, compact)
        atomic_write(out_html, html)
    else:
        notes.append("viewer not built: index.html was omitted")
    total = sum(path.stat().st_size for path in produced)
    limit_mb = 15 if fused or preview else 2
    if total > limit_mb * 1_000_000:
        notes.append(
            f"pack is {total / 1e6:.2f} MB, over the {limit_mb} MB budget "
            "(a finer DEM grows terrain.bin; see docs/adr/0005)"
        )
    lock.record(STEP, fp, produced)
    return {"skipped": False, "notes": notes}
