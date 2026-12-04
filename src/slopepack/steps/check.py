"""check: run the rule pack on each option and write work/checks.json (SPEC sections 6 and 7).

Inputs: work/dem.tif + dem_mask.tif + sidecar, work/site.json, options.gpkg, the rule pack.
Outputs: work/checks.json (schema: slopepack.checkschema) and work/options.json (the normalised
options and wall samples, for the pack). Every number is a Quantity with provenance (ADR 0007).
"""

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from shapely.geometry import LineString, mapping, shape
from shapely.ops import unary_union

from slopepack import design
from slopepack import objects as design_objects
from slopepack.checkschema import (
    ChecksDoc,
    Conflict,
    Drainage,
    OptionChecks,
    PublicationFinding,
    Quantity,
    StampCheck,
    StepsCheck,
    Takeoff,
    TerraceCheck,
    WallCheck,
)
from slopepack.design import (
    DrainageRulesIn,
    Sigmas,
    Surface,
    TakeoffRulesIn,
    VolumeResult,
    combine_walls,
    cut_fill,
    drainage,
    effective_geometry,
    takeoff,
    wall_heights,
)
from slopepack.grading import (
    ROLE_CONCEPT,
    PathSpec,
    StepsSpec,
    TerraceSpec,
    cut_fill_design,
    grid_of,
    rasterize_stamps,
    specs_from_stamps,
    steps_report,
    terrace_walls,
)
from slopepack.object_checks import check_objects
from slopepack.option_summary import summarise
from slopepack.options import (
    Options,
    Terrace,
    Wall,
    load_options,
    refuse_unsaved_edits,
    stamp_terraces,
)
from slopepack.project import Lock, LotPaths, ProjectConfig, atomic_write, fingerprint, hash_files
from slopepack.provenance import Provenance, RasterProvenance
from slopepack.raster import NODATA
from slopepack.rules_model import load_rules, resolve_rules_path
from slopepack.spatial_integrity import grading_issues
from slopepack.steps.fuse import surface_inputs

STEP = "check"
STEP_VERSION = 10
LEVEL_MARGIN_M = 3.0  # a design level this far outside the DEM's heights is probably relative
NOT_CHECKED = [
    "property-line setbacks",
    "the lot-grading bylaw beyond the foundation drainage rule",
    "fences on or above walls",
    "any City rule that is not in rules/calgary.yaml",
]
# One line, added only when the draft has plants or paint. They are not in the gpkg.
PLANTS_AND_PAINT_NOT_CHECKED = "plants and paint are not checked yet"
STEPS_METHOD = (
    "equal risers covering the rise between the two ends on the design raster "
    "(grading.steps_report); the ends are read as given and no sigma is added"
)
BASIS = ["dem.measured", "dem.inferred", "options"]


def _q(
    value: float | None,
    unit: str,
    status: str = "designed",
    method: str = "",
    prov: list[str] | None = None,
    low: float | None = None,
    high: float | None = None,
    sigma: float | None = None,
    reason: str | None = None,
) -> Quantity:
    if value is None:
        return Quantity(
            value=None,
            unit=unit,
            status="unknown",
            prov=prov or BASIS,
            method=method,
            reason=reason or "no data",
        )  # type: ignore[arg-type]
    return Quantity(
        value=value,
        low=low,
        high=high,
        sigma=sigma,
        unit=unit,
        status=status,  # type: ignore[arg-type]
        prov=prov or BASIS,
        method=method,
        reason=reason,
    )


def _surface(lot: LotPaths, fused: bool = False) -> tuple[Surface, dict[str, Provenance]]:
    dem, mask_path, sidecar = surface_inputs(lot, fused)
    with rasterio.open(dem) as d, rasterio.open(mask_path) as m:
        z = d.read(1).astype("float64")
        z[z == NODATA] = np.nan
        mask = m.read(1)
        transform = d.transform
    side = RasterProvenance.model_validate_json(sidecar.read_text())
    meas, inf = side.cells["measured"], side.cells["inferred"]
    sigmas = Sigmas(
        meas.sigma_v_m,
        meas.sigma_random_m,
        inf.sigma_v_m,
        inf.sigma_random_m,  # type: ignore[arg-type]
    )
    return Surface(z, mask, transform, sigmas), {"dem.measured": meas, "dem.inferred": inf}


