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


def write_layers(gpkg: Path, layers: dict[str, list[dict[str, Any]]]) -> None:
    """Write GeoJSON-feature layers to a new GeoPackage in EPSG:2955, atomically."""
    tmp = gpkg.with_name(gpkg.stem + ".tmp.gpkg")
    tmp.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as d:
        for i, (name, feats) in enumerate(layers.items()):
            src = Path(d) / f"{name}.geojson"
            src.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
            args = ["-f", "GPKG", "-a_srs", WORKING_CRS, "-nln", name]
            if i:
                args.append("-update")
            run("ogr2ogr", [*args, str(tmp), str(src)])
    os.replace(tmp, gpkg)


def read_layer(gpkg: Path, layer: str) -> list[dict[str, Any]]:
    out = run("ogr2ogr", ["-f", "GeoJSON", "/vsistdout/", str(gpkg), layer])
    return json.loads(out)["features"]


def layer_srs_epsg(gpkg: Path, layer: str) -> int | None:
    """EPSG code of a layer's SRS, read from the GeoPackage with ogrinfo."""
    info = run("ogrinfo", ["-so", str(gpkg), layer])
    m = re.search(
        r'ID\["EPSG",(\d+)\]\]\s*$', info.split("Layer SRS WKT:")[-1].split("\n\n")[0], re.M
    )
    return int(m.group(1)) if m else None
