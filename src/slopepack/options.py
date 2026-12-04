"""options.gpkg: the contractor's terrace options (SPEC section 6), loaded and validated.

Layers: ``terraces`` (Polygon, option A/B/C, level_m = finished grade in CGVD2013, surface),
``walls`` (LineString, option, type; the height is derived, never entered), ``keep``
(Polygon, kind: areas not to touch) and, from design version 2 (ADR 0023), ``objects`` (deck,
pergola, fire pit, planting: Polygon; fence: LineString; option, heading_deg, params and
provenance as JSON text). A file with no ``objects`` layer is a version 1 file and loads with
no objects. A design of only objects has no ``terraces`` layer. The file must be in EPSG:2955
(never reprojected here) and free of Z values. Every problem is collected and reported together
as ``OptionsError``.
From M3-11a a ``stamps`` layer holds the Shape stamps (a terrace is a Polygon; a path, berm,
steps stamp or concept-brush stroke is a LineString; option, kind, params and provenance as JSON
text). A design uses drawn
terraces and walls or Shape stamps in one option, never both: the same soil would count twice.
Layer and column names match case-insensitively (QGIS users type them by hand).
"""

import datetime as dt
import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import shapely
from pydantic import ValidationError
from shapely.errors import GEOSException
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity

from slopepack import gdalcli
from slopepack import stamps as design_stamps
from slopepack.geodesy import WORKING_CRS
from slopepack.objects import (
    FENCE,
    KINDS,
    SOURCES,
    DesignObject,
    ObjectProvenance,
    extent_problems,
    params_problems,
)

OPTIONS = ("A", "B", "C")
SURFACES = ("lawn", "patio", "bed")
WALL_TYPES = ("block", "boulder", "timber")
KEEP_KINDS = ("house", "deck", "tree", "other")
STEPS = "steps"  # a line the grading kernel lays out; not a document stamp kind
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
class StampItem:
    """One Shape stamp (a terrace pad) or concept-brush stroke from the `stamps` layer."""

    id: str  # the studio id when there is one, else A-S1, A-S2, ...
    fid: int
    kind: str
    option: str
    geometry: BaseGeometry
    params: dict[str, Any]  # name -> {value, source}
    provenance: ObjectProvenance
    studio_id: str | None = None


@dataclass(frozen=True)
class Options:
    terraces: list[Terrace]
    walls: list[Wall]
    keep: list[Keep]
    source_sha256: str
    file_date: str  # modification date of the file in Calgary time, YYYY-MM-DD
    warnings: list[str] = field(default_factory=list)
    objects: list[DesignObject] = field(default_factory=list)  # empty for a version 1 file
    stamps: list[StampItem] = field(default_factory=list)  # in document order, brushes last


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


def _json_text(props: dict[str, Any], name: str, where: str, p: list[str]) -> Any:
    """A JSON object stored as text (or already decoded) in column ``name``, or None."""
    exists, raw = _column(props, name)
    if not exists or raw is None:
        p.append(f"{where}: column `{name}` is missing")
        return None
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except json.JSONDecodeError as e:
        p.append(f"{where}: `{name}` is not valid JSON ({e})")
        return None
    if not isinstance(value, dict):
        p.append(f"{where}: `{name}` must be a JSON object")
        return None
    return value