STAMP_METHOD = (
    "bank volume on the DEM grid, stamps rasterised onto the cells (a cell is in a stamp by its "
    "centre, so edges can be one cell off); no swell or compaction factor"
)
SURFACE_NOT_CHOSEN = "surface not chosen yet; counted as level usable ground (ADR 0028)"
WALL_TYPE_NOT_CHOSEN = "wall type not chosen yet; the takeoff costs the walls as block"
STAMPS_NOT_IN_DRAINAGE = (
    "Grading stamps reshape the ground; the drainage model reads only the existing ground and "
    "drawn terraces, so stamps are not in it."
)


def _volume_quantities(
    parts: list[VolumeResult], which: str, method: str | None = None
) -> tuple[Quantity, Quantity]:
    """Option total of cut or fill. Terrace bands add linearly: the systematic offset is shared."""
    method = method or (
        "bank volume on the DEM grid, terrace minus keep areas; no swell or compaction factor"
    )
    unknown = [p for p in parts if getattr(p, which) is None]
    if unknown:
        why = "; ".join(p.reason or "no data" for p in unknown)
        return _q(None, "m3", method=method, reason=why), _q(None, "m2", method="area", reason=why)
    value = sum(getattr(p, which) for p in parts)
    lo = sum(getattr(p, f"{which}_range")[0] for p in parts)
    hi = sum(getattr(p, f"{which}_range")[1] for p in parts)
    sigma = sum(getattr(p, f"sigma_{which}") for p in parts)
    area = sum(getattr(p, f"{which}_area") for p in parts)
    status = "inferred" if sum(p.inferred_area for p in parts) > 0 else "designed"
    note = next((p.reason for p in parts if p.reason), None)  # e.g. concept ground left out
    return (
        _q(value, "m3", status, method, low=lo, high=hi, sigma=sigma, reason=note),
        _q(area, "m2", status, "area where the design surface differs from the ground"),
    )


def check_fingerprint(lot: LotPaths, inputs: list[Path]) -> str:
    params = {
        "step": STEP,
        "version": STEP_VERSION,
        "constants": [
            design.TRANSECT_STEP_M, design.MAX_SHIFT_M, design.CORR_LENGTH_M, design.WALL_STEP_M,
            design.SIDE_OFFSET_M, LEVEL_MARGIN_M, design.PARALLEL_COS, design.MIN_STACK_OVERLAP_M,
        ],
    }  # fmt: skip
    return fingerprint(inputs, params, lot.root)


def _draft_has_plants_or_paint(lot: LotPaths) -> bool:
    """Plants and paint live on the Studio draft, not in options.gpkg."""
    path = lot.root / ".studio" / "state.json"
    if not path.is_file():
        return False
    try:
        draft = json.loads(path.read_text()).get("draft") or {}
    except (OSError, json.JSONDecodeError, AttributeError):
        return False
    return isinstance(draft, dict) and bool(draft.get("plants") or draft.get("paint"))


def _plants_line_matches(path: Path, wanted: bool) -> bool:
    try:
        listed = json.loads(path.read_text()).get("not_checked")
    except (OSError, json.JSONDecodeError, AttributeError, TypeError):
        return False
    if not isinstance(listed, list):
        return False
    return (PLANTS_AND_PAINT_NOT_CHECKED in listed) is bool(wanted)


