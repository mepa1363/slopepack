"""derive: contours, slope, aspect and spot elevations from work/dem.tif. See docs/adr/0004.

Writes work/terrain.gpkg (vector layers contours, spots), work/slope_pct.tif, work/aspect_deg.tif,
work/derive_mask.tif, flow_dir_deg.tif, flow_acc_m2.tif and provenance sidecars.
"""

import json
import math
from typing import Any

import numpy as np
import rasterio
import shapely
from rasterio.features import shapes
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack import gdalcli
from slopepack import wbt as wbt_mod
from slopepack.project import Lock, LotPaths, atomic_write, fingerprint, hash_files
from slopepack.provenance import (
    Provenance,
    RasterProvenance,
    write_layer_provenance,
    write_raster_sidecar,
)
from slopepack.raster import NODATA, write_raster
from slopepack.steps.fuse import surface_inputs
from slopepack.steps.resolve import SIGMA_H_M
from slopepack.terrain import (
    ASPECT_K,
    aspect_deg,
    derived_status,
    horn_gradient,
    pick_interval,
    sample_bilinear,
    slope_pct,
    slope_sigma_pct,
    spot_sigma,
)
from slopepack.wbt import WBT_VERSION, condition_for_flow, count_new_pits, d_inf_flow

STEP = "derive"
STEP_VERSION = 2
CLASSES = {1: "measured", 2: "inferred"}
INFERRED_FLOW = 2  # flow cells whose heights were smoothed (noise-level pits)
INDEX_EVERY = 5  # every 5th contour is an index contour


def _class_polygon(mask: np.ndarray, transform: Any, value: int) -> BaseGeometry:
    polys = [
        shape(g)
        for g, v in shapes(mask.astype("uint8"), mask=mask == value, transform=transform)
        if v == value
    ]
    return unary_union(polys) if polys else shapely.Polygon()


def _line_parts(geom: BaseGeometry) -> list[BaseGeometry]:
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if geom.length > 1e-6 else []
    if hasattr(geom, "geoms"):
        return [p for g in geom.geoms for p in _line_parts(g)]
    return []


def _contours(
    dem_path: Any, z: np.ndarray, mask: np.ndarray, transform: Any, sigmas: dict[int, float],
    override: float | None,
) -> tuple[list[dict[str, Any]], dict[int, float], list[str]]:  # fmt: skip
    feats: list[dict[str, Any]] = []
    used: dict[int, float] = {}
    notes: list[str] = []
    zmin, zmax = float(np.nanmin(z)), float(np.nanmax(z))
    for cls, name in CLASSES.items():
        auto = pick_interval(sigmas[cls])
        if override is not None:
            if override < 2 * sigmas[cls] - 1e-12:
                raise ValueError(
                    f"interval {override} m is below 2 x sigma ({2 * sigmas[cls]:.3f} m) "
                    f"of {name} cells"
                )
            iv: float | None = override
        else:
            iv = auto
        if iv is None:
            notes.append(f"no contours for {name} cells: sigma {sigmas[cls]:.2f} m is too large")
            continue
        used[cls] = iv
        poly = _class_polygon(mask, transform, cls)
        if poly.is_empty:
            continue
        k0, k1 = math.ceil(zmin / iv - 1e-9), math.floor(zmax / iv + 1e-9)
        levels = [round(k * iv, 6) for k in range(k0, k1 + 1)]
        if not levels:
            continue
        for f in gdalcli.contour(dem_path, levels, NODATA):
            elev = round(float(f["properties"]["elev"]), 6)
            for part in _line_parts(shape(f["geometry"]).intersection(poly)):
                feats.append(
                    {
                        "type": "Feature",
                        "geometry": mapping(part),
                        "properties": {
                            "elev": elev,
                            "interval_m": iv,
                            "index": round(elev / iv) % INDEX_EVERY == 0,
                            "status": name,
                            "prov": f"contours.{name}",
                        },
                    }
                )
    return feats, used, notes


