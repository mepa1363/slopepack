"""Studio draft persistence and validated transfer to engine options."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, model_validator
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from slopepack import gdalcli
from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM
from slopepack.options import OptionsError, load_options, refuse_unsaved_edits
from slopepack.project import LotPaths, ProjectConfig, fingerprint, hash_files
from slopepack.rules_model import resolve_rules_path
from slopepack.steps.check import STEP_VERSION as CHECK_VERSION
from slopepack.steps.check import check
from slopepack.steps.fuse import surface_inputs
from slopepack.studio.core import (
    Identifier,
    Job,
    Label,
    Request,
    StudioError,
    Transaction,
    preview_path,
)
from slopepack.studio.engine import (
    accepted_surface,
    engine_errors,
    preview_pack,
    require_revision,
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


class LineString(Request):
    type: Literal["LineString"]
    coordinates: Line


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
        for ring in rings:
            for east, north in ring:
                if not (100_000 <= east <= 1_000_000 and 0 <= north <= 10_000_000):
                    raise ValueError("Use projected EPSG:2955 metre coordinates.")
        return self


class Draft(Request):
    version: Literal[1] = 1
    units: Literal["m"] = "m"
    crs: Literal["EPSG:2955"] = WORKING_CRS
    vertical_datum: Literal["CGVD2013"] = WORKING_VDATUM.value
    options: dict[Slot, Label] = Field(default_factory=dict)
    features: list[Feature] = Field(default_factory=list, max_length=300)

    @model_validator(mode="after")
    def unique_ids(self) -> "Draft":
        if len({f.id for f in self.features}) != len(self.features):
            raise ValueError("Each feature needs a unique ID.")
        if any(f.option is not None and f.option not in self.options for f in self.features):
            raise ValueError("Each design feature must belong to an alternative in this draft.")
        return self


def options_signature(lot: LotPaths) -> str | None:
    path = lot.root / "options.gpkg"
    refuse_unsaved_edits(path)
    return hash_files([path], lot.root) if path.is_file() else None


def imported_options(lot: LotPaths) -> tuple[Draft, dict[str, str]]:
    path = lot.root / "options.gpkg"
    if not path.is_file():
        return Draft(), {}
    loaded = load_options(path)
    ids = {}
    features = []
    for kind, parts in (
        ("terrace", loaded.terraces),
        ("wall", loaded.walls),
        ("keep", loaded.keep),
    ):
        for part in parts:
            ident = uuid5(NAMESPACE_URL, f"slopepack:{lot.root}:{kind}:{part.fid}").hex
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
    options = {part.option: f"Option {part.option}" for part in loaded.terraces}
    return Draft.model_validate({"features": features, "options": options}), ids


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
    undo = current.get("undo", [])
    redo = current.get("redo", [])
    if action == "undo" and undo:
        updated, undo, redo = undo[-1], undo[:-1], [*redo, original]
    elif action == "redo" and redo:
        updated, undo, redo = redo[-1], [*undo, original], redo[:-1]
    elif action == "import":
        imported, _features = imported_options(lot)
        updated = imported.model_dump(mode="json")
        undo, redo = [*undo, original], []
    elif action == "edit" and draft is not None:
        updated = draft.model_dump(mode="json")
        if updated == original:
            return draft_state(lot)
        undo, redo = [*undo, original], []
    else:
        raise StudioError("history", "There is no matching draft change.")
    save_state(
        lot,
        {
            **current,
            "revision": expected + 1,
            "draft": updated,
            "source_options_sha": actual_source,
            "undo": undo[-MAX_HISTORY:],
            "redo": redo[-MAX_HISTORY:],
        },
    )
    return draft_state(lot)


def write_options(path: Path, draft: Draft) -> dict[str, str]:
    layers: dict[str, list[dict]] = {"terraces": [], "walls": [], "keep": []}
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
    if not layers["terraces"]:
        raise StudioError("empty_design", "Draw at least one terrace before recalculating.")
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
    return {
        part.id: mapping[layer][part.fid]
        for layer, parts in (
            ("terraces", loaded.terraces),
            ("walls", loaded.walls),
            ("keep", loaded.keep),
        )
        for part in parts
    }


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


def boundary_review(lot: LotPaths, draft: Draft) -> None:
    parcel = shape(json.loads((lot.work / "site.json").read_text())["parcel"]["geometry"])
    keeps = unary_union(
        [shape(f.geometry_projected.model_dump()) for f in draft.features if f.kind == "keep"]
    )
    issues = []
    empty_terraces = []
    for f in draft.features:
        if f.kind == "keep":
            continue
        geometry = shape(f.geometry_projected.model_dump())
        if f.kind == "terrace":
            geometry = geometry.difference(keeps)
            if geometry.is_empty:
                empty_terraces.append(
                    {"feature_id": f.id, "message": "Protected cutouts leave an empty terrace."}
                )
                continue
        outside = geometry.difference(parcel)
        if outside.is_empty:
            continue
        issue = {"feature_id": f.id, "message": "Wall extends outside the parcel."}
        if f.kind == "terrace":
            issue = {
                "feature_id": f.id,
                "message": f"{outside.area:.2f} m² of the terrace lies outside the parcel.",
                "geometry_projected": mapping(outside),
            }
        issues.append(issue)
    if empty_terraces:
        raise StudioError(
            "empty_design",
            "Revise the flagged terraces around protected areas.",
            issues=empty_terraces + issues,
        )
    if issues:
        raise StudioError(
            "outside_parcel", "Move the flagged geometry inside the parcel.", issues=issues
        )


def recalculate(lot: LotPaths, job: Job, expected: int) -> dict:
    current = require_revision(lot, expected)
    if checks(lot)["status"] == "current":
        result = {
            "check_revision": current["check_revision"],
            "feature_map": current["feature_map"],
        }
        return job.step("Reuse current feasibility", lambda: {**result, "skipped": True})
    fused = current.get("surface") == "fused"
    draft = Draft.model_validate(current["draft"]) if "draft" in current else None
    with engine_errors(), Transaction(lot) as txn:
        assert_options_source(lot, current)
        paths = [
            *surface_inputs(lot, fused),
            rules_file(lot),
            lot.work / "site.json",
            lot.project_yaml,
        ]
        inputs = hash_files(paths, lot.root)
        checked_draft, features = imported_options(lot) if draft is None else (draft, {})
        if draft is not None:
            features = job.step(
                "Validate design geometry", lambda: write_options(lot.root / "options.gpkg", draft)
            )
        boundary_review(lot, checked_draft)
        options = lot.root / "options.gpkg"
        opt_digest = hash_files([options], lot.root)
        job.step(
            "Calculate feasibility", lambda: check(lot, rules_path=rules_file(lot), fused=fused)
        )
        job.step("Prepare design preview", lambda: preview_pack(lot, fused=fused))
        if inputs != hash_files(paths, lot.root) or opt_digest != hash_files([options], lot.root):
            raise StudioError(
                "changed_inputs", "Engine inputs changed during the job. Retry.", status=409
            )
        signature = check_signature(lot, current)
        preview = save_preview(lot)
        txn.publish(
            job,
            {
                **current,
                "check_fingerprint": signature,
                "check_revision": expected,
                "surface_fingerprint": accepted_surface(lot, fused),
                "preview_id": preview,
                "check_preview_id": preview,
                "feature_map": features,
                "source_options_sha": options_signature(lot),
                "checked_names": draft.options if draft else {},
            },
        )
    return {"check_revision": expected, "feature_map": features}


def validate(lot: LotPaths, job: Job, expected: int) -> dict:
    current = require_revision(lot, expected)
    draft = (
        Draft.model_validate(current["draft"]) if "draft" in current else imported_options(lot)[0]
    )
    with TemporaryDirectory(dir=lot.root) as directory:
        mapping = job.step(
            "Validate projected design",
            lambda: write_options(Path(directory) / "options.gpkg", draft),
        )
    boundary_review(lot, draft)
    return {"feature_map": mapping}
