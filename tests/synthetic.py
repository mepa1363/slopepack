"""Helpers that build exact-answer test inputs (options files, rule fixtures)."""

from pathlib import Path
from typing import Any

from shapely.geometry import mapping
from shapely.geometry.base import BaseGeometry

from slopepack import gdalcli


def feature(geom: BaseGeometry, **props: Any) -> dict[str, Any]:
    return {"type": "Feature", "geometry": mapping(geom), "properties": props}


def write_options(
    path: Path,
    terraces: list[dict[str, Any]] | None = None,
    walls: list[dict[str, Any]] | None = None,
    keep: list[dict[str, Any]] | None = None,
    srs: str = "EPSG:2955",
) -> Path:
    """Write an options.gpkg from GeoJSON features (see `feature`). Layers left None are omitted."""
    layers = {
        k: v for k, v in (("terraces", terraces), ("walls", walls), ("keep", keep)) if v is not None
    }
    gdalcli.write_layers(path, layers, srs=srs)
    return path