def check(
    lot: LotPaths,
    options_path: Path | None = None,
    rules_path: Path | None = None,
    *,
    fused: bool = False,
    plants_or_paint: bool | None = None,
) -> dict[str, Any]:
    dem, mask, sidecar = surface_inputs(lot, fused)
    for name, hint in ((dem.name, "clip"), (mask.name, "clip"), ("site.json", "resolve")):
        if not (lot.work / name).exists():
            raise FileNotFoundError(f"{lot.work / name} missing; run `slopepack {hint}` first")
    options_file = options_path or lot.root / "options.gpkg"
    if not options_file.exists():
        raise FileNotFoundError(f"{options_file} missing: draw the terrace options in QGIS first")
    cfg = ProjectConfig.load(lot.project_yaml)
    if (
        rules_path is not None
    ):  # an explicit path is used as given, never replaced by the bundled pack
        if not rules_path.is_file():
            raise FileNotFoundError(f"rules file {rules_path} not found")
        rules_file = rules_path
    else:
        rules_file = resolve_rules_path(cfg.rules, lot.root)
    refuse_unsaved_edits(options_file)  # before the lock check: a stale file must not look fresh
    inputs = [dem, mask, sidecar, lot.work / "site.json"]
    inputs += [options_file, rules_file]
    out, out_options = lot.work / "checks.json", lot.work / "options.json"
    surface_sha = hash_files([dem, mask, sidecar], lot.root)
    out_surface = lot.work / "check_surface.sha256"
    produced = [out, out_options, out_surface]
    lock = Lock(lot.lock)
    fp = check_fingerprint(lot, inputs)
    if plants_or_paint is None:
        plants_or_paint = _draft_has_plants_or_paint(lot)
    # Plants are not in the gpkg, so a fresh lock can still be the wrong not_checked line.
    if not lock.is_stale(STEP, fp, produced) and _plants_line_matches(out, plants_or_paint):
        return {"skipped": True, "notes": []}
    lock.invalidate(STEP)
    for f in produced:
        f.unlink(missing_ok=True)

    options = load_options(options_file)
    rules = load_rules(rules_file)
    surface, dem_prov = _surface(lot, fused)
    site = json.loads((lot.work / "site.json").read_text())
    footprints = [shape(f["geometry"]) for f in site["footprints"]]
    _sanity_check_levels(options, surface)

    prov: dict[str, Provenance] = {
        **dem_prov,
        "options": Provenance(
            source=f"options file {options_file.name} (contractor design)",
            method="validated projected options; levels are absolute CGVD2013 heights",
            acquired=options.file_date,
            status="designed",  # type: ignore[arg-type]
            sigma_v_m=0.0,
            sigma_from="assumed",
            dims=3,
        ),
    }
    if "footprints" in site["provenance"]:
        prov["footprints"] = Provenance.model_validate(site["provenance"]["footprints"])
    findings = list(grading_issues(options, site, surface))
    flat = rules.flat()
    keep_all = unary_union([k.geometry for k in options.keep]) if options.keep else None

    result_options: list[OptionChecks] = []
    options_json: list[dict[str, Any]] = []
    walls_json: dict[str, list[dict[str, Any]]] = {}
    option_names = (
        {t.option for t in options.terraces}
        | {o.option for o in options.objects}
        | {s.option for s in options.stamps}
    )
    for opt in sorted(option_names):
        terraces = [t for t in options.terraces if t.option == opt]
        walls = [w for w in options.walls if w.option == opt]
        stamps = [s for s in options.stamps if s.option == opt]
        stamp_checks: list[StampCheck] = []
        step_checks: list[StepsCheck] = []
        concept_q: Quantity | None = None
        method: str | None = None
        if stamps:  # loading refuses an option with drawn terraces or walls and stamps
            terraces, walls, parts, stamp_checks, concept_q, step_checks = _stamp_option(
                surface, opt, stamps, flat.get("steps.max_riser_m")
            )
            method = STAMP_METHOD
            keep_opt = (
                None  # a stamp regrades what is under it: keep areas are findings, not cut-outs
            )
        else:
            keep_opt = keep_all
            parts = [cut_fill(surface, t, keep_all) for t in terraces]
        cut_q, cut_area = _volume_quantities(parts, "cut", method)
        fill_q, fill_area = _volume_quantities(parts, "fill", method)
        changed = sum(p.changed_area for p in parts)
        inferred = sum(p.inferred_area for p in parts)
        no_volume = next((p for p in parts if stamps and p.cut is None), None)  # not a false 0
        terrace_checks = [
            TerraceCheck(
                id=t.id,
                surface=t.surface,
                level_m=_q(
                    t.level_m, "m", "designed", "level_m from options.gpkg (CGVD2013)", ["options"]
                ),
                area_m2=_q(
                    effective_geometry(t, keep_opt).area,
                    "m2",
                    "designed",
                    "polygon area minus keep areas",
                    ["options"],
                ),
            )
            for t in terraces
        ]
        conflicts = _conflicts(terraces, options.keep, footprints, "footprints" in prov)
        publication_findings = []
        terrace_ids = {t.id for t in terraces}
        feature_ids = terrace_ids | {w.id for w in walls}
        for issue in findings:
            if issue.feature_id not in feature_ids:
                continue
            sources = ["options"]
            if issue.code == "outside_parcel":
                prov["parcel"] = Provenance.model_validate(site["provenance"]["parcel"])
                sources.append("parcel")
                if issue.feature_id in terrace_ids:
                    conflicts.insert(
                        0,
                        Conflict(
                            kind="terrace_outside_parcel",
                            a=issue.feature_id,
                            b="site:parcel",
                            status="fail",
                            geometry_projected=mapping(issue.geometry),
                            overlap_m2=_q(
                                issue.geometry.area,
                                "m2",
                                "designed",
                                "effective terrace area outside the parcel",
                                sources,
                            ),
                        ),
                    )
            elif issue.code == "unsupported":
                sources.extend(["dem.measured", "dem.inferred"])
            elif issue.message == "intersects a protected roofline" and "footprints" in prov:
                sources.append("footprints")
            publication_findings.append(
                PublicationFinding(
                    feature_id=issue.feature_id,
                    code=issue.code,
                    status="unknown" if issue.code == "unsupported" else "fail",
                    reason=issue.message,
                    geometry_projected=None if issue.geometry.is_empty else mapping(issue.geometry),
                    prov=sources,
                )
            )
        permit_rule = flat["retaining_wall.permit_height_m"]
        combine_rule = flat["retaining_wall.combine_within_m"]
        wres = [wall_heights(surface, w, terraces, keep_opt, permit_rule.value) for w in walls]
        comb = combine_walls(walls, wres, combine_rule.value, permit_rule.value)
        tk_rules = TakeoffRulesIn(
            flat["takeoff.block_course_m"].value,
            flat["takeoff.base_depth_m"].value,
            flat["takeoff.base_width_m"].value,
            flat["takeoff.drain_zone_m"].value,
        )
        wall_checks, takeoffs = [], []
        for w, r, c in zip(walls, wres, comb, strict=True):
            tk = takeoff(r, tk_rules)
            takeoffs.append(tk)
            rp = ["rules.retaining_wall.permit_height_m", "dem.measured", "dem.inferred", "options"]
            why = c.reason
            wall_checks.append(
                WallCheck(
                    id=w.id,
                    type=w.type,
                    length_m=_q(r.length, "m", "designed", "length of the drawn line", ["options"]),
                    max_height_m=_q(
                        r.max_height,
                        "m",
                        "designed",
                        "step between the two sides, sampled every 0.25 m",
                        rp,
                        sigma=r.sigma_at_max,
                        low=None if r.lower is None else r.lower,
                        high=r.upper,
                        reason=r.reason if r.max_height is None else None,
                    ),
                    at_chainage_m=_q(
                        r.at_chainage,
                        "m",
                        "designed",
                        "chainage of the highest sample",
                        ["options"],
                    ),
                    combined_height_m=_q(
                        c.combined_height,
                        "m",
                        "designed",
                        "sum of the highest heights of stacked walls within the combine distance",
                        rp + ["rules.retaining_wall.combine_within_m"],
                        reason=c.reason,
                    ),
                    combined_with=c.combined_with,
                    permit=c.permit,
                    reason=why,
                )
            )
            options_json_wall = {
                "id": w.id,
                "type": w.type,
                "coords": [list(p) for p in w.geometry.coords],
                "samples": [[s, h, sg] for s, h, sg in r.samples],
            }
            walls_json.setdefault(opt, []).append(options_json_wall)
        takeoff_q = _takeoff_total(takeoffs, walls)
        dr_rules = _dr_rules(flat)
        dr = drainage(surface, footprints, [] if stamps else terraces, options.keep, dr_rules)
        option_objects = [
            o
            for o in options.objects
            if o.option == opt and o.kind not in design_objects.DECORATIVE_KINDS
        ]
        object_checks = check_objects(option_objects, surface, site, flat, prov)
        if "parcel" not in prov:
            prov["parcel"] = Provenance.model_validate(site["provenance"]["parcel"])
        drainage_model = _with_objects(
            _drainage_model(dr, set(prov), "foundation_drainage.foundation_offset_m" in flat),
            has_objects=bool(option_objects),
        )
        if stamps:
            drainage_model = _with_stamps(drainage_model)
        summary = summarise(
            terraces=[(t.surface, effective_geometry(t, keep_opt)) for t in terraces],
            objects=option_objects,
            parcel=shape(site["parcel"]["geometry"]),
            roofs=unary_union(footprints) if footprints else None,
            fill=fill_q,
            object_checks=object_checks,
            conflicts=conflicts,
            findings=publication_findings,
            drainage=drainage_model if terraces else None,
            walls=wall_checks,
            area_prov=[
                "options",
                "parcel",
                *(f"object.{o.id}" for o in option_objects if o.kind in ("deck", "pergola")),
                *(["footprints"] if "footprints" in prov else []),
            ],
        )
        result_options.append(
            OptionChecks(
                option=opt,  # type: ignore[arg-type]
                terraces=terrace_checks,
                cut_m3=cut_q,
                fill_m3=fill_q,
                changed_area_m2=_q(
                    None if no_volume else changed,
                    "m2",
                    "designed",
                    "area of the terraces that is reshaped",
                    reason=no_volume.reason if no_volume else None,
                ),
                inferred_area_m2=_q(
                    None if no_volume else inferred,
                    "m2",
                    "inferred",
                    "reshaped area under a roofline (inferred ground)",
                    reason=no_volume.reason if no_volume else None,
                ),
                walls=wall_checks,
                conflicts=conflicts,
                publication_findings=publication_findings,
                drainage=drainage_model,
                takeoff=takeoff_q,
                objects=object_checks,
                summary=summary,
                stamps=stamp_checks,
                concept_area_m2=concept_q,
                steps=step_checks,
            )
        )
        options_json.append(
            {
                "option": opt,
                "walls": walls_json.get(opt, []),
                "terraces": [
                    {
                        "id": t.id,
                        "level_m": t.level_m,
                        "surface": t.surface,
                        "geometry": mapping(effective_geometry(t, keep_opt)),
                    }
                    for t in terraces
                ],
            }
        )
    existing = _drainage_model(
        drainage(surface, footprints, [], options.keep, _dr_rules(flat)),
        set(prov),
        "foundation_drainage.foundation_offset_m" in flat,
    )
    not_checked = [*NOT_CHECKED]
    if plants_or_paint:
        not_checked.append(PLANTS_AND_PAINT_NOT_CHECKED)
    doc = ChecksDoc(
        provenance=prov,
        rules=flat,
        not_checked=not_checked,
        existing_drainage=existing,
        options=result_options,
    )
    atomic_write(out, doc.model_dump_json(indent=2))
    atomic_write(
        out_options,
        json.dumps(
            {
                "keep": [
                    {"id": k.id, "kind": k.kind, "geometry": mapping(k.geometry)}
                    for k in options.keep
                ],
                "version": 1,
                "options": options_json,
                "warnings": options.warnings,
            },
            allow_nan=False,
        ),
    )
    atomic_write(out_surface, surface_sha)
    lock.record(STEP, fp, produced)
    return {"skipped": False, "notes": options.warnings}


