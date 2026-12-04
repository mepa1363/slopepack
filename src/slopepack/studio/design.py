"""Studio draft persistence and validated transfer to engine options."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, StrictInt, model_validator
from shapely.geometry import mapping, shape

from slopepack import design_ops, gdalcli
from slopepack import objects as design_objects
from slopepack import paint as _paint
from slopepack import stamps as design_stamps
from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM
from slopepack.options import Options, OptionsError, load_options, refuse_unsaved_edits
from slopepack.project import LotPaths, ProjectConfig, fingerprint, hash_files
from slopepack.rules_model import resolve_rules_path
from slopepack.spatial_integrity import grading_issues
from slopepack.steps.check import STEP_VERSION as CHECK_VERSION
from slopepack.steps.check import _surface, check
from slopepack.steps.fuse import surface_inputs
from slopepack.studio import oplog
from slopepack.studio.core import (
    Identifier,
    Job,
    Label,
    Projects,
    Request,
    StudioError,
    Transaction,
    migrate_draft_dict,
    preview_path,
)
from slopepack.studio.engine import (
    engine_errors,
    preview_pack,
    require_revision,
    require_spatial_surface,
    save_preview,
    save_state,
    state,
)

Slot = Literal["A", "B", "C"]
Point = tuple[float, float]
Line = list[Point]
MAX_HISTORY = 30


class Polygon(Request):
    type: Literal["Polygon"]
    coordinates: Annotated[list[Line], Field(min_length=1, max_length=50)]


class MultiPolygon(Request):
    type: Literal["MultiPolygon"]
    coordinates: Annotated[list[list[Line]], Field(min_length=1, max_length=50)]


class PointGeometry(Request):
    type: Literal["Point"]
    coordinates: Point


class LineString(Request):
    type: Literal["LineString"]
    coordinates: Line


def _coordinates_are_projected(rings: list[Line]) -> None:
    for ring in rings:
        for east, north in ring:
            if not (100_000 <= east <= 1_000_000 and 0 <= north <= 10_000_000):
                raise ValueError("Use projected EPSG:2955 metre coordinates.")


class Feature(Request):
    id: Identifier
    kind: Literal["terrace", "wall", "keep"]
    option: Slot | None = None
    material: Literal[
        "lawn", "patio", "bed", "block", "boulder", "timber", "house", "deck", "tree", "other"
    ]
    level_m: float | None = None
    geometry_projected: Annotated[Polygon | MultiPolygon | LineString, Field(discriminator="type")]

    @model_validator(mode="after")
    def validate_role(self) -> "Feature":
        geom = self.geometry_projected
        if self.kind == "wall":
            valid = (
                isinstance(geom, LineString)
                and self.option
                and self.level_m is None
                and self.material in ("block", "boulder", "timber")
            )
            rings = [geom.coordinates] if isinstance(geom, LineString) else []
        else:
            valid = not isinstance(geom, LineString) and (
                self.option
                and self.level_m is not None
                and self.material in ("lawn", "patio", "bed")
                if self.kind == "terrace"
                else self.option is None
                and self.level_m is None
                and self.material in ("house", "deck", "tree", "other")
            )
            rings = (
                geom.coordinates
                if isinstance(geom, Polygon)
                else (
                    [ring for polygon in geom.coordinates for ring in polygon]
                    if isinstance(geom, MultiPolygon)
                    else []
                )
            )
        if not valid:
            raise ValueError(
                "Feature geometry, level, alternative or material do not match its tool."
            )
        _coordinates_are_projected(rings)
        return self


class DraftObject(Request):
    """A deck, pergola, fire pit, planting or fence placed on the terrain (ADR 0023)."""

    id: Identifier
    kind: design_objects.Kind
    option: Slot
    geometry_projected: Annotated[Polygon | LineString, Field(discriminator="type")]
    heading_deg: Annotated[float, Field(ge=0, lt=360)]
    params: dict[str, dict]
    status: Literal["designed"] = "designed"
    provenance: design_objects.ObjectProvenance

    @model_validator(mode="after")
    def validate_object(self) -> "DraftObject":
        geom = self.geometry_projected
        if (self.kind == design_objects.FENCE) != isinstance(geom, LineString):
            raise ValueError(
                f"A {self.kind} needs a "
                f"{'line' if self.kind == design_objects.FENCE else 'polygon'} footprint."
            )
        problems = design_objects.params_problems(self.kind, self.params)
        if problems:
            raise ValueError("; ".join(problems))
        problems = design_objects.extent_problems(
            self.kind, self.params, shape(geom.model_dump(mode="json"))
        )
        if problems:
            raise ValueError("; ".join(problems))
        _coordinates_are_projected(
            [geom.coordinates] if isinstance(geom, LineString) else geom.coordinates
        )
        return self


class _DraftBody(Request):
    units: Literal["m"] = "m"
    crs: Literal["EPSG:2955"] = WORKING_CRS
    vertical_datum: Literal["CGVD2013"] = WORKING_VDATUM.value
    options: dict[Slot, Label] = Field(default_factory=dict)
    features: list[Feature] = Field(default_factory=list, max_length=300)


class DraftV1(_DraftBody):
    """The version 1 draft, kept so version 1 files can be migrated and so a version 2 file is
    refused loudly by code that only knows version 1 (it has `version` 2 and `objects`)."""

    version: Literal[1] = 1


class _DraftV2Body(_DraftBody):
    objects: list[DraftObject] = Field(default_factory=list, max_length=100)

    def _id_problems(self) -> list[str]:
        ids = [*(f.id for f in self.features), *(o.id for o in self.objects)]
        problems = []
        if len(set(ids)) != len(ids):
            problems.append("Each feature and object needs a unique ID.")
        if any(f.option is not None and f.option not in self.options for f in self.features):
            problems.append("Each design feature must belong to an alternative in this draft.")
        if any(o.option not in self.options for o in self.objects):
            problems.append("Each object must belong to an alternative in this draft.")
        return problems


class DraftV2(_DraftV2Body):
    """The version 2 draft (ADR 0023). Kept so version 2 files migrate and so version 3 files are
    refused loudly by code that only knows version 2."""

    version: Literal[2] = 2

    @model_validator(mode="after")
    def unique_ids(self) -> "DraftV2":
        if problems := self._id_problems():
            raise ValueError(problems[0])
        return self


class Stamp(Request):
    """A grading primitive (spec 5.1). A terrace is a polygon. A path, berm or steps stamp is a
    line. Each param is stored `{value, source}`."""

    id: Identifier
    kind: Literal["terrace", "path", "berm", "steps"]
    option: Slot
    geometry_projected: Annotated[Polygon | LineString, Field(discriminator="type")]
    params: dict[str, dict]
    status: Literal["designed"] = "designed"
    provenance: design_objects.ObjectProvenance

    @model_validator(mode="after")
    def validate_stamp(self) -> "Stamp":
        geometry = self.geometry_projected.model_dump(mode="json")
        if problems := design_stamps.params_problems(self.kind, self.params, geometry):
            raise ValueError("; ".join(problems))
        rings = (
            [self.geometry_projected.coordinates]
            if isinstance(self.geometry_projected, LineString)
            else self.geometry_projected.coordinates
        )
        _coordinates_are_projected(rings)
        return self


class Brush(Request):
    """One concept-brush stroke (spec 5.1): a line with `mode` raise or lower, `radius_m` and
    `strength_m`. It reshapes the picture only; no check reads it."""

    id: Identifier
    kind: Literal["concept_brush"] = "concept_brush"
    option: Slot
    geometry_projected: LineString
    params: dict[str, dict]
    status: Literal["designed"] = "designed"
    provenance: design_objects.ObjectProvenance

    @model_validator(mode="after")
    def validate_brush(self) -> "Brush":
        geometry = self.geometry_projected.model_dump(mode="json")
        if problems := design_stamps.params_problems(self.kind, self.params, geometry):
            raise ValueError("; ".join(problems))
        _coordinates_are_projected([self.geometry_projected.coordinates])
        return self


class Plant(Request):
    """One plant: a species at a point, optionally in a planting bed (ADR 0029 D2)."""

    id: Identifier
    option: Slot
    species: Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]  # a catalogue id, like an op `kind`
    geometry_projected: PointGeometry
    bed_id: Identifier | None = None
    params: dict[str, dict] = Field(default_factory=dict, max_length=0)  # none defined yet
    status: Literal["designed"] = "designed"
    provenance: design_objects.ObjectProvenance

    @model_validator(mode="after")
    def validate_plant(self) -> "Plant":
        _coordinates_are_projected([[self.geometry_projected.coordinates]])
        return self


PaintClass = Literal["lawn", "mulch", "gravel", "pavers", "flagstone", "soil"]


class Paint(Request):
    """The paint raster: sorted runs `[j, i0, n, class_index]` of 0.10 m cells on the global
    EPSG:2955 lattice (`slopepack.paint`), the hash of their canonical JSON and the classes in use.
    """

    raster_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    classes: Annotated[list[PaintClass], Field(min_length=1, max_length=6)]
    cell_m: Literal[0.1] = 0.1
    runs: Annotated[list[list[StrictInt]], Field(min_length=1, max_length=_paint.MAX_RUNS)]

    @model_validator(mode="after")
    def consistent(self) -> "Paint":
        if len(set(self.classes)) != len(self.classes):
            raise ValueError("Each paint class is listed once.")
        bound = 100_000_000  # 0.1 m cells across 1e7 m
        used: set[int] = set()
        previous: list[int] | None = None
        for run in self.runs:
            if len(run) != 4:
                raise ValueError("A paint run is [row, first column, length, class index].")
            j, i0, n, c = run
            if not (
                abs(j) < bound
                and abs(i0) < bound
                and 1 <= n < bound
                and 0 <= c < len(_paint.CLASSES)
            ):
                raise ValueError("A paint run is outside the lattice or has a bad class index.")
            if previous is not None:
                pj, pi, pn, pc = previous
                if (j, i0) <= (pj, pi) or (
                    j == pj and (i0 < pi + pn or (i0 == pi + pn and c == pc))
                ):
                    raise ValueError("Paint runs must be sorted, merged and not overlapping.")
            used.add(c)
            previous = run
        if self.classes != [name for k, name in enumerate(_paint.CLASSES) if k in used]:
            raise ValueError(
                "`classes` must list the classes that have cells, in the standard order."
            )
        if self.raster_sha256 != _paint.raster_sha256(self.runs):
            raise ValueError("`raster_sha256` does not match the paint runs.")
        return self


class Draft(_DraftV2Body):
    version: Literal[3] = 3
    stamps: list[Stamp] = Field(default_factory=list, max_length=100)
    brushes: list[Brush] = Field(default_factory=list, max_length=design_stamps.MAX_BRUSHES)
    plants: list[Plant] = Field(default_factory=list, max_length=2000)
    paint: Paint | None = None
    tombstones: list[Identifier] = Field(default_factory=list, max_length=5000)

    @model_validator(mode="after")
    def unique_ids(self) -> "Draft":
        problems = self._id_problems()
        live = [
            *(f.id for f in self.features),
            *(o.id for o in self.objects),
            *(s.id for s in self.stamps),
            *(b.id for b in self.brushes),
            *(p.id for p in self.plants),
        ]
        if len(set(live)) != len(live):
            problems = problems or [
                "Each feature, object, stamp, brush stroke and plant needs a unique ID."
            ]
        if any(s.option not in self.options for s in self.stamps):
            problems.append("Each stamp must belong to an alternative in this draft.")
        if any(b.option not in self.options for b in self.brushes):
            problems.append("Each brush stroke must belong to an alternative in this draft.")
        if sum(len(b.geometry_projected.coordinates) for b in self.brushes) > (
            design_stamps.MAX_BRUSH_POINTS_TOTAL
        ):
            problems.append(
                f"Brush strokes have at most {design_stamps.MAX_BRUSH_POINTS_TOTAL} points in all."
            )
        if any(p.option not in self.options for p in self.plants):
            problems.append("Each plant must belong to an alternative in this draft.")
        beds = {(o.id, o.option) for o in self.objects if o.kind == "planting"}
        if any(p.bed_id is not None and (p.bed_id, p.option) not in beds for p in self.plants):
            problems.append("A plant's bed must be a planting bed in the same alternative.")
        if len(set(self.tombstones)) != len(self.tombstones) or set(self.tombstones) & set(live):
            problems.append("A removed ID stays removed: it is listed once and never in use.")
        if problems:
            raise ValueError(problems[0])
        return self


def read_draft(raw: dict) -> Draft:
    """A stored or received draft as version 3. Versions 1 and 2 are migrated; others refused."""
    version = raw.get("version")
    if version == 1:
        DraftV1.model_validate(raw)
    elif version == 2:
        DraftV2.model_validate(raw)
    elif version != 3:
        raise StudioError(
            "draft_version", f"This draft is version {version}; Studio reads 1, 2 and 3."
        )
    return Draft.model_validate(migrate_draft_dict(raw))


def options_signature(lot: LotPaths) -> str | None:
    path = lot.root / "options.gpkg"
    refuse_unsaved_edits(path)
    return hash_files([path], lot.root) if path.is_file() else None


def imported_options(lot: LotPaths) -> tuple[Draft, dict[str, str]]:
    path = lot.root / "options.gpkg"
    if not path.is_file():
        return Draft(), {}
    loaded = load_options(path)
    project_id = Projects(lot.root.parent).record(lot).id
    ids = {}
    features = []
    for kind, parts in (
        ("terrace", loaded.terraces),
        ("wall", loaded.walls),
        ("keep", loaded.keep),
    ):
        for part in parts:
            ident = (
                part.studio_id
                or uuid5(NAMESPACE_URL, f"slopepack:{project_id}:{kind}:{part.fid}").hex
            )
            ids[part.id] = ident
            features.append(
                {
                    "id": ident,
                    "kind": kind,
                    "geometry_projected": mapping(part.geometry),
                    "option": getattr(part, "option", None),
                    "level_m": getattr(part, "level_m", None),
                    "material": getattr(
                        part, "surface", getattr(part, "type", getattr(part, "kind", None))
                    ),
                }
            )
    placed = [
        {
            "id": part.studio_id
            or uuid5(NAMESPACE_URL, f"slopepack:{project_id}:object:{part.fid}").hex,
            "kind": part.kind,
            "option": part.option,
            "geometry_projected": mapping(part.geometry),
            "heading_deg": part.heading_deg,
            "params": part.params,
            "status": "designed",
            "provenance": part.provenance.model_dump(mode="json"),
        }
        for part in loaded.objects
    ]
    stamps, brushes = [], []
    for part in loaded.stamps:
        ident = (
            part.studio_id or uuid5(NAMESPACE_URL, f"slopepack:{project_id}:stamp:{part.fid}").hex
        )
        ids[part.id] = ident
        (brushes if part.kind == design_stamps.BRUSH else stamps).append(
            {
                "id": ident,
                "kind": part.kind,
                "option": part.option,
                "geometry_projected": mapping(part.geometry),
                "params": part.params,
                "status": "designed",
                "provenance": part.provenance.model_dump(mode="json"),
            }
        )
    options = {
        part.option: f"Option {part.option}"
        for part in [*loaded.terraces, *loaded.objects, *loaded.stamps]
    }
    return Draft.model_validate(
        {
            "features": features,
            "objects": placed,
            "stamps": stamps,
            "brushes": brushes,
            "options": options,
        }
    ), ids


def assert_options_source(lot: LotPaths, current: dict) -> None:
    if "source_options_sha" in current and current["source_options_sha"] != options_signature(lot):
        raise StudioError(
            "external_options",
            "Options changed outside Studio. Import those edits before replacing them.",
            status=409,
        )


def draft_state(lot: LotPaths) -> dict:
    current = state(lot)
    imported, feature_map = (Draft(), {}) if "draft" in current else imported_options(lot)
    return {
        "revision": current.get("revision", 0),
        "draft": current.get("draft", imported.model_dump(mode="json")),
        "source_options_sha": options_signature(lot),
        "can_undo": bool(current.get("undo")),
        "can_redo": bool(current.get("redo")),
        "feature_map": current.get("feature_map", feature_map),
    }


def protected_keeps(draft: dict) -> dict[str, dict]:
    return {obj["id"]: obj for obj in draft["features"] if obj["kind"] == "keep"}


def accepted_keeps(lot: LotPaths, current: dict) -> dict[str, dict]:
    if "protected_keeps" in current:
        return current["protected_keeps"]
    imported, _ = imported_options(lot)
    return protected_keeps(imported.model_dump(mode="json"))


def preserve_keeps(accepted: dict[str, dict], draft: dict) -> None:
    incoming = protected_keeps(draft)
    for identifier, original in accepted.items():
        revised = incoming.get(identifier)
        if (
            revised is None
            or revised["material"] != original["material"]
            or not shape(revised["geometry_projected"]).equals(
                shape(original["geometry_projected"])
            )
        ):
            raise StudioError(
                "protected_keep",
                "Keep accepted protected areas in the design. A change requires a separate review.",
                issues=[{"feature_id": identifier, "message": "Accepted protected area changed."}],
            )


def save_draft(
    lot: LotPaths,
    expected: int,
    draft: Draft | None,
    action: str,
    observed_source: str | None,
) -> dict:
    current = require_revision(lot, expected)
    actual_source = options_signature(lot)
    if action != "import" and observed_source != actual_source:
        raise StudioError(
            "external_options",
            "Options changed outside Studio. Refresh before editing.",
            status=409,
        )
    if action != "import":
        assert_options_source(lot, current)
    original = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    accepted = accepted_keeps(lot, current)
    undo = current.get("undo", [])
    redo = current.get("redo", [])
    if action == "undo" and undo:
        updated, undo, redo = undo[-1], undo[:-1], [*redo, original]
    elif action == "redo" and redo:
        updated, undo, redo = redo[-1], [*undo, original], redo[:-1]
    elif action == "import":
        imported, _features = imported_options(lot)
        updated = {
            **imported.model_dump(mode="json"),
            "tombstones": original.get("tombstones", []),  # a removed id stays removed (D15)
        }
        undo, redo = [*undo, original], []
    elif action == "edit" and draft is not None:
        updated = draft.model_dump(mode="json")
        if updated == original:
            return draft_state(lot)
        undo, redo = [*undo, original], []
    else:
        raise StudioError("history", "There is no matching draft change.")
    preserve_keeps(accepted, updated)
    if action == "import":
        accepted = protected_keeps(updated)
    save_state(
        lot,
        {
            **current,
            "revision": expected + 1,
            "draft": updated,
            "protected_keeps": accepted,
            "source_options_sha": actual_source,
            "undo": undo[-MAX_HISTORY:],
            "redo": redo[-MAX_HISTORY:],
        },
    )
    return draft_state(lot)


def write_options(path: Path, draft: Draft) -> tuple[Options, dict[str, str]]:
    if getattr(draft, "plants", None) or getattr(draft, "paint", None):
        # Plants and paint reach the engine in M4 and M5. Until then a check that ignored them
        # would look complete when it is not.
        raise StudioError(
            "not_supported",
            "Plants and paint are not part of the feasibility checks yet.",
        )
    layers: dict[str, list[dict]] = {
        "terraces": [], "walls": [], "keep": [], "objects": [], "stamps": []
    }  # fmt: skip
    mapping: dict[str, dict[int, str]] = {layer: {} for layer in layers}
    for feature in draft.features:
        geometry = feature.geometry_projected.model_dump(mode="json")
        if isinstance(feature.geometry_projected, (Polygon, MultiPolygon)):
            polygons = geometry["coordinates"]
            if geometry["type"] == "Polygon":
                polygons = [polygons]
            if any(not ring or ring[0] != ring[-1] for polygon in polygons for ring in polygon):
                raise StudioError(
                    "geometry",
                    "Close each polygon ring before validation.",
                    issues=[{"feature_id": feature.id, "message": "Polygon ring is unclosed."}],
                )
        if feature.kind == "terrace":
            layer, props = (
                "terraces",
                {"option": feature.option, "surface": feature.material, "level_m": feature.level_m},
            )
        elif feature.kind == "wall":
            layer, props = "walls", {"option": feature.option, "type": feature.material}
        else:
            layer, props = "keep", {"kind": feature.material}
        fid = len(layers[layer]) + 1
        mapping[layer][fid] = feature.id
        layers[layer].append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": {**props, "studio_id": feature.id},
            }
        )
    for placed in draft.objects:
        fid = len(layers["objects"]) + 1
        mapping["objects"][fid] = placed.id
        layers["objects"].append(
            {
                "type": "Feature",
                "geometry": placed.geometry_projected.model_dump(mode="json"),
                "properties": {
                    "kind": placed.kind,
                    "option": placed.option,
                    "heading_deg": placed.heading_deg,
                    "params": json.dumps(placed.params),
                    "status": placed.status,
                    "provenance": json.dumps(placed.provenance.model_dump(mode="json")),
                    "studio_id": placed.id,
                },
            }
        )
    for placed_stamp in [
        *getattr(draft, "stamps", []),
        *getattr(draft, "brushes", []),
    ]:  # document order, brushes last
        fid = len(layers["stamps"]) + 1
        mapping["stamps"][fid] = placed_stamp.id
        layers["stamps"].append(
            {
                "type": "Feature",
                "geometry": placed_stamp.geometry_projected.model_dump(mode="json"),
                "properties": {
                    "kind": placed_stamp.kind,
                    "option": placed_stamp.option,
                    "params": json.dumps(placed_stamp.params),
                    "status": placed_stamp.status,
                    "provenance": json.dumps(placed_stamp.provenance.model_dump(mode="json")),
                    "studio_id": placed_stamp.id,
                },
            }
        )
    if not layers["terraces"] and not layers["objects"] and not layers["stamps"]:
        raise StudioError(
            "empty_design",
            "Draw at least one terrace, an object or a grading stamp before recalculating.",
        )
    refuse_unsaved_edits(path)
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        try:
            gdalcli.write_layers(temporary, {key: value for key, value in layers.items() if value})
            loaded = load_options(temporary)
            refuse_unsaved_edits(path)
        except OptionsError as err:
            issues = []
            for message in err.problems:
                if message.startswith(("wall ", "walls ")):
                    layer = "walls"
                elif message.startswith("objects "):
                    layer = "objects"
                elif message.startswith("stamps "):
                    layer = "stamps"
                elif message.startswith("keep "):
                    layer = "keep"
                else:
                    layer = "terraces"
                for identifier in re.findall(r"\bfid (\d+)", message):
                    feature_id = mapping[layer].get(int(identifier))
                    if feature_id:
                        issues.append({"feature_id": feature_id, "message": message})
            raise StudioError("geometry", str(err), issues=issues) from err
        temporary.replace(path)
    feature_map = {
        part.id: mapping[layer][part.fid]
        for layer, parts in (
            ("terraces", loaded.terraces),
            ("walls", loaded.walls),
            ("keep", loaded.keep),
        )
        for part in parts
    }
    for stamp in loaded.stamps:  # a stamp keeps its studio id; its derived wall edges map to it
        feature_map[stamp.id] = stamp.id
        edges = stamp.params.get("edges", {}).get("value", "")
        feature_map.update({f"{stamp.id}:e{i}": stamp.id for i, c in enumerate(edges) if c == "w"})
    return loaded, feature_map


def rules_file(lot: LotPaths) -> Path:
    rules = ProjectConfig.load(lot.project_yaml).rules
    if rules != "rules/calgary.yaml" and not (lot.root / rules).resolve().is_relative_to(lot.root):
        raise StudioError(
            "rules_path", "Move the rules file into the project folder and update project.yaml."
        )
    return resolve_rules_path(rules, lot.root)


def check_signature(lot: LotPaths, current: dict) -> str:
    options = lot.root / "options.gpkg"
    refuse_unsaved_edits(options)
    surface = surface_inputs(lot, current.get("surface") == "fused")
    return fingerprint(
        [
            *surface,
            options,
            rules_file(lot),
            lot.work / "site.json",
            lot.work / "checks.json",
            lot.work / "options.json",
        ],
        {
            "draft": current.get("draft"),
            "config": hash_files([lot.project_yaml], lot.root),
            "algorithm": CHECK_VERSION,
        },
        lot.root,
    )


def checks(lot: LotPaths) -> dict:
    current = state(lot)
    recorded = current.get("check_fingerprint")
    if not recorded or not (lot.work / "checks.json").exists():
        return {"status": "missing", "document": None}
    preview = current.get("check_preview_id", current.get("preview_id"))
    pack = preview_path(lot, preview) / "pack.json"
    canonical = json.loads(pack.read_text())["checks"] if pack.is_file() else None
    try:
        freshness = "current" if check_signature(lot, current) == recorded else "stale"
    except (OSError, ValueError, StudioError):
        freshness = "stale"
    return {
        "status": freshness,
        "document": canonical,
        "revision": current["check_revision"],
        "feature_map": current.get("feature_map", {}),
        "names": current.get("checked_names", {}),
    }


def validate_spatial_design(
    lot: LotPaths, options: Options, feature_map: dict[str, str], fused: bool
) -> None:
    site = json.loads((lot.work / "site.json").read_text())
    surface, _ = _surface(lot, fused)
    problems = list(grading_issues(options, site, surface))
    if not problems:
        return
    issues = []
    for problem in problems:
        message = problem.message.capitalize() + "."
        if problem.code == "outside_parcel" and problem.geometry.area > 0:
            message = f"{problem.geometry.area:.2f} m² of the terrace lies outside the parcel."
        item = {"feature_id": feature_map[problem.feature_id], "message": message}
        if problem.geometry.geom_type in {
            "Polygon",
            "MultiPolygon",
            "LineString",
            "MultiLineString",
        }:
            item["geometry_projected"] = mapping(problem.geometry)
        issues.append(item)
    code = problems[0].code
    titles = {
        "empty_design": "Revise the flagged terraces around protected areas.",
        "outside_parcel": "Move the flagged geometry inside the parcel.",
        "protected": "Review the conflict with a protected feature.",
        "unsupported": "Review missing or inferred ground under the design.",
    }
    raise StudioError(code, titles[code], issues=issues)


def recalculate(lot: LotPaths, job: Job, expected: int) -> dict:
    current = require_revision(lot, expected)
    fused, surface_fingerprint = require_spatial_surface(lot, current)
    if checks(lot)["status"] == "current":
        result = {
            "check_revision": current["check_revision"],
            "feature_map": current["feature_map"],
        }
        return job.step("Reuse current feasibility", lambda: {**result, "skipped": True})
    draft = read_draft(current["draft"]) if "draft" in current else None
    return checked_publish(lot, job, current, draft, fused, surface_fingerprint, expected)


def checked_publish(
    lot: LotPaths,
    job: Job,
    current: dict,
    draft: Draft | None,
    fused: bool,
    surface_fingerprint: str,
    revision: int,
    changes: dict | None = None,
) -> dict:
    """Write the draft as options.gpkg, validate it, run the checks, prepare the preview and
    publish the new state in one transaction. ``changes`` (a new draft, history, revision) are
    part of the state the checks are signed against, so an edit and its checks land together or
    not at all. ``revision`` is the revision of the draft that was checked."""
    with engine_errors(), Transaction(lot) as txn:
        assert_options_source(lot, current)
        paths = [
            *surface_inputs(lot, fused),
            rules_file(lot),
            lot.work / "site.json",
            lot.project_yaml,
        ]
        inputs = hash_files(paths, lot.root)
        options = lot.root / "options.gpkg"
        accepted = accepted_keeps(lot, current)
        if draft is None:
            draft, features = imported_options(lot)
            loaded = load_options(options)
        checked_draft = draft.model_dump(mode="json")
        preserve_keeps(accepted, checked_draft)
        if "draft" in current or changes:
            loaded, features = job.step(
                "Validate design geometry", lambda: write_options(options, draft)
            )
        validate_spatial_design(lot, loaded, features, fused)
        opt_digest = hash_files([options], lot.root)
        job.step(
            "Calculate feasibility", lambda: check(lot, rules_path=rules_file(lot), fused=fused)
        )
        job.step(
            "Prepare design preview", lambda: preview_pack(lot, fused=fused, rules=rules_file(lot))
        )
        if inputs != hash_files(paths, lot.root) or opt_digest != hash_files([options], lot.root):
            raise StudioError(
                "changed_inputs", "Engine inputs changed during the job. Retry.", status=409
            )
        signed = {**current, **(changes or {})}
        signature = check_signature(lot, signed)
        preview = save_preview(lot)
        txn.publish(
            job,
            {
                **signed,
                "check_fingerprint": signature,
                "check_revision": revision,
                "surface_fingerprint": surface_fingerprint,
                "preview_id": preview,
                "check_preview_id": preview,
                "feature_map": features,
                "source_options_sha": options_signature(lot),
                "checked_names": draft.options,
                "protected_keeps": protected_keeps(checked_draft),
            },
        )
    return {"check_revision": revision, "feature_map": features}


def validate(lot: LotPaths, job: Job, expected: int) -> dict:
    current = require_revision(lot, expected)
    fused, _ = require_spatial_surface(lot, current)
    draft = read_draft(current["draft"]) if "draft" in current else imported_options(lot)[0]
    preserve_keeps(accepted_keeps(lot, current), draft.model_dump(mode="json"))
    with TemporaryDirectory(dir=lot.root) as directory:
        options = Path(directory) / "options.gpkg"
        loaded, feature_map = job.step(
            "Validate projected design", lambda: write_options(options, draft)
        )
        validate_spatial_design(lot, loaded, feature_map, fused)
    return {"feature_map": feature_map}


def _log_view(lot: LotPaths, current: dict) -> tuple[dict, list[dict], dict]:
    """(base, ops, draft): the draft the log starts from, the committed ops, and the draft now.
    The log is trusted only while the stored draft is exactly what it produced. A legacy writer
    (PUT /draft, objects, options, chat before M1-07) replaces the draft; then the log restarts
    with that draft as its base (ADR 0030)."""
    draft = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    count = current.get("oplog_count")
    if count is not None and current.get("oplog_head") == oplog.digest(draft):
        ops = oplog.read_log(lot, count, current.get("oplog_sha"))
        if ops is not None:
            return current["oplog_base"], ops, draft
    return draft, [], draft


def design_state(lot: LotPaths) -> dict:
    current = state(lot)
    base, ops, draft = _log_view(lot, current)
    return {
        "revision": current.get("revision", 0),
        "base": base,
        "log": ops,
        "cursor": len(ops),
        "draft": draft,
        "checks": {"status": checks(lot)["status"]},
    }


def _checks_status(current: dict) -> dict:
    """After an op the checks are `stale`: they take seconds, and Recalculate runs them (D11)."""
    return {"status": "stale" if current.get("check_fingerprint") else "missing"}


def post_ops(
    lot: LotPaths,
    expected: int,
    raw_ops: list,
    base_cursor: int | None = None,
    *,
    origins: tuple[str, ...] = ("hand",),
    issued: Mapping[str, str] = {},
) -> dict:
    """Append design ops to the log and make the result the draft, as revision + 1. All of the
    ops apply or none do. `base_cursor` first drops the ops after it (undo, redo). An op whose
    `op_id` is already in the log is skipped. The caller holds the lot writer lock."""
    current = require_revision(lot, expected)
    assert_options_source(lot, current)
    base, ops, draft = _log_view(lot, current)
    cursor = len(ops) if base_cursor is None else base_cursor
    if cursor > len(ops):
        raise StudioError("cursor", f"The log has {len(ops)} ops; base_cursor is {cursor}.")
    kept = ops[:cursor]
    doc = draft if cursor == len(ops) else _fold(base, kept)
    seen = {op["op_id"] for op in kept}
    added, skipped = [], []
    for raw in raw_ops:
        try:
            op = design_ops.validate(raw)
            if op["op_id"] in seen:
                same = next((o for o in [*kept, *added] if o["op_id"] == op["op_id"]), None)
                if same is not None and oplog.dumps(same) != oplog.dumps(op):
                    raise StudioError("id_reused", "That op_id was used for a different op.")
                skipped.append(op["op_id"])
                continue
            if op["origin"] not in origins and issued.get(oplog.op_digest(op)) != oplog.digest(doc):
                raise StudioError(
                    "origin",
                    f"This endpoint accepts only {', '.join(origins)} ops, "
                    "or an op the server proposed for this exact design.",
                    status=422,
                )
            doc = design_ops.apply(doc, op)
        except design_ops.OpRefused as err:
            raise StudioError(err.code, str(err)) from err
        seen.add(op["op_id"])
        added.append(op)
    revision = current.get("revision", 0)
    if not added and cursor == len(ops):
        return _post_result(current, revision, len(ops), skipped)
    log = [*kept, *added]
    sha = oplog.write_log(lot, log)
    updated = {
        **current,
        "revision": revision + 1,
        "draft": doc,
        "redo": [],  # a new edit clears the older Studio redo
        "protected_keeps": accepted_keeps(lot, current),
        "source_options_sha": options_signature(lot),
        "oplog_count": len(log),
        "oplog_sha": sha,
        "oplog_base": base,
        "oplog_head": oplog.digest(doc),
    }
    save_state(lot, updated)
    return _post_result(updated, revision + 1, len(log), skipped)


def log_before(lot: LotPaths, current: dict) -> tuple[dict, list[dict]]:
    """The log (base and committed ops) a writer that publishes its own draft will extend."""
    base, ops, _ = _log_view(lot, current)
    return base, ops


def append_chat_batch(lot: LotPaths, before: tuple[dict, list[dict]], batch: dict) -> bool:
    """A chat edit was published as the next revision by the checked path. Make its `batch` the
    last op of the log, when base + log + batch reproduce the stored draft exactly. Otherwise the
    log is left to restart from that draft (ADR 0030), and this returns False."""
    current = state(lot)
    base, ops = before
    log = [*ops, batch]
    try:
        doc = _fold(base, log)
    except design_ops.OpRefused:
        return False
    if oplog.digest(doc) != oplog.digest(current["draft"]):
        return False
    sha = oplog.write_log(lot, log)
    save_state(
        lot,
        {
            **current,
            "oplog_count": len(log),
            "oplog_sha": sha,
            "oplog_base": base,
            "oplog_head": oplog.digest(current["draft"]),
        },
    )
    return True


def _post_result(current: dict, revision: int, cursor: int, skipped: list[str]) -> dict:
    return {
        "revision": revision,
        "cursor": cursor,
        "engine_values": {},
        "checks": _checks_status(current),
        "skipped": skipped,
    }


def _fold(base: dict, ops: list[dict]) -> dict:
    doc = base
    for op in ops:
        doc = design_ops.apply(doc, op)
    return doc
