"""Immutable, same-revision deliveries produced by the existing exporters."""

import hashlib
import html
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from slopepack import gdalcli
from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM
from slopepack.pack_structures import EAVE_FILE, TREES_FILE
from slopepack.project import LotPaths, hash_files
from slopepack.steps.exports import FILES
from slopepack.steps.package import package
from slopepack.studio.core import Job, StudioError, now, studio_dir, write_json
from slopepack.studio.design import Slot, check_signature, checks, rules_file
from slopepack.studio.engine import (
    VIEWER,
    engine_errors,
    require_revision,
    require_spatial_surface,
    state,
)

Format = Literal["viewer", "pdf", "dxf", "gis"]
FORMAT_FILES = {
    "viewer": ("index.html", "pack.json", "terrain.bin", "terrain.bin.gz"),
    "pdf": ("sheet.pdf",),
    "dxf": ("site.dxf",),
    "gis": tuple(f"data/{file}" for file in FILES),
}
PUBLIC_FILES = {file for files in FORMAT_FILES.values() for file in files} | {
    "manifest.json",
    "pack.zip",
}


OBJECTS_NOT_INCLUDED = (
    "Design objects (deck, pergola, fire pit, planting, fence) are not included in this pack."
)


def _object_slots(draft: dict) -> tuple[set[str], set[str]]:
    """(options that have terraces, options that have objects) in a stored draft."""
    terraces = {f["option"] for f in draft.get("features", []) if f["kind"] == "terrace"}
    return terraces, {o["option"] for o in draft.get("objects", [])}


def _options(source: Path, target: Path, slots: list[Slot]) -> None:
    layer_names = {name.lower(): name for name, _ in gdalcli.list_layers(source)}
    layers = {}
    for name in ("terraces", "walls", "keep"):
        if name not in layer_names:
            continue
        features = gdalcli.read_layer(source, layer_names[name])
        layers[name] = [
            f
            for f in features
            if name == "keep"
            or str(
                next((v for k, v in f["properties"].items() if k.lower() == "option"), "")
            ).upper()
            in slots
        ]
    gdalcli.write_layers(target, {key: rows for key, rows in layers.items() if rows})


def _client_page(
    template: Path, selected: Slot | None, contractor: str, note: str, objects: bool = False
) -> None:
    source = VIEWER.read_text()
    block = (
        '<section id="client-details" aria-label="Delivery notes">'
        "<strong>Preliminary feasibility</strong> · Elevations and quantities carry uncertainty. "
        "This pack is for concept review. Survey, structural design and permits "
        "require separate review."
        + (f"<p>{html.escape(contractor)}</p>" if contractor else "")
        + (f"<p>{html.escape(note)}</p>" if note else "")
        + (f"<p>{html.escape(OBJECTS_NOT_INCLUDED)}</p>" if objects else "")
        + "</section>"
    )
    selected_attr = f' data-client-option="{selected}"' if selected else ""
    template.write_text(
        source.replace("<body>", f'<body data-client="true"{selected_attr}>').replace(
            "</main>", "</main>" + block
        )
    )


def _is_current(
    lot: LotPaths, manifest: dict, current: dict, surface: str | None, fresh: bool
) -> bool:
    """A pack is current only while the inputs it was built from are unchanged.

    Manifests written before `check_fingerprint` existed cannot be confirmed as current, so they are
    listed but never reported as current.
    """
    if "check_fingerprint" not in manifest or surface is None:
        return False
    if manifest["revision"] != current.get("revision") or manifest["surface_sha256"] != surface:
        return False
    if manifest["check_fingerprint"] != current.get("check_fingerprint"):
        return False
    return fresh or not manifest["options"]


def deliveries(lot: LotPaths) -> list[dict]:
    folder = studio_dir(lot) / "deliveries"
    items = sorted(
        (
            json.loads(path.read_text())
            for path in folder.glob("*/manifest.json")
            if not path.parent.name.startswith(".") and (path.parent / "pack.zip").exists()
        ),
        key=lambda value: value["generated"],
        reverse=True,
    )
    if not items:
        return items
    current = state(lot)
    try:
        surface = require_spatial_surface(lot, current)[1]
    except (OSError, ValueError, StudioError):
        surface = None
    fresh = checks(lot)["status"] == "current" if any(item["options"] for item in items) else False
    return [{**item, "current": _is_current(lot, item, current, surface, fresh)} for item in items]


