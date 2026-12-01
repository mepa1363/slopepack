"""Thin wrappers over the GDAL command-line tools (gdal_contour, ogr2ogr)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from slopepack.geodesy import WORKING_CRS


class GdalError(RuntimeError):
    """A GDAL tool is missing or failed."""


def run(tool: str, args: list[str]) -> str:
    exe = shutil.which(tool)
    if exe is None:
        raise GdalError(
            f"{tool} not found; install GDAL (apt install gdal-bin / brew install gdal)"
        )
    r = subprocess.run([exe, *args], capture_output=True, text=True, check=False, timeout=300)
    if r.returncode != 0:
        raise GdalError(f"{tool} failed: {r.stderr.strip()[-500:]}")
    return r.stdout


def tool_version(tool: str) -> str:
    return run(tool, ["--version"]).strip()


def contour(dem: Path, levels: list[float], nodata: float) -> list[dict[str, Any]]:
    """Contour lines at exact levels, as GeoJSON features with an ``elev`` property."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "c.geojson"
        run(
            "gdal_contour",
            ["-a", "elev", "-snodata", f"{nodata:g}", "-fl", *[repr(v) for v in levels],
             "-f", "GeoJSON", str(dem), str(out)],
        )  # fmt: skip
        return json.loads(out.read_text())["features"]


def write_layers(
    gpkg: Path,
    layers: dict[str, list[dict[str, Any]]],
    srs: str = WORKING_CRS,
    *,
    spatial_index: bool = True,
) -> None:
    """Write GeoJSON-feature layers to a new GeoPackage (default EPSG:2955), atomically."""
    tmp = gpkg.with_name(gpkg.stem + ".tmp.gpkg")
    tmp.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as d:
        for i, (name, feats) in enumerate(layers.items()):
            src = Path(d) / f"{name}.geojson"
            src.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
            args = ["-f", "GPKG", "-a_srs", srs, "-nln", name]
            if not spatial_index:
                args.extend(["-lco", "SPATIAL_INDEX=NO"])
            if i:
                args.append("-update")
            run("ogr2ogr", [*args, str(tmp), str(src)])
    os.replace(tmp, gpkg)


def read_layer(gpkg: Path, layer: str, preserve_fid: bool = False) -> list[dict[str, Any]]:
    """Features of a layer as GeoJSON dicts; with ``preserve_fid`` each has its GeoPackage fid
    in ``id``."""
    args = ["-f", "GeoJSON", "/vsistdout/", str(gpkg), layer]
    if preserve_fid:
        args.append("-preserve_fid")
    return json.loads(run("ogr2ogr", args))["features"]


def list_layers(gpkg: Path) -> list[tuple[str, str]]:
    """(name, geometry type) of every layer, in file order. A layer that holds mixed geometry types
    (the `objects` layer: polygons and fence lines) is listed without a type, so it reads
    "Unknown"."""
    out = run("ogrinfo", ["-so", str(gpkg)])
    return [
        (m.group(1), m.group(2) or "Unknown")
        for m in re.finditer(r"^\d+: (\S+)(?: \((.*)\))?\s*$", out, flags=re.MULTILINE)
    ]


def layer_srs_epsg(gpkg: Path, layer: str) -> int | None:
    """EPSG code of a layer's SRS, read from the GeoPackage with ogrinfo."""
    info = run("ogrinfo", ["-so", str(gpkg), layer])
    m = re.search(
        r'ID\["EPSG",(\d+)\]\]\s*$', info.split("Layer SRS WKT:")[-1].split("\n\n")[0], re.M
    )
    return int(m.group(1)) if m else None
