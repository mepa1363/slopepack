"""options.gpkg: the contractor's terrace options (SPEC section 6), loaded and validated.

Layers: ``terraces`` (Polygon, option A/B/C, level_m = finished grade in CGVD2013, surface),
``walls`` (LineString, option, type; the height is derived, never entered) and ``keep``
(Polygon, kind: areas not to touch). The file must be in EPSG:2955 (never reprojected here) and
free of Z values. Every problem is collected and reported together as ``OptionsError``.
Layer and column names match case-insensitively (QGIS users type them by hand).
"""

import datetime as dt
import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import shapely
from shapely.errors import GEOSException
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from slopepack import gdalcli
from slopepack.geodesy import WORKING_CRS

OPTIONS = ("A", "B", "C")
SURFACES = ("lawn", "patio", "bed")
WALL_TYPES = ("block", "boulder", "timber")
KEEP_KINDS = ("house", "deck", "tree", "other")
MIN_WALL_M = 0.25
WALL_ON_BOUNDARY_M = 0.25
OVERLAP_TOL_M2 = 0.01


class OptionsError(ValueError):
    """The options file is unusable. ``problems`` lists every issue, one per line."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("options file problems:\n  " + "\n  ".join(problems))


@dataclass(frozen=True)
class Terrace:
    id: str
    fid: int
    option: str
    level_m: float
    surface: str
    geometry: BaseGeometry
    studio_id: str | None = None


@dataclass(frozen=True)
class Wall:
    id: str
    fid: int
    option: str
    type: str
    geometry: BaseGeometry
    studio_id: str | None = None


@dataclass(frozen=True)
class Keep:
    id: str
    fid: int
    kind: str
    geometry: BaseGeometry
    studio_id: str | None = None


@dataclass(frozen=True)
class Options:
    terraces: list[Terrace]
    walls: list[Wall]
    keep: list[Keep]
    source_sha256: str
    file_date: str  # modification date of the file in Calgary time, YYYY-MM-DD
    warnings: list[str] = field(default_factory=list)


def finite_level(value: Any) -> float | None:
    """``value`` as a finite float, or None. Strings and booleans are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _has_z(coords: Any) -> bool:
    if not coords:
        return False
    if isinstance(coords[0], (int, float)):
        return len(coords) > 2
    return any(_has_z(c) for c in coords)


def _geometry(
    layer: str, fid: int, feat: dict[str, Any], kinds: tuple[str, ...], problems: list[str]
) -> BaseGeometry | None:
    geo = feat.get("geometry")
    where = f"{layer} fid {fid}"
    if not geo:
        problems.append(f"{where}: no geometry")
        return None
    if geo["type"] == "MultiLineString" and len(geo["coordinates"]) == 1 and "LineString" in kinds:
        geo = {"type": "LineString", "coordinates": geo["coordinates"][0]}  # single-part Multi
    if geo["type"] not in kinds:
        problems.append(f"{where}: geometry is {geo['type']}, expected {' or '.join(kinds)}")
        return None
    if _has_z(geo["coordinates"]):
        problems.append(f"{where}: has Z values; the level comes from level_m, draw it in 2D")
        return None
    try:
        g = shape(geo)
    except (ValueError, GEOSException) as e:
        problems.append(f"{where}: unusable geometry ({e})")
        return None
    if g.is_empty:
        problems.append(f"{where}: empty geometry")
        return None
    if not g.is_valid:
        problems.append(f"{where}: invalid geometry ({explain_validity(g)})")
        return None
    return g


def _column(props: dict[str, Any], name: str) -> tuple[bool, Any]:
    """(column exists, value) with a case-insensitive column name."""
    for k, v in props.items():
        if k.lower() == name:
            return True, v
    return False, None


def _studio_id(props: dict[str, Any]) -> str | None:
    _, value = _column(props, "studio_id")
    return value if isinstance(value, str) else None


def _choice(
    props: dict[str, Any], name: str, allowed: tuple[str, ...], where: str, p: list[str]
) -> str | None:
    exists, v = _column(props, name)
    if not exists:
        p.append(
            f"{where}: column `{name}` is missing (found: {', '.join(sorted(props)) or 'none'})"
        )
        return None
    if v is None or str(v) not in allowed:
        p.append(f"{where}: field `{name}` is {v!r}; allowed: {', '.join(allowed)}")
        return None
    return str(v)