def _vertices(geom: BaseGeometry) -> list[tuple[float, float]]:
    parts = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
    out: list[tuple[float, float]] = []
    for p in parts:
        out.extend(list(p.simplify(0.25).exterior.coords)[:-1])
    return out


def _spots(
    z: np.ndarray, mask: np.ndarray, status: np.ndarray, grad_pct: np.ndarray, transform: Any,
    sigmas: dict[int, float], site: dict[str, Any],
) -> list[dict[str, Any]]:  # fmt: skip
    spots: list[dict[str, Any]] = []

    def add(kind: str, x: float, y: float, value: float | None = None) -> None:
        fc, fr = (~transform) @ (x, y)
        r, c = int(math.floor(fr)), int(math.floor(fc))
        if not (0 <= r < z.shape[0] and 0 <= c < z.shape[1]) or status[r, c] == 0:
            return
        h = value if value is not None else sample_bilinear(z, transform, x, y)
        if not math.isfinite(h):
            return
        if value is not None:  # a DEM cell itself: its position is exact, so no horizontal term
            cls = int(mask[r, c])
            sigma = sigmas[cls]
        else:
            cls = int(status[r, c])
            if not math.isfinite(grad_pct[r, c]):
                return  # no gradient here, so the horizontal term is unknown: drop the spot
            sigma = spot_sigma(sigmas[cls], SIGMA_H_M, grad_pct[r, c] / 100.0)
        spots.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [x, y]},
                "properties": {
                    "kind": kind,
                    "z": h,
                    "sigma_v_m": sigma,
                    "status": CLASSES[cls],
                    "prov": f"spots.{CLASSES[cls]}",
                },
            }
        )

    parcel = shape(site["parcel"]["geometry"])
    for x, y in _vertices(parcel):
        add("parcel_corner", x, y)
    for fp in site["footprints"]:
        for x, y in _vertices(shape(fp["geometry"])):
            add("house_corner", x, y)
    rows, cols = np.indices(z.shape)
    xs, ys = transform @ (cols + 0.5, rows + 0.5)
    ok = (mask == 1) & np.isfinite(z) & shapely.contains_xy(parcel, xs, ys)
    if ok.any():
        idx = np.flatnonzero(ok.ravel())  # row-major: ties go to the first cell
        zs = z.ravel()[idx]
        for kind, k in (("high", int(np.argmax(zs))), ("low", int(np.argmin(zs)))):
            i = idx[k]
            add(kind, float(xs.ravel()[i]), float(ys.ravel()[i]), float(z.ravel()[i]))
    return spots


