"""Compile a terrain/design revision into a read-only portable scene bundle."""

import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import rasterio
from pydantic import TypeAdapter
from shapely.affinity import translate
from shapely.geometry import LineString, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from slopepack import design
from slopepack.checkschema import ChecksDoc
from slopepack.field_evidence import field_snapshot
from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM
from slopepack.object_identity import FILENAME as IDENTITY_STORE
from slopepack.object_identity import identity_snapshot
from slopepack.observation_schema import FILES as SURFACE_FILES
from slopepack.options import Options, Terrace, Wall, load_options, stamp_terraces
from slopepack.packschema import ExplorationLayout, Origin
from slopepack.project import Lock, LotPaths, ProjectConfig, hash_files
from slopepack.provenance import Provenance, RasterProvenance
from slopepack.raster import NODATA
from slopepack.rules_model import resolve_rules_path
from slopepack.scene_contract import (
    AssetRef,
    Camera,
    DesignRevision,
    Geometry,
    Orthographic,
    SceneManifest,
    SceneObject,
    SurfaceMask,
)
from slopepack.scene_geometry import (
    Mesh,
    draped_lines,
    grading_region,
    ground_height,
    level_mesh,
    outlines,
    surface_mesh,
)
from slopepack.scene_glb import write_glb
from slopepack.spatial_integrity import validate_grading
from slopepack.steps.check import STEP as CHECK_STEP
from slopepack.steps.check import _surface, check_fingerprint
from slopepack.steps.clip import require_accepted_clip
from slopepack.steps.fuse import FUSED_FILES, surface_inputs
from slopepack.steps.package import (
    ORIGIN_METHOD,
    _validate_exploration,
    exploration_platform,
    origin_height,
    validate_layout_surface,
)
from slopepack.steps.surfaces import read_surfaces


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


class _Bundle:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.objects: list[SceneObject] = []
        self.rendered: list[tuple[str, Geometry]] = []
        self.provenance: dict[str, Provenance] = {}

    def asset(self, name: str, data: bytes) -> AssetRef:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return AssetRef(path=name, sha256=hashlib.sha256(data).hexdigest())

    def geometry(self, value: Geometry) -> AssetRef:
        data = _json_bytes(value.model_dump(mode="json"))
        digest = hashlib.sha256(data).hexdigest()
        return self.asset(f"geometry/{digest}.json", data)

    def add(
        self,
        metadata: dict[str, Any],
        geometry: Geometry,
        visible: Geometry | None = None,
    ) -> None:
        item = SceneObject(
            **metadata,
            geometry=self.geometry(geometry),
            visible_geometry=None if visible is None else self.geometry(visible),
        )
        self.objects.append(item)
        self.rendered.append((item.id, visible or geometry))


def _mask(
    bundle: _Bundle,
    paths: tuple[Path, Path],
    grid: tuple,
    role: str,
    prefix: str,
) -> SurfaceMask:
    mask_path, sidecar = paths
    schema = RasterProvenance.model_validate_json(sidecar.read_bytes())
    with rasterio.open(mask_path) as data:
        if (data.crs, data.transform, data.shape) != grid or data.dtypes != ("uint8",):
            raise ValueError(f"{mask_path.name}: expected byte mask on the accepted surface grid")
        values = set(map(int, np.unique(data.read(1))))
    if schema.mask_file != mask_path.name or not values <= set(schema.mask_values.values()):
        raise ValueError(f"{mask_path.name}: mask does not match its provenance legend")
    bundle.provenance.update({f"{prefix}.{key}": value for key, value in schema.cells.items()})
    return SurfaceMask(
        role=role,
        classes=schema.mask_values,
        asset=bundle.asset(mask_path.name, mask_path.read_bytes()),
    )


def _wall_mesh(
    surface: design.Surface,
    origin: Origin,
    wall: Wall,
    terraces: list[Terrace],
    keep: BaseGeometry | None,
) -> Geometry:
    line = wall.geometry
    chainages = {0.0, line.length}
    chainages.update(
        k * design.WALL_STEP_M for k in range(1, math.ceil(line.length / design.WALL_STEP_M))
    )
    distance = 0.0
    for a, b in zip(line.coords[:-1], line.coords[1:], strict=True):
        distance += math.dist(a, b)
        chainages.add(min(distance, line.length))

    pairs = []
    for chainage in sorted(chainages):
        p = line.interpolate(chainage)
        profile = design.wall_side_levels(surface, wall, terraces, keep, chainage)
        if profile is None:
            raise ValueError(f"{wall.id}: missing geometry at wall chainage {chainage:g} m")
        bottom, top = sorted(profile[:2])
        e, n = p.x - origin.e, p.y - origin.n
        pairs.append(((e, n, bottom - origin.h), (e, n, top - origin.h)))

    mesh = Mesh()
    for (a, b), (c, d) in zip(pairs[:-1], pairs[1:], strict=True):
        if c != d:
            mesh.add((a, c, d))
        if a != b:
            mesh.add((a, d, b))
    return mesh.geometry(wall.id)