OBJECTS_NOT_IN_DRAINAGE = (
    "Design objects (deck, pergola, fire pit, planting, fence) are not in the drainage model, so "
    "a pass cannot be given for an option that has them."
)


def _with_stamps(model: Drainage) -> Drainage:
    """Stamps change the ground the drainage model reads, so it cannot say pass or fail."""
    return model.model_copy(
        update={
            "status": "unknown",
            "reason": STAMPS_NOT_IN_DRAINAGE,
            "indicative": None,
            "min_fall_pct": None,
        }
    )


def _off_grid(specs: list[Any], grid: Any) -> bool:
    """True when a pad reaches past the DEM grid: its volume would be a partial total."""
    x1, y0 = grid.x0 + grid.nx * grid.cell, grid.y_top - grid.ny * grid.cell
    return any(
        not (grid.x0 <= x <= x1 and y0 <= y <= grid.y_top)
        for spec in specs
        if isinstance(spec, TerraceSpec)
        for x, y in spec.ring
    )


def _stamp_option(
    surface: Surface, opt: str, stamps: list[Any], steps_rule: Any
) -> tuple[
    list[Terrace],
    list[Wall],
    list[VolumeResult],
    list[StampCheck],
    Quantity | None,
    list[StepsCheck],
]:
    """The terraces, derived walls, cut/fill, per-stamp checks, concept area and steps of an
    option that uses Shape stamps. Volumes come from the designed stamps only (pads and batters);
    concept brushes feed no check, so the ground they reshape is reported on its own as
    `concept_area_m2` and a reason says that those cells are not in the numbers. Steps do not
    regrade; their rise is read from that design raster."""
    grid = grid_of(surface.transform, surface.z.shape)
    stored = specs_from_stamps(stamps, opt)
    step_specs = [spec for spec in stored if isinstance(spec, StepsSpec)]
    specs = [spec for spec in stored if not isinstance(spec, StepsSpec)]
    designed = [spec for spec in specs if spec.role == "designed"]
    full = rasterize_stamps(surface.z, grid, specs)
    raster = rasterize_stamps(surface.z, grid, designed)
    concept_cells = int((full.role == ROLE_CONCEPT).sum())
    if _off_grid(designed, grid):
        result = VolumeResult(
            None, None, None, None, None, None, 0.0, 0.0, 0.0,
            reason="a stamp reaches past the DEM, so its volume is not known",
        )  # fmt: skip
    else:
        result = cut_fill_design(surface, raster.design, raster.role, raster.daylit)
        if concept_cells and result.reason is None:  # volumes are real but leave concept out
            result.reason = (
                f"concept: {concept_cells} cells are concept ground and excluded from checks"
            )
    daylit = {spec.id: raster.daylit[i] for i, spec in enumerate(designed)}
    terraces = stamp_terraces(stamps, opt)
    by_id = {t.id: t for t in terraces}
    walls: list[Wall] = []
    checks: list[StampCheck] = []
    for spec in specs:
        if not isinstance(spec, TerraceSpec):
            if spec.role == "concept":
                checks.append(
                    StampCheck(
                        id=spec.id,
                        kind="concept_brush",
                        role="concept",
                        reason="concept: excluded from checks",
                    )  # fmt: skip
                )
            else:
                checks.append(
                    StampCheck(
                        id=spec.id,
                        kind="path" if isinstance(spec, PathSpec) else "berm",
                        role="designed",
                    )
                )
            continue
        terrace = by_id[spec.id]
        walls += [
            Wall(w.id, terrace.fid, opt, "block", LineString(w.line), terrace.studio_id)
            for w in terrace_walls(spec)
        ]
        checks.append(
            StampCheck(
                id=spec.id,
                kind="terrace",
                role="designed",
                level_m=_q(
                    spec.level_m, "m", "designed", "level_m of the stamp (CGVD2013)", ["options"]
                ),
                area_m2=_q(
                    terrace.geometry.area, "m2", "designed", "area of the pad, before any batter",
                    ["options"],
                ),
                daylit=daylit[spec.id],
                reason=f"{SURFACE_NOT_CHOSEN}; {WALL_TYPE_NOT_CHOSEN}",
            )
        )  # fmt: skip
    concept_q = (
        _q(
            concept_cells * grid.cell**2,
            "m2",
            "designed",
            "ground reshaped by concept brushes; excluded from every check",
            ["options"],
        )
        if concept_cells
        else None
    )
    return (
        terraces, walls, [result], checks, concept_q,
        _recorded_steps(raster.design, grid, step_specs, steps_rule),
    )  # fmt: skip