def derive(lot: LotPaths, interval: float | None = None, *, fused: bool = False) -> dict[str, Any]:
    dem_path, mask_path, side = surface_inputs(lot, fused)
    site_path = lot.work / "site.json"
    for need, hint in ((dem_path, "clip"), (mask_path, "clip"), (site_path, "resolve")):
        if not need.exists():
            raise FileNotFoundError(f"{need} missing; run `slopepack {hint}` first")
    outputs = {
        "gpkg": lot.work / "terrain.gpkg",
        "slope": lot.work / "slope_pct.tif",
        "aspect": lot.work / "aspect_deg.tif",
        "mask": lot.work / "derive_mask.tif",
        "flow_dir": lot.work / "flow_dir_deg.tif",
        "flow_acc": lot.work / "flow_acc_m2.tif",
        "flow_mask": lot.work / "flow_mask.tif",
        "prov": lot.work / "terrain.provenance.json",
        "surface": lot.work / "derive_surface.sha256",
    }
    sidecars = [
        outputs[k].with_name(outputs[k].name + ".provenance.json")
        for k in ("slope", "aspect", "flow_dir", "flow_acc")
    ]
    produced = [*outputs.values(), *sidecars]
    sidecar = RasterProvenance.model_validate_json(side.read_text())
    sigmas = {1: sidecar.cells["measured"].sigma_v_m, 2: sidecar.cells["inferred"].sigma_v_m}
    # Slope and aspect noise comes from the cell-to-cell random part only; a shared offset
    # (e.g. a datum shift) does not change slope. Sources that do not split it use the total.
    rand = {
        1: sidecar.cells["measured"].sigma_random_m or sigmas[1],
        2: sidecar.cells["inferred"].sigma_random_m or sigmas[2],
    }
    params = {
        "step": STEP,
        "version": STEP_VERSION,
        "sigmas": sigmas,
        "sigmas_random": rand,
        "interval": interval,
        "sigma_h": SIGMA_H_M,
        "wbt": WBT_VERSION,
        "gdal": [gdalcli.tool_version("gdal_contour"), gdalcli.tool_version("ogr2ogr")],
    }
    surface_sha = hash_files([dem_path, mask_path, side], lot.root)
    fp = fingerprint([dem_path, mask_path, side, site_path], params, lot.root)
    if interval is not None and not (math.isfinite(interval) and interval > 0):
        raise ValueError(f"interval must be a positive number of metres, got {interval}")
    if interval is not None:
        for cls, sg in sigmas.items():
            if interval < 2 * sg - 1e-12:
                raise ValueError(
                    f"interval {interval} m is below 2 x sigma ({2 * sg:.3f} m) "
                    f"of {CLASSES[cls]} cells"
                )
    lock = Lock(lot.lock)
    if not lock.is_stale(STEP, fp, produced):
        return {"skipped": True, "notes": []}
    lock.invalidate(STEP)
    for f in produced:  # a failure below must not leave the previous run looking valid
        f.unlink(missing_ok=True)

    with rasterio.open(dem_path) as d, rasterio.open(mask_path) as m:
        transform, cell = d.transform, float(d.res[0])
        raw = d.read(1)
        mask = m.read(1)
    valid = (mask > 0) & (raw != NODATA) & np.isfinite(raw)
    z = np.where(valid, raw, np.nan).astype("float64")
    site = json.loads(site_path.read_text())

    status = derived_status(mask)
    gx, gy = horn_gradient(z, valid, cell)
    sigma_slope = np.where(
        status == 2, slope_sigma_pct(rand[2], cell), slope_sigma_pct(rand[1], cell)
    )
    slope = slope_pct(gx, gy)
    aspect = aspect_deg(gx, gy, min_slope_pct=ASPECT_K * sigma_slope)

    lines, used, notes = _contours(dem_path, z, status, transform, sigmas, interval)
    spots = _spots(z, mask, status, slope, transform, sigmas, site)
    gdalcli.write_layers(outputs["gpkg"], {"contours": lines, "spots": spots})

    write_raster(
        outputs["slope"], np.where(np.isfinite(slope), slope, NODATA), transform, "float32", NODATA
    )
    write_raster(
        outputs["aspect"],
        np.where(np.isfinite(aspect), aspect, NODATA),
        transform,
        "float32",
        NODATA,
    )
    write_raster(outputs["mask"], status, transform, "uint8", None)
    # Flow: inferred cells (the house) are nodata, so the building is an obstacle (ADR 0004).
    flow_valid = valid & (mask == 1)
    # Fill pits that are within the measurement noise (twice the random sigma of measured cells);
    # real depressions stay as ponding (ADR 0004). Heights in the outputs are never changed.
    wbt_mod.RETRIES.clear()
    z_flow, conditioned = condition_for_flow(z, flow_valid, transform, max_depth_m=2 * rand[1])
    new_pits = count_new_pits(z, z_flow, flow_valid, conditioned) if conditioned.any() else 0
    direction, area = d_inf_flow(z_flow, flow_valid, transform)
    notes.extend(wbt_mod.RETRIES)
    if conditioned.any():
        notes.append(
            f"flow: {int(conditioned.sum())} cells ({conditioned.sum() * cell * cell:.2f} m2) in "
            "noise-level pits were smoothed before routing; marked inferred in flow_mask.tif"
        )
    if new_pits:
        notes.append(f"flow: smoothing left {new_pits} cells without a lower neighbour")
    flow_status = np.where(flow_valid, np.where(conditioned, INFERRED_FLOW, 1), 0).astype("uint8")
    write_raster(outputs["flow_mask"], flow_status, transform, "uint8", None)
    # Direction is as noisy as aspect: publish it only where aspect is known.
    direction = np.where((direction == -1) | np.isfinite(aspect), direction, np.nan)
    for key, arr in (("flow_dir", direction), ("flow_acc", area)):
        write_raster(
            outputs[key], np.where(np.isfinite(arr), arr, NODATA), transform, "float32", NODATA
        )

    base = {cls: sidecar.cells[name] for cls, name in CLASSES.items()}

    def derived(cls: int, method: str, **extra: Any) -> Provenance:
        b = base[cls]
        return Provenance(
            source=f"derived from {b.source}",
            project=b.project,
            acquired=b.acquired,
            method=method,
            status=b.status,
            sigma_v_m=b.sigma_v_m,
            sigma_from=extra.pop("sigma_from", b.sigma_from),
            dims=3,
            **extra,
        )

    layers = {
        "contours": {
            CLASSES[c]: derived(
                c, f"gdal_contour at {iv:g} m interval (>= 2 x sigma), clipped to cell class"
            )
            for c, iv in used.items()
        },
        "spots": {
            CLASSES[c]: derived(
                c, "bilinear height at the point; sigma includes 2 m horizontal error x gradient"
            )
            for c in CLASSES
        },
    }
    write_layer_provenance(outputs["prov"], layers)
    for key, name in (("flow_dir", "flow_dir_deg"), ("flow_acc", "area_m2")):
        if key == "flow_dir":
            method = (
                "D-infinity flow direction (WhiteboxTools); -1 = no downslope neighbour; "
                f"nodata where slope is below {ASPECT_K} x its noise (direction not known)"
            )
        else:
            method = (
                "D-infinity contributing area (WhiteboxTools), own cell included, counted only "
                "from terrain inside the clip; indicative: it is driven by per-cell directions "
                "that are noise on gentle ground"
            )
        method += (
            "; roofline cells are nodata (the house is an obstacle); "
            "pits within 2 x the random sigma / sqrt(cells) are smoothed, deeper ones stay"
        )
        cells = {"measured": derived(1, method, quantity=name, sigma_from="assumed")}
        if conditioned.any():
            cells["inferred"] = derived(
                2,
                method + "; THESE cells lie in a noise-level pit whose heights were smoothed "
                "before routing, so direction and area there are inferred",
                quantity=name,
                sigma_from="assumed",
            )
        write_raster_sidecar(
            outputs[key],
            RasterProvenance(
                cells=cells,
                mask_file=outputs["flow_mask"].name,
                mask_values={"outside": 0, "measured": 1, "inferred": INFERRED_FLOW},
            ),
        )
    for key, name in (("slope", "slope_pct"), ("aspect", "aspect_deg")):
        cells = {}
        for c, label in CLASSES.items():
            s = float(slope_sigma_pct(rand[c], cell))
            if key == "slope":
                cells[label] = derived(
                    c, "Horn 3x3 gradient", quantity=name, sigma=s, sigma_from="assumed"
                )
            else:
                cells[label] = derived(
                    c,
                    f"Horn 3x3 downslope azimuth; nodata below {ASPECT_K * s:.1f} % slope "
                    f"({ASPECT_K} x slope noise, 5 % false-direction rate)",
                    quantity="slope_pct",  # sigma is the slope noise used as the mask threshold
                    sigma=s,
                    sigma_from="assumed",
                )
        write_raster_sidecar(
            outputs[key],
            RasterProvenance(
                cells=cells,
                mask_file=outputs["mask"].name,
                mask_values={"outside": 0, "measured": 1, "inferred": 2},
            ),
        )
    atomic_write(outputs["surface"], surface_sha)
    lock.record(STEP, fp, produced)
    return {"skipped": False, "notes": notes}
