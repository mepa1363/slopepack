"""Materialize Spatial AI benchmark fixtures using only synthetic, local inputs."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import numpy as np
import rasterio
import shapely
from rasterio.transform import from_origin
from shapely.geometry import LineString, box, mapping

from slopepack.options import OptionsError, load_options
from slopepack.project import LotPaths, ProjectConfig
from slopepack.qa_calibration import content_sha256
from slopepack.raster import NODATA, write_raster
from slopepack.scene_contract import Geometry, SceneManifest
from slopepack.steps.check import check
from slopepack.steps.clip import clip
from slopepack.steps.scene import compile_scene
from tests.synthetic import feature, write_options

CORPUS_PATH = Path(__file__).parent / "fixtures" / "spatial" / "corpus" / "corpus-v1.json"


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n")


def _asset(root: Path, path: Path) -> dict[str, str]:
    return {"path": path.relative_to(root).as_posix(), "sha256": content_sha256(path)}


def _scene_geometry_digest(scene_path: Path, scene: SceneManifest) -> str:
    """Hash local topology independent of vertex enumeration and file encoding."""
    objects = []
    for item in sorted(scene.objects, key=lambda obj: obj.id):
        variants = []
        for asset in (item.geometry, item.visible_geometry):
            if asset is None:
                variants.append(None)
                continue
            mesh = Geometry.model_validate_json((scene_path.parent / asset.path).read_bytes())
            coords = [tuple(round(x * 1_000_000) for x in point) for point in mesh.vertices]
            stride = 3 if mesh.primitive == "triangles" else 2
            primitives = sorted(
                sorted(coords[j] for j in mesh.indices[i : i + stride])
                for i in range(0, len(mesh.indices), stride)
            )
            variants.append([mesh.primitive, primitives])
        objects.append([item.id, item.kind, item.role, item.protected, item.height_basis, variants])
    origin = scene.origin.e, scene.origin.n, scene.origin.h
    return hashlib.sha256(json.dumps([origin, objects], separators=(",", ":")).encode()).hexdigest()


def _options(lot: LotPaths, site: dict, date: str, *, invalid: bool = False) -> Path:
    e, n, h = site["origin"]
    terraces = [
        feature(
            box(e + w, n + s, e + u, n + v),
            option=row["option"],
            level_m=h + row["height_m"],
            surface="patio",
        )
        for row in site["terraces"]
        for w, s, u, v in [row["bounds"]]
    ]
    walls = [
        feature(
            LineString([(e + x, n + y) for x, y in row["points"]]),
            option=row["option"],
            type="block",
        )
        for row in site["walls"]
    ]
    keep = [
        feature(box(e + w, n + s, e + u, n + v), kind="tree")
        for mask in site["masks"]["protected"]
        for w, s, u, v in [mask["plan_bounds"]]
    ]
    path = lot.root / ("invalid-options.gpkg" if invalid else "options.gpkg")
    if invalid:
        terraces.append(terraces[0])
    with patch.dict(os.environ, {"OGR_CURRENT_DATE": f"{date}T12:00:00Z"}):
        write_options(path, terraces=terraces, walls=walls, keep=keep)
    timestamp = datetime.fromisoformat(date).replace(tzinfo=UTC, hour=12).timestamp()
    os.utime(path, (timestamp, timestamp))
    return path


def _make_lot(lot: LotPaths, site: dict, date: str, cell: float) -> list[Path]:
    lot.ensure()
    ProjectConfig(name=site["id"], address="Synthetic benchmark").save(lot.project_yaml)
    e, n, h = site["origin"]
    pw, ps, pe, pn = site["parcel"]
    rw, rs, re, rn = site["roof"]
    parcel = box(e + pw, n + ps, e + pe, n + pn)
    roof = box(e + rw, n + rs, e + re, n + rn)
    prov = {
        "source": "Synthetic spatial benchmark",
        "method": "Defined plan bounds",
        "acquired": date,
        "status": "measured",
        "sigma_h_m": 0.05,
        "sigma_from": "assumed",
        "dims": 2,
    }
    site_path = lot.work / "site.json"
    _write_json(
        site_path,
        {
            "name": site["id"],
            "crs": "EPSG:2955",
            "parcel": {"geometry": mapping(parcel)},
            "footprints": [{"id": "benchmark-roof", "geometry": mapping(roof)}],
            "provenance": {"parcel": prov, "footprints": prov},
        },
    )
    margin = 9
    west, south, east, north = e + pw - margin, n + ps - margin, e + pe + margin, n + pn + margin
    width, height = round((east - west) / cell), round((north - south) / cell)
    columns = west + (np.arange(width, dtype=np.float64) + 0.5) * cell - e
    grade = site["terrain"]
    levels = h + np.where(columns > grade["step_edge_e"], grade["step_height_m"], 0)
    raw = lot.raw / "synthetic-ground.tif"
    write_raster(
        raw,
        np.broadcast_to(levels, (height, width)),
        from_origin(west, north, cell, cell),
        "float32",
        NODATA,
    )
    sources = lot.work / "dem_sources.json"
    _write_json(
        sources,
        {
            "vertical_datum": "CGVD2013",
            "selected": {
                "id": "Synthetic-Spatial-Benchmark",
                "epsg": 2955,
                "acquired": date,
                "resolution_m": cell,
                "raw_file": raw.relative_to(lot.root).as_posix(),
            },
        },
    )
    clip(lot)
    options = _options(lot, site, date)
    check(lot)
    cameras = lot.root / "cameras.json"
    _write_json(cameras, site["cameras"])
    return [lot.project_yaml, raw, site_path, sources, options, cameras]


def _invalid_edit(lot: LotPaths, site: dict, date: str) -> dict[str, str | bool]:
    accepted = [lot.work / "dem.tif", lot.work / "dem_mask.tif", lot.root / "options.gpkg"]
    digests = [content_sha256(path) for path in accepted]
    draft = _options(lot, site, date, invalid=True)
    try:
        load_options(draft)
    except OptionsError as error:
        if "overlap" not in str(error):
            raise
    else:
        raise ValueError("benchmark invalid edit unexpectedly passed validation")
    intact = [content_sha256(path) for path in accepted] == digests
    if not intact:
        raise ValueError("rejecting the invalid edit changed accepted inputs")
    return {
        "site": site["id"],
        "status": "rejected",
        "reason": "overlapping_same_option_terraces",
        "accepted_assets_unchanged": intact,
    }


def build_benchmark(
    root: Path,
    *,
    splits: set[str] | None = None,
    site_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Build the selected independent sites and emit their per-file digests."""
    root = root.resolve()
    if root.exists():
        raise FileExistsError(root)
    with TemporaryDirectory(prefix=".spatial-benchmark-", dir=root.parent) as temporary:
        staging = Path(temporary) / "corpus"
        manifest = _build_benchmark(staging, splits=splits, site_ids=site_ids)
        if root.exists():
            raise FileExistsError(root)
        staging.rename(root)
    return manifest