def _recorded_steps(
    design: np.ndarray, grid: Any, specs: list[StepsSpec], rule: Any
) -> list[StepsCheck]:
    """One record per steps line. No lines means an empty list, which is not a pass."""
    prov = ["options", "dem.measured", "dem.inferred"]
    if rule is not None:
        prov = ["rules.steps.max_riser_m", *prov]

    def unknown(identifier: str, reason: str, rule_status: str | None) -> StepsCheck:
        return StepsCheck(
            id=identifier,
            count=_q(None, "count", method=STEPS_METHOD, prov=prov, reason=reason),
            riser_m=_q(None, "m", method=STEPS_METHOD, prov=prov, reason=reason),
            status="unknown",
            reason=reason,
            rule="steps.max_riser_m" if rule_status else None,
            rule_status=rule_status,  # type: ignore[arg-type]
        )

    out: list[StepsCheck] = []
    for spec in specs:
        if rule is None:
            out.append(unknown(spec.id, "the rule pack has no steps.max_riser_m", None))
            continue
        report = steps_report(design, grid, spec, rule)
        if report.layout is None:
            out.append(unknown(spec.id, report.reason, report.rule_status))
            continue
        out.append(
            StepsCheck(
                id=spec.id,
                count=_q(float(report.layout.risers), "count", "designed", STEPS_METHOD, prov),
                riser_m=_q(report.layout.riser_m, "m", "designed", STEPS_METHOD, prov),
                status=report.status,
                reason=report.reason,
                indicative=report.indicative,
                rule="steps.max_riser_m",
                rule_status=report.rule_status,  # type: ignore[arg-type]
            )
        )
    return out