def generate(
    lot: LotPaths,
    job: Job,
    expected: int,
    slots: list[Slot],
    formats: list[Format],
    selected: Slot | None,
    contractor: str,
    note: str,
    acknowledged: bool,
) -> dict:
    from slopepack.steps.check import check

    current = require_revision(lot, expected)
    if (lot.root / "exploration.json").is_file():
        raise StudioError(
            "exploration_delivery",
            "Export this Explore design with the slopepack package command.",
        )
    if current.get("surface") == "fused":
        raise StudioError(
            "private_scan",
            "Sharing scan-derived surfaces is disabled. Activate base terrain first.",
        )
    if not formats or (selected is not None and selected not in slots):
        raise StudioError(
            "selection", "Select formats and a starting alternative from the included options."
        )
    if slots:
        data = checks(lot)
        if data["status"] != "current":
            raise StudioError(
                "stale_checks",
                "Run checks before exporting alternatives.",
                status=409,
            )
        if any(
            slot not in {item["option"] for item in data["document"]["options"]} for slot in slots
        ):
            raise StudioError("selection", "Select checked alternatives.")
        terrace_slots, object_slots = _object_slots(current.get("draft") or {})
        bare = [s for s in slots if s not in terrace_slots]
        if bare:
            names = ", ".join(f"Option {s}" for s in bare)
            raise StudioError(
                "objects_only",
                f"{names} has no terrace, only design objects, and a pack does not include "
                "objects yet. Leave it out of the delivery or add a terrace to it.",
            )
        if not acknowledged:
            raise StudioError(
                "preliminary", "Acknowledge the preliminary limitations and unresolved checks."
            )
    if "viewer" in formats and not VIEWER.is_file():
        raise StudioError("setup", "The viewer build is missing. Run Studio setup.")

    _, source_signature = require_spatial_surface(lot, current)
    if current.get("surface_fingerprint") != source_signature:
        raise StudioError(
            "stale_surface",
            "Rebuild or refresh the Studio site before exporting this surface.",
            status=409,
        )
    has_objects = bool(slots) and bool(set(slots) & _object_slots(current.get("draft") or {})[1])
    folder = studio_dir(lot) / "deliveries"
    folder.mkdir(exist_ok=True)
    ident = uuid4().hex
    with engine_errors(), TemporaryDirectory(dir=studio_dir(lot)) as directory:
        root = Path(directory)
        stage = LotPaths(root / "engine")
        stage.root.mkdir()
        stage.ensure()
        shutil.copytree(lot.work, stage.work, dirs_exist_ok=True)
        shutil.copy2(lot.project_yaml, stage.project_yaml)
        for decisions in (EAVE_FILE, TREES_FILE):  # the homeowner's confirmed eave and tree choices
            if (lot.root / decisions).is_file():
                shutil.copy2(lot.root / decisions, stage.root / decisions)
        for file in ("checks.json", "options.json", "check_surface.sha256"):
            (stage.work / file).unlink(missing_ok=True)
        rules = rules_file(lot) if slots else None
        if slots and rules:
            job.step(
                "Select delivery alternatives",
                lambda: _options(lot.root / "options.gpkg", stage.root / "options.gpkg", slots),
            )
            job.step("Calculate selected alternatives", lambda: check(stage, rules_path=rules))
        template = None
        if "viewer" in formats:
            template = root / "client.html"
            _client_page(
                template, selected or (slots[0] if slots else None), contractor, note, has_objects
            )
        job.step(
            "Generate same-revision exports",
            lambda: package(stage, viewer_html=template, no_pdf="pdf" not in formats, rules=rules),
        )
        output = root / "snapshot"
        output.mkdir()
        file_records = []
        for file in sorted({p for fmt in formats for p in FORMAT_FILES[fmt]}):
            source = stage.pack / file
            if source.is_file():
                dest = output / file
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, dest)
                with dest.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                file_records.append({"path": file, "sha256": digest, "bytes": dest.stat().st_size})
        size = sum(item["bytes"] for item in file_records)
        manifest = {
            "version": 1,
            "id": ident,
            "revision": expected,
            "generated": now(),
            "crs": WORKING_CRS,
            "vertical_datum": WORKING_VDATUM,
            "surface": "base",
            "surface_sha256": source_signature,
            "rules_sha256": hash_files([rules], lot.root) if rules else None,
            "options_sha256": hash_files([stage.root / "options.gpkg"], stage.root)
            if slots
            else None,
            "check_fingerprint": current.get("check_fingerprint"),
            "options": slots,
            "starting_option": selected or (slots[0] if slots else None),
            "formats": formats,
            "files": file_records,
            "bytes": size,
            "over_budget": size > 2_000_000,
            "qa_status": (
                "failed"
                if any(
                    v["status"] == "fail"
                    for v in (current.get("qa_base") or {}).get("classes", {}).values()
                )
                else "unverified"
            ),
            "preliminary_acknowledged": acknowledged,
            "federal_surface_observations_included": False,
            "notes": [OBJECTS_NOT_INCLUDED] if has_objects else [],
        }
        write_json(output / "manifest.json", manifest)
        with ZipFile(output / "pack.zip", "w", ZIP_DEFLATED) as archive:
            for file in [*(item["path"] for item in file_records), "manifest.json"]:
                archive.write(output / file, file)
        if source_signature != require_spatial_surface(lot, current)[1] or (
            slots and check_signature(lot, current) != current["check_fingerprint"]
        ):
            raise StudioError(
                "changed_inputs", "Engine inputs changed. Regenerate the pack.", status=409
            )
        job.begin_publication()
        output.rename(folder / ident)
    return manifest
