"""options.gpkg: the contractor's terrace options (SPEC section 6), loaded and validated.

Layers: ``terraces`` (Polygon, option A/B/C, level_m = finished grade in CGVD2013, surface),
``walls`` (LineString, option, type; the height is derived, never entered) and ``keep``
(Polygon, kind: areas not to touch). The file must be in EPSG:2955 (never reprojected here) and
free of Z values. Every problem is collected and reported together as ``OptionsError``.
"""

import datetime as dt
import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import shapely
from shapely.geometry import MultiPolygon, Polygon, shape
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
    option: str
    level_m: float
    surface: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class Wall:
    id: str
    option: str
    type: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class Keep:
    id: str
    kind: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class Options:
    terraces: list[Terrace]
    walls: list[Wall]
    keep: list[Keep]
    source_sha256: str
    file_date: str  # modification date of the file, YYYY-MM-DD
    problems: list[str] = field(default_factory=list)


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
    if geo["type"] not in kinds:
        problems.append(f"{where}: geometry is {geo['type']}, expected {' or '.join(kinds)}")
        return None
    if _has_z(geo["coordinates"]):
        problems.append(f"{where}: has Z values; the level comes from level_m, draw it in 2D")
        return None
    g = shape(geo)
    if g.is_empty:
        problems.append(f"{where}: empty geometry")
        return None
    if not g.is_valid:
        problems.append(f"{where}: invalid geometry ({explain_validity(g)})")
        return None
    return g


def _choice(
    props: dict[str, Any], name: str, allowed: tuple[str, ...], where: str, p: list[str]
) -> str | None:
    v = props.get(name)
    if v is None or str(v) not in allowed:
        p.append(f"{where}: field `{name}` is {v!r}; allowed: {', '.join(allowed)}")
        return None
    return str(v)


def load_options(path: Path) -> Options:
    if not path.is_file():
        raise OptionsError([f"{path} not found"])
    try:
        layers = dict(gdalcli.list_layers(path))
    except gdalcli.GdalError as e:
        raise OptionsError([f"{path.name} is not a readable GeoPackage: {e}"]) from e
    problems: list[str] = []
    if "terraces" not in layers:
        raise OptionsError(["no `terraces` layer: draw at least one terrace polygon"])

    feats: dict[str, list[dict[str, Any]]] = {}
    for name in ("terraces", "walls", "keep"):
        if name not in layers:
            continue
        epsg = gdalcli.layer_srs_epsg(path, name)
        if epsg != 2955:
            problems.append(
                f"layer {name} is EPSG:{epsg}; options must be {WORKING_CRS} "
                "(they are never reprojected)"
            )
            continue
        feats[name] = gdalcli.read_layer(path, name, preserve_fid=True)

    terraces: list[Terrace] = []
    count: dict[str, int] = {}
    for f in feats.get("terraces", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"terraces fid {fid}"
        geom = _geometry("terraces", fid, f, ("Polygon", "MultiPolygon"), problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        surface = _choice(props, "surface", SURFACES, where, problems)
        level = props.get("level_m")
        if (
            not isinstance(level, (int, float))
            or isinstance(level, bool)
            or not math.isfinite(level)
        ):
            problems.append(
                f"{where}: field `level_m` is {level!r}; it must be a finite number (CGVD2013 m)"
            )
            level = None
        if geom is not None and option and surface and level is not None:
            count[option] = count.get(option, 0) + 1
            terraces.append(
                Terrace(f"{option}-T{count[option]}", option, float(level), surface, geom)
            )

    walls: list[Wall] = []
    wcount: dict[str, int] = {}
    for f in feats.get("walls", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"walls fid {fid}"
        geom = _geometry("walls", fid, f, ("LineString",), problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        wtype = _choice(props, "type", WALL_TYPES, where, problems)
        if geom is not None and option and wtype:
            wcount[option] = wcount.get(option, 0) + 1
            walls.append(Wall(f"{option}-{wcount[option]}", option, wtype, geom))

    keep: list[Keep] = []
    for f in feats.get("keep", []):
        fid, props = int(f["id"]), f.get("properties") or {}
        geom = _geometry("keep", fid, f, ("Polygon", "MultiPolygon"), problems)
        kind = _choice(props, "kind", KEEP_KINDS, f"keep fid {fid}", problems)
        if geom is not None and kind:
            keep.append(Keep(f"K{len(keep) + 1}", kind, geom))

    for i, a in enumerate(terraces):
        for b in terraces[i + 1 :]:
            if a.option == b.option:
                area = a.geometry.intersection(b.geometry).area
                if area > OVERLAP_TOL_M2:
                    problems.append(f"terraces {a.id} and {b.id} overlap by {area:.2f} m2")

    for w in walls:
        mine = [t for t in terraces if t.option == w.option]
        if w.geometry.length < MIN_WALL_M:
            problems.append(
                f"wall {w.id} is {w.geometry.length:.2f} m long, shorter than {MIN_WALL_M} m"
            )
        if not mine:
            problems.append(f"wall {w.id}: option {w.option} has no terraces")
            continue
        edge = shapely.unary_union([t.geometry.boundary for t in mine])
        steps = max(2, math.ceil(w.geometry.length / MIN_WALL_M) + 1)
        pts = [w.geometry.interpolate(k / (steps - 1), normalized=True) for k in range(steps)]
        if max(p.distance(edge) for p in pts) > WALL_ON_BOUNDARY_M:
            problems.append(
                f"wall {w.id} is not within {WALL_ON_BOUNDARY_M} m of a terrace boundary "
                f"of option {w.option}"
            )

    if problems:
        raise OptionsError(problems)
    with path.open("rb") as fh:
        digest = hashlib.file_digest(fh, "sha256").hexdigest()
    day = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).date().isoformat()
    return Options(terraces, walls, keep, digest, day)


__all__ = [
    "Keep",
    "Options",
    "OptionsError",
    "Polygon",
    "MultiPolygon",
    "Terrace",
    "Wall",
    "load_options",
]