def _with_objects(model: Drainage, *, has_objects: bool) -> Drainage:
    """The drainage model knows terraces and keep areas only. For an option with objects a fail
    stands (objects cannot cure it) and anything else is `unknown`, saying why."""
    if not has_objects:
        return model
    reason = " ".join(t for t in (model.reason, OBJECTS_NOT_IN_DRAINAGE) if t)
    if model.status == "fail":
        return model.model_copy(update={"reason": reason})
    indicative = None if model.indicative == "pass" else model.indicative
    return model.model_copy(
        update={"status": "unknown", "reason": reason, "indicative": indicative}
    )


def _dr_rules(flat: dict[str, Any]) -> DrainageRulesIn:
    off = flat.get("foundation_drainage.foundation_offset_m")
    statuses = [
        flat["foundation_drainage.zone_m"].status,
        flat["foundation_drainage.min_slope_pct"].status,
        off.status if off else "confirmed",
    ]
    return DrainageRulesIn(
        flat["foundation_drainage.zone_m"].value,
        flat["foundation_drainage.min_slope_pct"].value,
        off.value if off else None,
        "placeholder" in statuses,
    )


def _sanity_check_levels(options: Options, surface: Surface) -> None:
    z = surface.z[np.isfinite(surface.z)]
    if z.size == 0:
        raise ValueError("the DEM has no valid cells; rerun `slopepack clip`")
    lo, hi = float(z.min()) - LEVEL_MARGIN_M, float(z.max()) + LEVEL_MARGIN_M
    levels = [(t.id, t.level_m) for t in options.terraces]
    levels += [
        (s.id, float(s.params["level_m"]["value"])) for s in options.stamps if s.kind == "terrace"
    ]
    bad = [(name, level) for name, level in levels if not (lo <= level <= hi)]
    if bad:
        names = ", ".join(f"{name} ({level:g} m)" for name, level in bad)
        raise ValueError(
            f"design level(s) {names} are far outside the ground heights "
            f"{lo + LEVEL_MARGIN_M:.1f} to {hi - LEVEL_MARGIN_M:.1f} m. "
            "Levels in options.gpkg are absolute CGVD2013 heights, "
            "not heights relative to the house or a bench mark."
        )


