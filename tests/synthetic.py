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
    objects: list[dict[str, Any]] | None = None,
    stamps: list[dict[str, Any]] | None = None,
) -> Path:
    """Write an options.gpkg from GeoJSON features (see `feature`). Layers left None are omitted."""
    layers = {
        k: v
        for k, v in (
            ("terraces", terraces),
            ("walls", walls),
            ("keep", keep),
            ("objects", objects),
            ("stamps", stamps),
        )
        if v is not None
    }
    gdalcli.write_layers(path, layers, srs=srs)
    return path


def plane_surface(
    a: float = 0.1,
    b: float = 0.0,
    extent: tuple[float, float, float, float] = (-20.0, -20.0, 20.0, 20.0),
    cell: float = 0.2,
    sigmas: tuple[float, float, float, float] = (0.05, 0.03, 0.25, 0.20),
    base: float = 1000.0,
):
    """An in-memory Surface z = base + a*x + b*y over ``extent`` (EPSG:2955-like local metres).

    ``sigmas`` = (sigma_v measured, random measured, sigma_v inferred, random inferred), so the
    systematic part is sqrt(0.05^2 - 0.03^2) = 0.04 exactly. Cell centres carry the plane value.
    """
    import numpy as np
    from rasterio.transform import from_origin

    from slopepack.design import Sigmas, Surface

    x0, y0, x1, y1 = extent
    n, m = round((x1 - x0) / cell), round((y1 - y0) / cell)
    cols, rows = np.meshgrid(np.arange(n) + 0.5, np.arange(m) + 0.5)
    xs, ys = x0 + cols * cell, y1 - rows * cell
    z = base + a * xs + b * ys
    return Surface(
        z=z,
        mask=np.ones((m, n), dtype="uint8"),
        transform=from_origin(x0, y1, cell, cell),
        sigmas=Sigmas(*sigmas),
    )


def object_feature(
    kind: str,
    geometry: BaseGeometry,
    option: str = "A",
    studio_id: str | None = None,
    params: dict[str, Any] | None = None,
    sigma_v_m: float | None = 0.1,
) -> dict[str, Any]:
    """A feature of the `objects` layer: params and provenance are stored as JSON text."""
    import json

    from slopepack import objects

    props: dict[str, Any] = {
        "kind": kind,
        "option": option,
        "heading_deg": 0.0,
        "params": json.dumps(params or objects.default_params(kind)),
        "status": "designed",
        "provenance": json.dumps(
            {
                "source": "studio",
                "method": "test",
                "acquired": "2026-12-01",
                "status": "designed",
                "sigma_v_m": sigma_v_m,
            }
        ),
    }
    if studio_id:
        props["studio_id"] = studio_id
    return feature(geometry, **props)


def stamp_feature(
    kind: str,
    geometry: BaseGeometry,
    params: dict[str, tuple[Any, str]],
    option: str = "A",
    studio_id: str | None = None,
) -> dict[str, Any]:
    """A feature of the `stamps` layer: `params` maps a name to (value, source)."""
    import json

    props: dict[str, Any] = {
        "kind": kind,
        "option": option,
        "params": json.dumps({k: {"value": v, "source": src} for k, (v, src) in params.items()}),
        "status": "designed",
        "provenance": json.dumps(
            {
                "source": "studio",
                "method": "test",
                "acquired": "2026-12-01",
                "status": "designed",
                "sigma_v_m": None,
            }
        ),
    }
    if studio_id:
        props["studio_id"] = studio_id
    return feature(geometry, **props)