def _design_objects(feats: list[dict[str, Any]], problems: list[str]) -> list[DesignObject]:
    out: list[DesignObject] = []
    count: dict[str, int] = {}
    for f in feats:
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"objects fid {fid}"
        n_before = len(problems)
        kind = _choice(props, "kind", KINDS, where, problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        status = _choice(props, "status", ("designed",), where, problems)
        shapes = ("LineString",) if kind == FENCE else ("Polygon",)
        geom = (
            _geometry("objects", fid, f, shapes, problems) if kind else None
        )  # the geometry type depends on the kind
        heading = finite_level(_column(props, "heading_deg")[1])
        if heading is None or not 0 <= heading < 360:
            problems.append(f"{where}: field `heading_deg` must be a number from 0 up to 360")
        params = _json_text(props, "params", where, problems)
        if params is not None and kind:
            bad = params_problems(kind, params)
            if not bad and geom is not None:
                bad = extent_problems(kind, params, geom)
            problems.extend(f"{where}: {m}" for m in bad)
        raw = _json_text(props, "provenance", where, problems)
        provenance = None
        if raw is not None:
            try:
                provenance = ObjectProvenance.model_validate(raw)
            except ValidationError as e:
                problems.append(f"{where}: provenance is not valid ({e.errors()[0]['msg']})")
        if len(problems) > n_before or not (kind and option and status and geom is not None):
            continue
        count[option] = count.get(option, 0) + 1  # type: ignore[index]
        studio_id = _studio_id(props)
        out.append(
            DesignObject(
                studio_id or f"{option}-O{count[option]}",  # type: ignore[index]
                fid,
                kind,
                option,  # type: ignore[arg-type]
                float(heading),  # type: ignore[arg-type]
                params,  # type: ignore[arg-type]
                geom,
                provenance,  # type: ignore[arg-type]
                studio_id,
            )
        )
    return out


def _steps_problems(params: dict[str, Any], geom: BaseGeometry) -> list[str]:
    """Problems with a steps line stored on the stamps layer. The kernel lays the risers out."""
    allowed = {"max_riser_m", "tread_m", "width_m", "landing_every_n"}
    if not {"max_riser_m", "tread_m"} <= set(params) <= allowed:
        return [
            "A steps line has max_riser_m and tread_m, and may set width_m and landing_every_n."
        ]
    problems: list[str] = []
    for name, entry in params.items():
        if (
            not isinstance(entry, dict)
            or set(entry) != {"value", "source"}
            or entry.get("source") not in SOURCES
        ):
            problems.append(f"`{name}` must be {{value, source}}.")
            continue
        value = entry["value"]
        if name == "landing_every_n":
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                problems.append("`landing_every_n` must be a whole number, 0 or more.")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            problems.append(f"`{name}` must be a number above 0.")
    if geom.geom_type != "LineString" or len(geom.coords) < 2:
        problems.append("Steps are a line with two or more points.")
    return problems


def _design_stamps(feats: list[dict[str, Any]], problems: list[str]) -> list[StampItem]:
    out: list[StampItem] = []
    count: dict[str, int] = {}
    for f in feats:
        fid, props = int(f["id"]), f.get("properties") or {}
        where = f"stamps fid {fid}"
        n_before = len(problems)
        kind = _choice(props, "kind", (*design_stamps.PARAMS, STEPS), where, problems)
        option = _choice(props, "option", OPTIONS, where, problems)
        status = _choice(props, "status", ("designed",), where, problems)
        shape_name = "Polygon" if kind == design_stamps.TERRACE else "LineString"
        geom = _geometry("stamps", fid, f, (shape_name,), problems) if kind else None
        params = _json_text(props, "params", where, problems)
        if params is not None and kind and geom is not None:
            if kind == STEPS:
                bad = _steps_problems(params, geom)
            else:
                bad = design_stamps.params_problems(kind, params, shapely.geometry.mapping(geom))
            problems.extend(f"{where}: {m}" for m in bad)
        raw = _json_text(props, "provenance", where, problems)
        provenance = None
        if raw is not None:
            try:
                provenance = ObjectProvenance.model_validate(raw)
            except ValidationError as e:
                problems.append(f"{where}: provenance is not valid ({e.errors()[0]['msg']})")
        if len(problems) > n_before or not (kind and option and status and geom is not None):
            continue
        count[option] = count.get(option, 0) + 1  # type: ignore[index]
        studio_id = _studio_id(props)
        out.append(
            StampItem(
                studio_id or f"{option}-S{count[option]}",  # type: ignore[index]
                fid,
                kind,
                option,  # type: ignore[arg-type]
                geom,
                params,  # type: ignore[arg-type]
                provenance,  # type: ignore[arg-type]
                studio_id,
            )
        )
    return out


def _mixing_problems(
    stamps: list[StampItem], terraces: list[Terrace], walls: list[Wall]
) -> list[str]:
    """An option with drawn terraces or walls and Shape stamps would count the same soil twice."""
    problems = []
    for opt in OPTIONS:
        drawn = [
            *(t.id for t in terraces if t.option == opt),
            *(w.id for w in walls if w.option == opt),
        ]
        shaped = [s.id for s in stamps if s.option == opt]  # pads and concept brushes
        if drawn and shaped:
            problems.append(
                f"option {opt} mixes drawn terraces or walls ({', '.join(drawn)}) with Shape "
                f"stamps or brushes ({', '.join(shaped)}); remove the drawn ones, or redraw them "
                "as a level terrace stamp"
            )
    return problems


STAMP_SURFACE = "unset"  # a stamp's pad has no surface until the homeowner paints one


def stamp_terraces(stamps: list[StampItem], option: str) -> list[Terrace]:
    """The terrace stamps of one option as level terraces, for the wall, area and scene code."""
    return [
        Terrace(
            s.id, s.fid, option, float(s.params["level_m"]["value"]), STAMP_SURFACE, s.geometry,
            s.studio_id,
        )
        for s in stamps
        if s.option == option and s.kind == design_stamps.TERRACE
    ]  # fmt: skip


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
    if "terraces" not in layers and "objects" not in layers and "stamps" not in layers:
        found = ", ".join(sorted(layers.values())) or "none"
        raise OptionsError(
            [f"no `terraces` layer (found: {found}): draw at least one terrace polygon"]
        )

    feats: dict[str, list[dict[str, Any]]] = {}
    for key in ("terraces", "walls", "keep", "objects", "stamps"):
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
    if not feats.get("terraces") and not feats.get("objects") and not feats.get("stamps"):
        if "terraces" in feats:
            problems.append("`terraces` layer is empty: draw at least one terrace polygon")
        elif "objects" in feats:
            problems.append("`objects` layer is empty: place at least one object or draw a terrace")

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

    design_objects = _design_objects(feats.get("objects", []), problems)
    stamp_items = _design_stamps(feats.get("stamps", []), problems)
    problems.extend(_mixing_problems(stamp_items, terraces, walls))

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
    return Options(
        terraces, walls, keep, digest, local.date().isoformat(), warnings, design_objects,
        stamp_items,
    )  # fmt: skip


__all__ = [
    "Keep",
    "Options",
    "OptionsError",
    "STAMP_SURFACE",
    "StampItem",
    "Terrace",
    "Wall",
    "finite_level",
    "load_options",
    "refuse_unsaved_edits",
    "stamp_terraces",
]