def _conflicts(
    terraces: list[Any],
    keep: list[Any],
    footprints: list[Any],
    has_fp_prov: bool,
) -> list[Conflict]:
    out: list[Conflict] = []
    for t in terraces:
        for k in keep:
            area = t.geometry.intersection(k.geometry).area
            if area > 0.01:
                out.append(
                    Conflict(
                        kind="terrace_overlaps_keep",
                        a=t.id,
                        b=k.id,
                        status="fail",
                        overlap_m2=_q(
                            area, "m2", "designed", "terrace area inside a keep area", ["options"]
                        ),
                    )
                )
        for i, f in enumerate(footprints, start=1):
            area = t.geometry.intersection(f).area
            if area > 0.01:
                out.append(
                    Conflict(
                        kind="terrace_overlaps_building",
                        a=t.id,
                        b=f"footprint {i}",
                        status="unknown",
                        overlap_m2=_q(
                            area,
                            "m2",
                            "designed",
                            "terrace area under the roofline (eaves?)",
                            ["options", "footprints"] if has_fp_prov else ["options"],
                        ),
                    )
                )
    return out


def _takeoff_total(takeoffs: list[Any], walls: list[Any]) -> Takeoff:
    m = "sum over this option's walls"
    rules = [
        "rules.takeoff.block_course_m",
        "rules.takeoff.base_depth_m",
        "rules.takeoff.base_width_m",
        "rules.takeoff.drain_zone_m",
    ]
    prov = [*rules, "dem.measured", "options"]
    gravel = sum(t.base_gravel_m3 for t in takeoffs)
    if any(t.block_courses is None for t in takeoffs):
        why = "a wall has no data under part of its length"
        return Takeoff(
            block_courses=_q(None, "count", method=m, prov=prov, reason=why),
            base_gravel_m3=_q(gravel, "m3", "designed", m, prov, low=gravel, high=gravel),
            backfill_m3=_q(None, "m3", method=m, prov=prov, reason=why),
        )
    courses = sum(t.block_courses for t in takeoffs)
    return Takeoff(
        block_courses=_q(
            float(courses),
            "count",
            "designed",
            m,
            prov,
            low=float(sum(t.block_courses_range[0] for t in takeoffs)),
            high=float(sum(t.block_courses_range[1] for t in takeoffs)),
        ),
        base_gravel_m3=_q(gravel, "m3", "designed", m, prov, low=gravel, high=gravel),
        backfill_m3=_q(
            sum(t.backfill_m3 for t in takeoffs),
            "m3",
            "designed",
            m,
            prov,
            low=sum(t.backfill_range[0] for t in takeoffs),
            high=sum(t.backfill_range[1] for t in takeoffs),
        ),
    )


def _drainage_model(r: Any, prov_keys: set[str], has_offset: bool) -> Drainage:
    prov = [
        "rules.foundation_drainage.zone_m",
        "rules.foundation_drainage.min_slope_pct",
        "dem.measured",
        "dem.inferred",
        "options",
    ]
    if "footprints" in prov_keys:
        prov.append("footprints")
    if has_offset:
        prov.append("rules.foundation_drainage.foundation_offset_m")
    m = (
        "fall over the drainage zone from the first usable ground outside the roofline band, "
        "transects every 0.25 m; a rise inside the zone is a fail"
    )
    status = "measured" if r.min_fall_existing_only else "designed"
    return Drainage(
        status=r.status,
        reason=r.reason,
        indicative=r.indicative,
        min_fall_pct=None
        if r.min_fall_pct is None
        else _q(r.min_fall_pct, "pct", status, m, prov, sigma=r.min_fall_sigma),
        transects=_q(float(r.transects), "count", status, m, prov),
        failing=_q(float(r.failing), "count", status, m, prov),
        unknown_count=_q(float(r.unknown_count), "count", status, m, prov),
    )
