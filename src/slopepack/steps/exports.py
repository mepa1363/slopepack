"""Publish projected vectors, geographic GeoJSON, and tabular check results."""

import csv
import io
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from shapely.geometry import mapping, shape

from slopepack import gdalcli
from slopepack.checkschema import ChecksDoc, Conflict, Drainage, Quantity, WallCheck
from slopepack.geodesy import WGS84, WORKING_CRS, WORKING_VDATUM, reproject_geometry
from slopepack.packschema import Pack
from slopepack.project import atomic_write

FILES = ("site.gpkg", "site.geojson", "spots.csv", "checks.csv", "provenance.json")
SPOT_COLUMNS = (
    "kind",
    "easting",
    "northing",
    "z",
    "sigma_v_m",
    "status",
    "provenance",
    "horizontal_crs",
    "vertical_datum",
)
CHECK_COLUMNS = (
    "option",
    "check",
    "value",
    "low",
    "high",
    "sigma",
    "unit",
    "status",
    "reason",
    "provenance",
    "method",
)


def _feature(geometry: dict, properties: dict) -> dict:
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def _layers(
    site: dict, contours: list[dict], spots: list[dict], options: dict | None
) -> dict[str, list[dict]]:
    layers = {
        "parcel": [_feature(site["parcel"]["geometry"], {"prov": "parcel.all"})],
        "footprints": [
            _feature(
                f["geometry"],
                {"kind": f["kind"], "area_m2": f["area_m2"], "prov": "footprints.all"},
            )
            for f in site["footprints"]
        ],
        "contours": contours,
        "spots": spots,
    }
    if options:
        layers["terraces"] = [
            _feature(
                t["geometry"],
                {
                    "id": t["id"],
                    "option": o["option"],
                    "surface": t["surface"],
                    "level_m": t["level_m"],
                    "prov": "checks.options",
                },
            )
            for o in options["options"]
            for t in o["terraces"]
        ]
        layers["walls"] = [
            _feature(
                {"type": "LineString", "coordinates": w["coords"]},
                {"id": w["id"], "option": o["option"], "type": w["type"], "prov": "checks.options"},
            )
            for o in options["options"]
            for w in o["walls"]
        ]
        layers["keep"] = [
            _feature(k["geometry"], {"id": k["id"], "kind": k["kind"], "prov": "checks.options"})
            for k in options["keep"]
        ]
    return {
        name: [
            _feature(
                f["geometry"],
                f["properties"]
                | (
                    {"vertical_datum": WORKING_VDATUM}
                    if name in ("contours", "spots", "terraces")
                    else {}
                ),
            )
            for f in features
        ]
        for name, features in layers.items()
        if features
    }


def _check_rows(node: object, path: str = "") -> Iterator[dict[str, Any]]:
    if isinstance(node, Quantity):
        yield {
            "check": path,
            "value": node.value,
            "low": node.low,
            "high": node.high,
            "sigma": node.sigma,
            "unit": node.unit,
            "status": node.status,
            "reason": node.reason,
            "provenance": " ".join(f"checks.{key}" for key in node.prov),
            "method": node.method,
        }
        return
    if isinstance(node, (Conflict, Drainage, WallCheck)):
        if isinstance(node, WallCheck):
            q = node.combined_height_m if node.combined_with else node.max_height_m
            status = {
                True: "permit review required",
                False: "below permit screen",
                None: "unknown",
            }[node.permit]
            reason = node.reason
        elif isinstance(node, Conflict):
            q, status = node.overlap_m2, node.status
            reason = f"{node.kind} ({node.a} / {node.b})"
        else:
            q, status, reason = node.min_fall_pct, node.status, node.reason
        refs = " ".join(f"checks.{key}" for key in q.prov) if q else ""
        yield {"check": path, "status": status, "reason": reason, "provenance": refs}
    if isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from _check_rows(getattr(node, name), f"{path}.{name}" if path else name)
    elif isinstance(node, list):
        for i, element in enumerate(node, 1):
            yield from _check_rows(element, f"{path}[{getattr(element, 'id', i)}]")


def _checks(checks: ChecksDoc | None) -> Iterator[dict[str, Any]]:
    if checks is None:
        return
    if checks.existing_drainage is not None:
        yield from _check_rows(checks.existing_drainage, "existing_drainage")
    for option in checks.options:
        for row in _check_rows(option):
            yield {"option": option.option, **row}
    for reason in checks.not_checked:
        yield {"check": "not_checked", "status": "unknown", "reason": reason}


def _csv(path: Path, columns: tuple[str, ...], rows: Iterator[dict[str, Any]]) -> None:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(path, stream.getvalue())


def write_exports(
    directory: Path,
    pack: Pack,
    site: dict,
    contours: list[dict],
    spots: list[dict],
    options: dict | None,
) -> None:
    directory.mkdir(exist_ok=True)
    layers = _layers(site, contours, spots, options)
    gdalcli.write_layers(directory / "site.gpkg", layers, spatial_index=False)
    geographic = [
        _feature(
            mapping(reproject_geometry(shape(f["geometry"]), WORKING_CRS, WGS84)),
            f["properties"] | {"layer": name},
        )
        for name, features in layers.items()
        for f in features
    ]
    geojson = {"type": "FeatureCollection", "features": geographic}
    atomic_write(directory / "site.geojson", json.dumps(geojson, separators=(",", ":")))
    _csv(
        directory / "spots.csv",
        SPOT_COLUMNS,
        (
            {
                "kind": p["kind"],
                "easting": f["geometry"]["coordinates"][0],
                "northing": f["geometry"]["coordinates"][1],
                "z": p["z"],
                "sigma_v_m": p["sigma_v_m"],
                "status": p["status"],
                "provenance": p["prov"],
                "horizontal_crs": WORKING_CRS,
                "vertical_datum": WORKING_VDATUM,
            }
            for f in spots
            for p in (f["properties"],)
        ),
    )
    _csv(directory / "checks.csv", CHECK_COLUMNS, _checks(pack.checks))

    records = {
        f"{layer}.{cls}": provenance.model_dump(mode="json", exclude_none=True)
        for layer, classes in pack.provenance.items()
        for cls, provenance in classes.items()
    }
    if pack.checks:
        records.update(
            {
                f"checks.{key}": value.model_dump(mode="json", exclude_none=True)
                for key, value in pack.checks.provenance.items()
            }
        )
        records.update(
            {
                f"checks.rules.{key}": value.model_dump(mode="json")
                for key, value in pack.checks.rules.items()
            }
        )
    atomic_write(directory / "provenance.json", json.dumps(records, separators=(",", ":")))