def _build_benchmark(
    root: Path,
    *,
    splits: set[str] | None,
    site_ids: set[str] | None,
) -> dict[str, Any]:
    data = CORPUS_PATH.read_bytes()
    source = json.loads(data)
    date, cell = source["source_date"], source["cell_m"]
    selected = [
        site
        for site in source["sites"]
        if (splits is None or site["split"] in splits)
        and (site_ids is None or site["id"] in site_ids)
    ]
    if not selected:
        raise ValueError("no benchmark sites matched the selection")
    root.mkdir()
    manifest = {
        "version": 1,
        "corpus_sha256": hashlib.sha256(data).hexdigest(),
        "coordinate_system": source["coordinate_system"],
        "environment": {
            "os": platform.system(),
            "architecture": platform.machine(),
            "processor": platform.processor() or None,
            "logical_cpus": os.cpu_count(),
            "renderer": None,
            "gpu": None,
            "python": platform.python_version(),
            "numpy": np.__version__,
            "shapely": shapely.__version__,
            "rasterio_gdal": rasterio.__gdal_version__,
            "ogr": subprocess.check_output(["ogr2ogr", "--version"], text=True).strip(),
        },
        "sites": {},
        "invalid_edit": None,
        "real_hillside": {"status": "pending_consent_and_local_fixture"},
    }
    for site in selected:
        lot = LotPaths(root / site["id"])
        inputs = _make_lot(lot, site, date, cell)
        alternatives = {}
        for selection in ("A", "B"):
            scene_file = compile_scene(
                lot,
                lot.root / f"scene-{selection.lower()}",
                option=selection,
                cameras=lot.root / "cameras.json",
            )
            scene = SceneManifest.model_validate_json(scene_file.read_bytes())
            alternatives[selection] = {
                "manifest": _asset(root, scene_file),
                "geometry_sha256": _scene_geometry_digest(scene_file, scene),
                "files": [
                    _asset(root, path)
                    for path in sorted(scene_file.parent.rglob("*"))
                    if path.is_file() and path != scene_file
                ],
                "camera_ids": [camera.id for camera in scene.cameras],
            }
        manifest["sites"][site["id"]] = {
            "split": site["split"],
            "sources": [_asset(root, path) for path in inputs],
            "alternatives": alternatives,
            "annotations": site["annotations"],
            "mask_annotations": site["masks"],
        }
        if site["id"] == source["invalid_edit"]["site"]:
            manifest["invalid_edit"] = _invalid_edit(lot, site, date)
    _write_json(root / "benchmark.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=("development", "held-out"), action="append")
    args = parser.parse_args()
    build_benchmark(args.output, splits=set(args.split) if args.split else None)
    print(args.output / "benchmark.json")


if __name__ == "__main__":
    main()