def _add_outline(
    bundle: _Bundle,
    surface: design.Surface,
    origin: Origin,
    metadata: dict[str, Any],
    geometry: BaseGeometry,
) -> None:
    local = translate(geometry, xoff=-origin.e, yoff=-origin.n)
    bundle.add(metadata, draped_lines(surface, origin, outlines(local), metadata["id"]))


def _site_geometry(
    bundle: _Bundle, surface: design.Surface, origin: Origin, site: dict[str, Any]
) -> None:
    entries = [
        ("site:parcel", "parcel", "parcel", site["parcel"]),
        *(
            (
                _footprint_id(f, len(site["footprints"])),
                "building",
                "footprints",
                f,
            )
            for f in site["footprints"]
        ),
    ]
    for object_id, kind, key, feature in entries:
        bundle.provenance[key] = Provenance.model_validate(site["provenance"][key])
        metadata = {
            "id": object_id,
            "kind": kind,
            "role": "existing",
            "provenance": [key, "dem.measured", "dem.inferred"],
        }
        if kind == "building":
            metadata.update(
                protected=True,
                height_basis="unavailable",
                height_reason="The source describes a City roofline without a confirmed height",
            )
        _add_outline(bundle, surface, origin, metadata, shape(feature["geometry"]))


def _footprint_id(feature: dict[str, Any], footprint_count: int) -> str:
    if feature.get("id") is not None:
        key = hashlib.sha256(_json_bytes(feature["id"])).hexdigest()
        return f"site:footprint:source:{key}"
    if footprint_count == 1:
        return "site:footprint:single"
    key = hashlib.sha256(_json_bytes(feature["geometry"])).hexdigest()
    return f"site:footprint:legacy:{key}"


def _protected_inventory(
    bundle: _Bundle, surface: design.Surface, origin: Origin, options: Options
) -> None:
    if options.keep:
        bundle.provenance["protection"] = Provenance(
            source="options.gpkg keep layer",
            acquired=options.file_date,
            method="operator-drawn protected footprint; elevations draped from terrain",
            status="designed",
            sigma_from="assumed",
            dims=2,
        )
    for feature in options.keep:
        _add_outline(
            bundle,
            surface,
            origin,
            {
                "id": f"manual:keep:{feature.fid}",
                "kind": "keep",
                "role": "existing",
                "protected": True,
                "provenance": ["protection", "dem.measured", "dem.inferred"],
            },
            feature.geometry,
        )


def _manual(
    bundle: _Bundle,
    lot: LotPaths,
    surface: design.Surface,
    origin: Origin,
    accepted: tuple[Path, Path, Path],
    surface_hash: str,
    selection: str,
    options: Options,
    rules_path: Path | None,
    watched: dict[Path, str],
) -> tuple[DesignRevision, BaseGeometry]:
    source = lot.root / "options.gpkg"
    rules = rules_path or resolve_rules_path(ProjectConfig.load(lot.project_yaml).rules, lot.root)
    inputs = [*accepted, lot.work / "site.json", source, rules]
    checks, normalized, stamp = (
        lot.work / name
        for name in (
            "checks.json",
            "options.json",
            "check_surface.sha256",
        )
    )
    for path in [rules, checks, normalized, stamp]:
        watched[path] = hash_files([path], lot.root)
    terraces = [terrace for terrace in options.terraces if terrace.option == selection]
    terraces = terraces or stamp_terraces(options.stamps, selection)  # a Shape stamp option
    if not terraces:
        raise ValueError(f"option {selection!r} has no terrace geometry")
    lock = Lock(lot.lock)
    if lock.is_stale(CHECK_STEP, check_fingerprint(lot, inputs), [checks, normalized, stamp]):
        raise ValueError("manual options need fresh check results. Run slopepack check first.")
    if stamp.read_text() != surface_hash:
        raise ValueError("manual checks refer to a different accepted surface")
    checks_data = checks.read_bytes()
    doc = ChecksDoc.model_validate_json(checks_data)
    if not any(option.option == selection for option in doc.options):
        raise ValueError(f"no checks for option {selection}")
    bundle.provenance["options"] = doc.provenance["options"]
    revision = DesignRevision(
        kind="manual",
        selection=selection,
        source_sha256=options.source_sha256,
        checks=bundle.asset("checks.json", checks_data),
    )
    keep = unary_union([obj.geometry for obj in options.keep]) if options.keep else None
    effective = []
    for terrace in terraces:
        geometry = translate(
            design.effective_geometry(terrace, keep), xoff=-origin.e, yoff=-origin.n
        )
        effective.append(geometry)
        obj_id = f"manual:terraces:{terrace.fid}"
        bundle.add(
            {"id": obj_id, "kind": "terrace", "role": "proposed", "provenance": ["options"]},
            level_mesh(geometry, terrace.level_m - origin.h, obj_id),
        )
    for wall in options.walls:
        if wall.option == selection:
            bundle.add(
                {
                    "id": f"manual:walls:{wall.fid}",
                    "kind": "wall",
                    "role": "proposed",
                    "provenance": ["options", "dem.measured", "dem.inferred"],
                },
                _wall_mesh(surface, origin, wall, terraces, keep),
            )
    return revision, grading_region(effective)