def _digest(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def refuse_unsaved_edits(path: Path) -> None:
    """QGIS keeps saved edits in the -wal file until a checkpoint; the main file (and its hash)
    does not change, so a step could report stale results as up to date. Refuse instead."""
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size > 0:
        raise OptionsError(
            [f"{wal.name} holds unsaved changes (the file is open in QGIS?): close the project "
             "so the edits are written into options.gpkg, then rerun"]
        )  # fmt: skip


def load_options(path: Path) -> Options:
    if not path.is_file():
        raise OptionsError([f"{path} not found"])
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size > 0:
        raise OptionsError(
            [f"{wal.name} holds unsaved changes (the file is open in QGIS?): close the project "
             "so the edits are written into options.gpkg, then rerun"]
        )  # fmt: skip
    digest = _digest(path)
    try:
        layers = {name.lower(): name for name, _ in gdalcli.list_layers(path)}
    except gdalcli.GdalError as e:
        raise OptionsError([f"{path.name} is not a readable GeoPackage: {e}"]) from e
    problems: list[str] = []
    if "terraces" not in layers:
        found = ", ".join(sorted(layers.values())) or "none"
        raise OptionsError(
            [f"no `terraces` layer (found: {found}): draw at least one terrace polygon"]
        )

    feats: dict[str, list[dict[str, Any]]] = {}
    for key in ("terraces", "walls", "keep"):
        if key not in layers:
            continue
        actual = layers[key]
        epsg = gdalcli.layer_srs_epsg(path, actual)
        if epsg != 2955:
            have = f"EPSG:{epsg}" if epsg else "no CRS"
            problems.append(
                f"layer {key} has {have}; options must be {WORKING_CRS} "
                "(they are never reprojected)"
            )
            continue
        feats[key] = sorted(
            gdalcli.read_layer(path, actual, preserve_fid=True), key=lambda f: int(f["id"])
        )
    if "terraces" in feats and not feats["terraces"]:
        problems.append("`terraces` layer is empty: draw at least one terrace polygon")

    terraces: list[Terrace] = []
    bad_options: set[str] = set()  # options with a rejected terrace: skip their wall checks
    count: dict[str, int] = {}
    for f in feats.get("terraces", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"terraces fid {fid}"
        n_before = len(problems)
        geom = _geometry("terraces", fid, f, ("Polygon", "MultiPolygon"), problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        surface = _choice(props, "surface", SURFACES, where, problems)
        exists, raw = _column(props, "level_m")
        level = finite_level(raw)
        if level is None:
            note = "column is missing" if not exists else f"is {raw!r}"
            problems.append(
                f"{where}: field `level_m` {note}; it must be a finite number (CGVD2013 m)"
            )
        if geom is not None and option and surface and level is not None:
            count[option] = count.get(option, 0) + 1
            terraces.append(
                Terrace(
                    f"{option}-T{count[option]}",
                    fid,
                    option,
                    level,
                    surface,
                    geom,
                    _studio_id(props),
                )
            )
        elif option:
            bad_options.add(option)
        elif len(problems) > n_before:
            bad_options.update(OPTIONS)  # option unknown: any option might be the broken one

    walls: list[Wall] = []
    warnings: list[str] = []
    wcount: dict[str, int] = {}
    for f in feats.get("walls", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"walls fid {fid}"
        geom = _geometry("walls", fid, f, ("LineString",), problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        wtype = _choice(props, "type", WALL_TYPES, where, problems)
        if _column(props, "height_m")[1] is not None or _column(props, "height")[1] is not None:
            warnings.append(f"{where}: a height was entered but is ignored; wall height is derived")
        if geom is not None and option and wtype:
            wcount[option] = wcount.get(option, 0) + 1
            walls.append(
                Wall(f"{option}-{wcount[option]}", fid, option, wtype, geom, _studio_id(props))
            )

    keep: list[Keep] = []
    for f in feats.get("keep", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        geom = _geometry("keep", fid, f, ("Polygon", "MultiPolygon"), problems)
        kind = _choice(props, "kind", KEEP_KINDS, f"keep fid {fid}", problems)
        if geom is not None and kind:
            keep.append(Keep(f"K{len(keep) + 1}", fid, kind, geom, _studio_id(props)))

    def label(t: Terrace) -> str:
        return f"{t.id} (fid {t.fid})"

    for i, a in enumerate(terraces):
        for b in terraces[i + 1 :]:
            if a.option != b.option:
                continue
            try:
                area = a.geometry.intersection(b.geometry).area
            except GEOSException as e:
                problems.append(f"terraces {label(a)} and {label(b)} cannot be compared ({e})")
                continue
            if area > OVERLAP_TOL_M2:
                problems.append(f"terraces {label(a)} and {label(b)} overlap by {area:.2f} m2")

    for w in walls:
        name = f"wall {w.id} (fid {w.fid})"
        if w.geometry.length < MIN_WALL_M:
            problems.append(
                f"{name} is {w.geometry.length:.2f} m long, shorter than {MIN_WALL_M} m"
            )
        mine = [t for t in terraces if t.option == w.option]
        if not mine:
            if w.option not in bad_options:
                problems.append(f"{name}: option {w.option} has no terraces")
            continue
        try:
            edge = shapely.unary_union([t.geometry.boundary for t in mine])
            along = edge.buffer(WALL_ON_BOUNDARY_M).covers(w.geometry)
        except GEOSException as e:
            problems.append(f"{name} cannot be checked against the terraces ({e})")
            continue
        if not along:
            problems.append(
                f"{name} is not within {WALL_ON_BOUNDARY_M} m of a terrace boundary "
                f"of option {w.option}"
            )

    if problems:
        raise OptionsError(problems)
    if _digest(path) != digest or (wal.exists() and wal.stat().st_size > 0):
        raise OptionsError([f"{path.name} changed while it was being read; rerun"])
    local = dt.datetime.fromtimestamp(path.stat().st_mtime, ZoneInfo("America/Edmonton"))
    return Options(terraces, walls, keep, digest, local.date().isoformat(), warnings)


__all__ = [
    "Keep",
    "Options",
    "OptionsError",
    "Terrace",
    "Wall",
    "finite_level",
    "load_options",
    "refuse_unsaved_edits",
]