def _exploration(
    bundle: _Bundle,
    surface: design.Surface,
    origin: Origin,
    site: dict[str, Any],
    data: bytes,
    idea: str,
    depth: float | None,
    options: Options | None,
) -> DesignRevision:
    layout = ExplorationLayout.model_validate_json(data)
    _validate_exploration(layout, site, origin.e, origin.n)
    platform = idea in ("deck", "hybrid")
    if depth is not None and not platform:
        raise ValueError("deck depth applies to deck and hybrid only")
    if platform:
        limit = layout.hybrid_depth_m if idea == "hybrid" else layout.extended_depth_m
        depth = limit if depth is None else depth
        if not 1 <= depth <= limit or depth * 2 != round(depth * 2):
            raise ValueError("deck depth must respect layout limits and half-metre increments")
    validate_layout_surface(layout, surface, origin, options, idea, depth)
    revision = DesignRevision(
        kind="exploration",
        selection=idea,
        source_sha256=hashlib.sha256(data).hexdigest(),
        deck_depth_m=depth,
    )
    bundle.provenance["exploration"] = Provenance(
        source=layout.source,
        acquired=layout.date.isoformat(),
        method="curated editable exploration layout",
        status="designed",
        sigma_v_m=0,
        sigma_from="assumed",
    )
    role = {"role": "proposed", "provenance": ["exploration", "dem.measured", "dem.inferred"]}
    if depth is not None:
        top = ground_height(surface, origin, layout.deck_start)
        if not math.isfinite(top):
            raise ValueError("deck: missing ground at the starting edge midpoint")
        bundle.add(
            {"id": "exploration:deck", "kind": "deck", **role},
            level_mesh(exploration_platform(layout, depth), top, "deck"),
        )
    if idea in ("garden", "hybrid"):
        for kind, bounds in (("planting", layout.planting), ("play", layout.play)):
            bundle.add(
                {"id": f"exploration:{kind}", "kind": kind, **role},
                surface_mesh(surface, origin, box(*bounds), clip_inside=True, label=kind),
            )
        bundle.add(
            {"id": "exploration:route", "kind": "route", **role},
            draped_lines(surface, origin, [LineString(layout.route)], "route"),
        )
    return revision


def _overview(parcel: BaseGeometry) -> Camera:
    west, south, east, north = parcel.bounds
    span = max(east - west, north - south, 1.0)
    return Camera(
        id="camera:overview",
        eye=(span, -span, span),
        target=(0, 0, 0),
        up=(0, 0, 1),
        near_m=0.1,
        far_m=span * 8,
        width_px=960,
        height_px=640,
        projection=Orthographic(type="orthographic", vertical_span_m=span * 1.6),
    )


def compile_scene(
    lot: LotPaths,
    output: Path,
    *,
    option: str | None = None,
    idea: str | None = None,
    deck_depth: float | None = None,
    cameras: Path | None = None,
    observations: Path | None = None,
    include_field: bool = False,
    include_identity: bool = False,
    rules: Path | None = None,
    fused: bool = False,
) -> Path:
    """Write a new bundle atomically without editing the source lot or Studio pack."""
    if option is not None and idea is not None:
        raise ValueError("choose either a manual option or an exploration idea")
    if deck_depth is not None and idea is None:
        raise ValueError("deck depth requires an exploration idea")
    if rules is not None and option is None:
        raise ValueError("rules apply to a checked manual option")
    output = output.resolve()
    if output.exists() or any(
        output.is_relative_to(p.resolve())
        for p in (
            lot.work,
            lot.raw,
            lot.pack,
        )
    ):
        raise ValueError("scene output must be a new directory outside work, raw and pack")
    accepted = surface_inputs(lot, fused)
    if not fused:
        require_accepted_clip(lot, accepted)
    dem, mask, sidecar = accepted
    site_path = lot.work / "site.json"
    fused_masks = tuple(lot.work / name for name in FUSED_FILES[1:3]) if fused else ()
    paths = [*accepted, site_path, *fused_masks]
    layout = lot.root / "exploration.json"
    inventory = lot.root / "options.gpkg"
    if inventory.exists() or option is not None:
        paths.append(inventory)
    if idea is not None:
        paths.append(layout)
    if option is not None:
        paths.append(lot.project_yaml)
    if cameras is not None:
        paths.append(cameras)
    if observations is not None:
        paths.extend(observations / name for name in (*SURFACE_FILES, "observations.json"))
    watched = {path: hash_files([path], lot.root) for path in paths}
    surface_hash = hash_files(accepted, lot.root)
    site = json.loads(site_path.read_bytes())
    parcel = shape(site["parcel"]["geometry"])
    if site["crs"] != WORKING_CRS or parcel.is_empty or not parcel.is_valid:
        raise ValueError("expected a valid site parcel in EPSG:2955")
    with rasterio.open(dem) as data:
        if data.crs is None or data.crs.to_epsg() != 2955:
            raise ValueError("accepted surface must be EPSG:2955")
        grid = data.crs, data.transform, data.shape
        datum = data.tags().get("VERTICAL_DATUM")
        if datum not in (None, WORKING_VDATUM.value):
            raise ValueError("accepted surface must be CGVD2013")
        raw = data.read(1)
    with rasterio.open(mask) as data:
        if (data.crs, data.transform, data.shape) != grid:
            raise ValueError("status mask is not on the accepted surface grid")
        raw_mask = data.read(1)
    origin = Origin(
        e=round(parcel.centroid.x),
        n=round(parcel.centroid.y),
        h=origin_height(raw, raw_mask),
        method=ORIGIN_METHOD,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".slopepack-scene-", dir=output.parent) as directory:
        staging = Path(directory) / "bundle"
        bundle = _Bundle(staging)
        masks = [_mask(bundle, (mask, sidecar), grid, "surface_status", "dem")]
        if fused:
            masks.append(_mask(bundle, fused_masks, grid, "surface_source", "dem_source"))
        surface, _ = _surface(lot, fused)
        surface.z[(raw_mask == 0) | (raw == NODATA)] = np.nan
        options = load_options(inventory) if inventory in watched else None
        if options is not None:
            _protected_inventory(bundle, surface, origin, options)
        existing = surface_mesh(surface, origin)
        revision = None
        visible = None
        if option is not None:
            assert options is not None
            validate_grading(options, site, surface, option)
            revision, region = _manual(
                bundle,
                lot,
                surface,
                origin,
                accepted,
                surface_hash,
                option,
                options,
                rules,
                watched,
            )
            visible = surface_mesh(surface, origin, region, label="graded terrain")
        bundle.add(
            {
                "id": "terrain:accepted",
                "kind": "terrain",
                "role": "existing",
                "provenance": [
                    key for key in bundle.provenance if key.startswith(("dem.", "dem_source."))
                ],
            },
            existing,
            visible,
        )
        _site_geometry(bundle, surface, origin, site)
        if idea is not None:
            revision = _exploration(
                bundle, surface, origin, site, layout.read_bytes(), idea, deck_depth, options
            )
        observation_asset = None
        if observations is not None:
            read_surfaces(observations, surface_hash)
            for name in SURFACE_FILES:
                bundle.asset(f"observations/{name}", (observations / name).read_bytes())
            observation_asset = bundle.asset(
                "observations/observations.json", (observations / "observations.json").read_bytes()
            )
        scene = SceneManifest(
            surface_observations=observation_asset,
            version=1,
            origin=origin,
            accepted_surface_sha256=surface_hash,
            design=revision,
            provenance=bundle.provenance,
            objects=sorted(bundle.objects, key=lambda obj: (obj.kind != "terrain", obj.id)),
            surface_masks=masks,
            cameras=(
                TypeAdapter(list[Camera]).validate_json(cameras.read_bytes())
                if cameras is not None
                else [_overview(parcel)]
            ),
            glb=bundle.asset("scene.glb", write_glb(sorted(bundle.rendered))),
        )
        if include_field:
            snapshot = field_snapshot(lot.root / "field-evidence.sqlite3", scene)
            scene.field_observations = bundle.asset(
                "observations/field.json", _json_bytes(snapshot)
            )
        if include_identity:
            identities = identity_snapshot(lot.root / IDENTITY_STORE, scene=scene)
            scene.object_identities = bundle.asset(
                "observations/identities.json", _json_bytes(identities)
            )
        bundle.asset("scene.json", _json_bytes(scene.model_dump(mode="json", exclude_none=True)))
        if inventory.exists() != (inventory in watched):
            raise ValueError("protected inventory changed during compilation")
        if any(hash_files([path], lot.root) != expected for path, expected in watched.items()):
            raise ValueError("scene inputs changed during compilation")
        if fused:
            surface_inputs(lot, True)  # Check the accepted fit still identifies these files.
        else:
            require_accepted_clip(lot, accepted)
        if output.exists():
            raise FileExistsError(output)
        staging.rename(output)
    return output / "scene.json"
