"""Typer app: one sub-command per pipeline step."""

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import httpx
import typer
from pyproj.exceptions import ProjError
from rasterio.errors import RasterioError

from slopepack.env import get_secret
from slopepack.field_evidence import FieldObservation, append_observation, field_snapshot
from slopepack.gdalcli import GdalError
from slopepack.geodesy import DatumMismatchError
from slopepack.grids import GridError
from slopepack.object_identity import FILENAME as IDENTITY_STORE
from slopepack.object_identity import IdentityReview, identity_snapshot, record_review
from slopepack.options import OptionsError
from slopepack.project import LotPaths, ProjectConfig
from slopepack.rules_model import RulesError
from slopepack.scene_contract import SceneManifest
from slopepack.sources.calgary import CalgaryClient, CalgaryLookupError
from slopepack.sources.hrdem import HrdemClient
from slopepack.sources.township import DlsError, TownshipClient
from slopepack.steps.check import check as check_step
from slopepack.steps.clip import clip as clip_step
from slopepack.steps.dem import dem as dem_step
from slopepack.steps.derive import derive as derive_step
from slopepack.steps.fuse import fuse as fuse_step
from slopepack.steps.ground_qa import ground_qa as ground_qa_step
from slopepack.steps.package import package as package_step
from slopepack.steps.package import write_scan_workspace
from slopepack.steps.qa import qa as qa_step
from slopepack.steps.resolve import resolve as resolve_step
from slopepack.steps.scene import compile_scene
from slopepack.steps.surfaces import VerticalAccuracy, acquire_surfaces
from slopepack.writer import coordinated

app = typer.Typer(help="Calgary address to slope-true site pack.", no_args_is_help=True)


class DemSource(StrEnum):
    hrdem = "hrdem"
    city20 = "city20"


class Step(StrEnum):
    resolve = "resolve"
    dem = "dem"
    clip = "clip"
    fuse = "fuse"
    derive = "derive"
    check = "check"
    package = "package"


# Fixed to the repository checkout, not the current directory, so a lot folder cannot supply it.
VIEWER_HTML = Path(__file__).resolve().parents[2] / "viewer" / "dist" / "index.html"
_STEP_ERRORS = (
    DlsError,
    KeyError,
    LookupError,
    CalgaryLookupError,
    httpx.HTTPError,
    ValueError,
    OSError,
    DatumMismatchError,
    RasterioError,
    ProjError,
    GridError,
)
LotOpt = Annotated[Path, typer.Option("--lot", help="Lot folder (default: current directory).")]


@app.command()
def serve(
    lot: LotOpt = Path("."),
    lan: Annotated[bool, typer.Option("--lan", help="Listen on the local network.")] = False,
    port: Annotated[int, typer.Option(help="Port (0 picks a free one).")] = 8765,
) -> None:
    """Serve the packaged viewer read-only, with a token in the link."""
    from slopepack import serve as serve_mod

    index = LotPaths(lot).pack / "index.html"
    if not index.is_file():
        typer.echo(f"{index} not found: run `slopepack package` first", err=True)
        raise typer.Exit(code=1)
    token = serve_mod.new_token()
    host = serve_mod.lan_address() if lan else "127.0.0.1"
    httpd = serve_mod.make_server(
        LotPaths(lot).pack, "0.0.0.0" if lan else "127.0.0.1", port, token, extra_hosts=(host,)
    )
    typer.echo(
        "Read-only. Anyone on this network with the link can open the pack; Ctrl-C stops it."
    )
    typer.echo(serve_mod.lan_url(host, httpd.server_address[1], token))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


@app.command()
def init(
    address: str,
    name: str = "lot-001",
    root: Annotated[Path, typer.Option(help="Folder that holds lots.")] = Path("lots"),
) -> None:
    """Create the lot folder and project.yaml."""
    lot = LotPaths(root / name)
    if lot.project_yaml.exists():
        typer.echo(f"{lot.project_yaml} already exists", err=True)
        raise typer.Exit(code=1)
    lot.ensure()
    ProjectConfig(name=name, address=address).save(lot.project_yaml)
    typer.echo(f"created {lot.root}")


@app.command()
@coordinated
def resolve(
    lot: LotOpt = Path("."),
    parcel_id: Annotated[str | None, typer.Option(help="City cpid or roll number.")] = None,
) -> None:
    """Address to parcel polygon, building footprint, DLS section."""
    paths = LotPaths(lot)
    try:
        if parcel_id is not None:
            cfg = ProjectConfig.load(paths.project_yaml)
            cfg.parcel_id = parcel_id
            cfg.save(paths.project_yaml)
        key = get_secret("TOWNSHIP_CANADA_API_KEY")
        with httpx.Client(timeout=60) as http:
            site = resolve_step(
                paths, CalgaryClient(http), township=TownshipClient(http, key) if key else None
            )
    except _STEP_ERRORS as e:
        typer.echo(f"resolve failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    dls = site["dls"]
    typer.echo(
        f"parcel {site['parcel']['roll_number']}, {len(site['footprints'])} footprint(s), "
        f"DLS {dls.get('legal_location') or 'unknown: ' + dls['reason']}"
    )


@app.command()
@coordinated
def dem(
    lot: LotOpt = Path("."),
    source: Annotated[DemSource | None, typer.Option(help="hrdem or city20.")] = None,
    check: Annotated[bool, typer.Option(help="Report coverage and year only.")] = False,
    project: Annotated[str | None, typer.Option(help="HRDEM project (STAC item id).")] = None,
    file: Annotated[Path | None, typer.Option(help="city20: the delivered .asc file.")] = None,
    vertical_datum: Annotated[
        str | None, typer.Option(help="city20: datum of the file's heights, e.g. CGVD28.")
    ] = None,
) -> None:
    """Find and download (hrdem) or import (city20) DEM data covering parcel + buffer."""
    paths = LotPaths(lot)
    try:
        if any(v is not None for v in (source, project, file, vertical_datum)):
            cfg = ProjectConfig.load(paths.project_yaml)
            if source is not None:
                cfg.dem.source = source.value
            if (file is not None or vertical_datum is not None) and cfg.dem.source != "city20":
                raise ValueError("--file and --vertical-datum only apply to --source city20")
            if project is not None:
                cfg.dem.project = project
            if file is not None:
                cfg.dem.file = str(file.expanduser().resolve())
            if vertical_datum is not None:
                cfg.dem.vertical_datum = vertical_datum
            cfg.save(paths.project_yaml)
        with httpx.Client(timeout=60) as http:
            report = dem_step(paths, HrdemClient(http), check=check)
    except _STEP_ERRORS as e:
        typer.echo(f"dem failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    for r in report["items"]:
        typer.echo(
            f"{r['id']}  acquired {r['acquired']}  {r['resolution_m']:g} m  "
            f"EPSG:{r['epsg']}  coverage {r['coverage']:.1%}"
        )
    if not check:
        typer.echo(f"DEM: {report['selected']['raw_file']}")


@app.command()
def field(
    scene: Annotated[
        Path, typer.Option(help="Compiled scene.json whose existing objects were inspected.")
    ],
    lot: LotOpt = Path("."),
    observation: Annotated[Path | None, typer.Option(help="Local field observation JSON.")] = None,
    parent: Annotated[
        str | None, typer.Option(help="Expected head from the last inspection.")
    ] = None,
) -> None:
    """Inspect the local attribute history or append a field correction with its expected parent."""
    try:
        manifest = SceneManifest.model_validate_json(scene.read_bytes())
        store = LotPaths(lot).root / "field-evidence.sqlite3"
        if observation is None and parent is None:
            typer.echo(json.dumps(field_snapshot(store, manifest), indent=2))
        elif observation is not None and parent is not None:
            record = FieldObservation.model_validate_json(observation.read_bytes())
            typer.echo(append_observation(store, manifest, record, parent))
        else:
            raise ValueError("supply both --observation and --parent to append")
    except _STEP_ERRORS as error:
        typer.echo(f"field failed: {error}", err=True)
        raise typer.Exit(code=1) from error


@app.command()
def identity(
    lot: LotOpt = Path("."),
    accepted_scene: Annotated[Path | None, typer.Option(help="Accepted scene.json.")] = None,
    candidate_scene: Annotated[Path | None, typer.Option(help="Candidate scene.json.")] = None,
    review: Annotated[Path | None, typer.Option(help="Local identity review JSON.")] = None,
    parent: Annotated[str | None, typer.Option(help="Expected identity head.")] = None,
    revision: Annotated[str | None, typer.Option(help="Inspect a historical head.")] = None,
) -> None:
    """[experimental] Inspect or append a local building identity review."""
    store = LotPaths(lot).root / IDENTITY_STORE
    try:
        if review is None and accepted_scene is None and candidate_scene is None and parent is None:
            typer.echo(json.dumps(identity_snapshot(store, revision=revision), indent=2))
        elif review is not None and accepted_scene is not None and parent and revision is None:
            typer.echo(
                record_review(
                    store,
                    accepted_scene,
                    candidate_scene,
                    IdentityReview.model_validate_json(review.read_bytes()),
                    parent,
                )
            )
        else:
            raise ValueError("an identity review requires --review, --accepted-scene and --parent")
    except _STEP_ERRORS as error:
        typer.echo(f"identity failed: {error}", err=True)
        raise typer.Exit(code=1) from error


@app.command()
def surfaces(
    output: Annotated[
        Path, typer.Option(help="Directory for an immutable federal observation bundle.")
    ],
    lot: LotOpt = Path("."),
    vertical_accuracy_m: Annotated[
        float | None,
        typer.Option(
            help="Project vertical accuracy as 1 sigma in metres, converted as in ADR 0022 "
            "(RMSE as is, 95 % divided by 1.96, 90 % divided by 1.645)."
        ),
    ] = None,
    vertical_accuracy_source: Annotated[
        str | None,
        typer.Option(
            help="Where the figure was read and which statistic it was (RMSE, LE90, LE95, "
            "sigma). Required with it."
        ),
    ] = None,
) -> None:
    """Fetch the HRDEM DSM and calculate signed height above ground.

    A City 20 cm ground takes the height of the latest federal pair that covers the lot.
    """
    try:
        if (vertical_accuracy_m is None) != (vertical_accuracy_source is None):
            raise ValueError("--vertical-accuracy-m and --vertical-accuracy-source go together")
        if vertical_accuracy_source is not None and not re.search(
            r"rmse|sigma|le ?90|le ?95|90 ?%|95 ?%|68 ?%", vertical_accuracy_source, re.I
        ):
            raise ValueError(
                "--vertical-accuracy-source must name the statistic (RMSE, sigma, LE90, LE95) so "
                "the conversion to 1 sigma can be checked"
            )
        figure = (
            VerticalAccuracy(vertical_accuracy_m, vertical_accuracy_source)
            if vertical_accuracy_m is not None and vertical_accuracy_source is not None
            else None
        )
        with httpx.Client(timeout=60) as http:
            receipt = acquire_surfaces(
                LotPaths(lot), HrdemClient(http), output, vertical_accuracy=figure
            )
    except _STEP_ERRORS as error:
        typer.echo(f"surfaces failed: {error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(f"{receipt.project} • {receipt.paired_cells} paired cells • {output}")


@app.command()
@coordinated
def clip(
    lot: LotOpt = Path("."),
    buffer: Annotated[float | None, typer.Option(help="Buffer around the parcel, m.")] = None,
) -> None:
    """Mosaic, reproject, enforce one vertical datum, clip to parcel + buffer."""
    paths = LotPaths(lot)
    try:
        if buffer is not None:
            cfg = ProjectConfig.load(paths.project_yaml)
            cfg.dem.buffer_m = buffer
            cfg.save(paths.project_yaml)
        result = clip_step(paths)
    except _STEP_ERRORS as e:
        typer.echo(f"clip failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    typer.echo(f"DEM: {result['dem']}" + (" (up to date)" if result["skipped"] else ""))


@app.command()
@coordinated
def ground_qa(
    surfaces: Annotated[
        Path, typer.Option(help="Federal observation bundle written by `slopepack surfaces`.")
    ],
    lot: LotOpt = Path("."),
) -> None:
    """Measure the federal DTM against the accepted City ground on bare ground only."""
    try:
        run = ground_qa_step(LotPaths(lot), surfaces)
    except _STEP_ERRORS as error:
        typer.echo(f"ground-qa failed: {error}", err=True)
        raise typer.Exit(code=1) from error
    result = run.result
    if result.status != "measured":
        typer.echo(f"ground-qa unknown: {result.reason} (work/ground_qa.json)", err=True)
        raise typer.Exit(code=1)
    typer.echo(
        f"ground-qa: offset {result.offset_m:+.3f} m (federal minus City), spread "
        f"{result.spread_m:.3f} m, {result.n_cells} cells; uncertainty of the offset not derived"
        + (" (up to date)" if run.skipped else "")
        + " (work/ground_qa.json)"
    )


@app.command()
@coordinated
def fuse(
    scan: Annotated[Path, typer.Option(help="Metric local scan file.")],
    metadata: Annotated[Path, typer.Option(help="Scan frame, provenance and confirmed controls.")],
    lot: LotOpt = Path("."),
    initial: Annotated[Path | None, typer.Option(help="Manual alignment seed JSON.")] = None,
    gps: Annotated[str | None, typer.Option(help="Rough WGS 84 latitude,longitude.")] = None,
    ground_scan: Annotated[Path | None, typer.Option(help="Confirmed bare-ground returns.")] = None,
    checkpoints: Annotated[
        Path | None, typer.Option(help="Independent absolute checkpoints.")
    ] = None,
) -> None:
    """Register a metric scan with x, y, z and heading and merge supported ground."""
    try:
        report = fuse_step(
            LotPaths(lot),
            scan,
            metadata,
            initial=initial,
            gps=gps,
            ground_path=ground_scan,
            checkpoints=checkpoints,
        )
    except _STEP_ERRORS as e:
        typer.echo(f"fuse failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    if report["status"] != "pass":
        typer.echo(f"fuse unknown: {report['reason']} (work/scan_fit.json)", err=True)
        raise typer.Exit(code=1)
    typer.echo("fuse: work/scan_fit.json and work/dem_fused.tif")


@app.command()
@coordinated
def derive(
    lot: LotOpt = Path("."),
    interval: Annotated[
        str, typer.Option(help="Contour interval in metres, or 'auto' (2 x sigma rule).")
    ] = "auto",
    fused: Annotated[bool, typer.Option(help="Use the accepted fused DEM.")] = False,
) -> None:
    """Contours, slope, aspect, spot elevations."""
    try:
        every = None if interval == "auto" else float(interval)
        result = derive_step(LotPaths(lot), interval=every, fused=fused)
    except (*_STEP_ERRORS, GdalError) as e:
        typer.echo(f"derive failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    for note in result["notes"]:
        typer.echo(f"note: {note}")
    typer.echo("terrain: work/terrain.gpkg" + (" (up to date)" if result["skipped"] else ""))


@app.command()
@coordinated
def check(
    lot: LotOpt = Path("."),
    options: Annotated[
        Path | None, typer.Option(help="options.gpkg (default: in the lot).")
    ] = None,
    rules: Annotated[Path | None, typer.Option(help="Rule pack (default: project.yaml).")] = None,
    fused: Annotated[bool, typer.Option(help="Use the accepted fused DEM.")] = False,
) -> None:
    """Run the rule pack on each option and write work/checks.json."""
    try:
        result = check_step(LotPaths(lot), options_path=options, rules_path=rules, fused=fused)
    except (*_STEP_ERRORS, OptionsError, RulesError) as e:
        typer.echo(f"check failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    for note in result["notes"]:
        typer.echo(f"note: {note}")
    typer.echo("checks: work/checks.json" + (" (up to date)" if result["skipped"] else ""))


@app.command()
@coordinated
def package(
    lot: LotOpt = Path("."),
    viewer_html: Annotated[
        Path | None,
        typer.Option("--viewer", help="Built viewer index.html (default: viewer/dist)."),
    ] = None,
    no_pdf: Annotated[bool, typer.Option("--no-pdf", help="Skip the one-page PDF.")] = False,
    no_scan_mesh: Annotated[
        bool, typer.Option("--no-scan-mesh", help="Skip the scan mesh (not built yet).")
    ] = False,
    fused: Annotated[bool, typer.Option(help="Use the accepted fused DEM.")] = False,
    alignment_scan: Annotated[
        Path | None, typer.Option(help="Scan for manual point alignment.")
    ] = None,
    alignment_metadata: Annotated[
        Path | None, typer.Option(help="Metadata for the alignment scan.")
    ] = None,
    observations: Annotated[
        Path | None, typer.Option(help="Verified paired surface bundle.")
    ] = None,
    rules: Annotated[
        Path | None, typer.Option(help="Rule file used for the manual checks.")
    ] = None,
) -> None:
    """Build the viewer, site DXF and PDF from the prepared lot."""
    viewer = viewer_html or (VIEWER_HTML if VIEWER_HTML.exists() else None)
    try:
        result = package_step(
            LotPaths(lot),
            viewer_html=viewer,
            no_pdf=no_pdf,
            fused=fused,
            observations=observations,
            rules=rules,
            alignment_scan=alignment_scan,
            alignment_metadata=alignment_metadata,
        )
    except (*_STEP_ERRORS, GdalError) as e:
        typer.echo(f"package failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    for note in result["notes"]:
        typer.echo(f"note: {note}")
    typer.echo("pack: pack/" + (" (up to date)" if result["skipped"] else ""))


@app.command()
def scan_workspace(
    output: Annotated[Path, typer.Option(help="New standalone HTML page.")],
    lot: LotOpt = Path("."),
) -> None:
    """[experimental] Open a local PLY on a coordinate-aware site pack and place it visually."""
    try:
        write_scan_workspace(LotPaths(lot).pack, VIEWER_HTML, output)
    except _STEP_ERRORS as error:
        typer.echo(f"scan workspace failed: {error}", err=True)
        raise typer.Exit(code=1) from error
    typer.echo(output)


@app.command()
def scene(
    output: Annotated[Path, typer.Option(help="New directory for the portable bundle.")],
    lot: LotOpt = Path("."),
    option: Annotated[str | None, typer.Option(help="Checked manual option A, B, or C.")] = None,
    idea: Annotated[str | None, typer.Option(help="Explore idea: deck, garden, or hybrid.")] = None,
    deck_depth: Annotated[
        float | None, typer.Option(help="Effective deck depth in metres.")
    ] = None,
    cameras: Annotated[Path | None, typer.Option(help="Optional JSON array of cameras.")] = None,
    rules: Annotated[Path | None, typer.Option(help="Rules used by the manual check.")] = None,
    fused: Annotated[bool, typer.Option(help="Use the accepted fused DEM.")] = False,
    observations: Annotated[
        Path | None, typer.Option(help="Verified paired surface bundle.")
    ] = None,
    include_field: Annotated[
        bool, typer.Option(help="Include local field observations in this export.")
    ] = False,
    include_identity: Annotated[
        bool, typer.Option(help="Include the local project object identity mapping.")
    ] = False,
) -> None:
    """[experimental] Export an offline scene manifest and GLB from an accepted lot."""
    try:
        path = compile_scene(
            LotPaths(lot),
            output,
            option=option,
            idea=idea,
            deck_depth=deck_depth,
            cameras=cameras,
            rules=rules,
            fused=fused,
            observations=observations,
            include_field=include_field,
            include_identity=include_identity,
        )
    except _STEP_ERRORS as e:
        typer.echo(f"scene failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    typer.echo(str(path))


@app.command()
@coordinated
def qa(
    lot: LotOpt = Path("."),
    checkpoints: Annotated[Path | None, typer.Option(help="Measured checkpoints CSV.")] = None,
    against: Annotated[Path | None, typer.Option(help="Reference CSV or GeoTIFF.")] = None,
    against_datum: Annotated[
        str | None, typer.Option(help="Declared GeoTIFF vertical datum.")
    ] = None,
    surface: Annotated[
        Path | None, typer.Option(help="Tested raster (default work/dem.tif).")
    ] = None,
    anchors: Annotated[
        Path | None, typer.Option(help="Projected reference anchors for relative tapes.")
    ] = None,
    record_sigma: Annotated[
        list[str] | None, typer.Option(help="Record checkpoint RMSE for a class in project.json.")
    ] = None,
) -> None:
    """Compare a surface with checkpoints or a second DEM."""
    if (checkpoints is None) == (against is None):
        typer.echo("qa needs exactly one of --checkpoints and --against", err=True)
        raise typer.Exit(code=2)
    reference = checkpoints or against
    if checkpoints is not None and checkpoints.suffix.lower() != ".csv":
        typer.echo("--checkpoints requires a CSV", err=True)
        raise typer.Exit(code=2)
    try:
        report = qa_step(
            LotPaths(lot),
            reference,
            datum=against_datum,
            target=surface,
            anchors=anchors,
            save_classes=tuple(record_sigma or ()),
        )
    except _STEP_ERRORS as e:
        typer.echo(f"qa failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    for name, verdict in report["classes"].items():
        reason = f" ({verdict['reason']})" if verdict["reason"] else ""
        typer.echo(f"{name}: {verdict['status']}{reason}")
    typer.echo("qa: work/qa.json")


IMPLEMENTED = list(Step)


@app.command()
@coordinated
def run(
    lot: LotOpt = Path("."),
    until: Step = Step.package,
    no_pdf: Annotated[bool, typer.Option("--no-pdf", help="Skip the one-page PDF.")] = False,
    scan: Annotated[Path | None, typer.Option(help="Metric local scan file.")] = None,
    metadata: Annotated[
        Path | None, typer.Option(help="Scan frame, provenance and controls.")
    ] = None,
    initial: Annotated[Path | None, typer.Option(help="Manual alignment seed JSON.")] = None,
    gps: Annotated[str | None, typer.Option(help="Rough WGS 84 latitude,longitude.")] = None,
    ground_scan: Annotated[Path | None, typer.Option(help="Confirmed bare-ground returns.")] = None,
    checkpoints: Annotated[
        Path | None, typer.Option(help="Independent absolute checkpoints.")
    ] = None,
) -> None:
    """Run every step in order, stopping after --until."""
    order = list(Step)
    # `fuse` needs a phone scan (M4) and `check` needs terrace options (M2): without them
    # `run` skips those steps. With an options file present, check must not be silently skipped.
    if (scan is None) != (metadata is None):
        typer.echo("run: provide --scan and --metadata together", err=True)
        raise typer.Exit(code=2)
    if scan is None and (until is Step.fuse or any((initial, gps, ground_scan, checkpoints))):
        typer.echo("run: scan options need --scan and --metadata", err=True)
        raise typer.Exit(code=2)
    todo = [s for s in order[: order.index(until) + 1] if s is not Step.fuse or scan is not None]
    options = lot / "options.gpkg"
    todo = [s for s in todo if s is not Step.check or options.exists()]
    missing = [s.value for s in todo if s not in IMPLEMENTED]
    if missing:
        typer.echo(f"run: not implemented yet: {', '.join(missing)}", err=True)
        raise typer.Exit(code=1)
    if until is Step.package and not VIEWER_HTML.is_file():
        typer.echo("run: viewer isn't built. Run npm run build in viewer/.", err=True)
        raise typer.Exit(code=1)
    if Step.check in order[: order.index(until) + 1] and Step.check not in todo:
        typer.echo("== check (skipped: no options.gpkg in the lot folder)")
    for step in todo:
        typer.echo(f"== {step.value}")
        if step is Step.resolve:
            resolve(lot=lot, parcel_id=None)
        elif step is Step.dem:
            dem(lot=lot, source=None, check=False, project=None, file=None, vertical_datum=None)
        elif step is Step.clip:
            clip(lot=lot, buffer=None)
        elif step is Step.fuse:
            fuse(
                scan,
                metadata,
                lot=lot,
                initial=initial,
                gps=gps,
                ground_scan=ground_scan,
                checkpoints=checkpoints,
            )
        elif step is Step.derive:
            derive(lot=lot, interval="auto", fused=scan is not None)
        elif step is Step.check:
            check(lot=lot, options=None, rules=None, fused=scan is not None)
        else:
            package(
                lot=lot,
                viewer_html=None,
                no_pdf=no_pdf,
                no_scan_mesh=False,
                fused=scan is not None,
                alignment_scan=scan,
                alignment_metadata=metadata,
            )


@app.command()
def studio(
    root: Annotated[Path, typer.Option(help="Local project library location.")] = Path("lots"),
    port: Annotated[int, typer.Option(min=0, max=65535)] = 8765,
    open_browser: Annotated[bool, typer.Option("--open/--no-open")] = True,
) -> None:
    """Open the local browser Studio."""
    from slopepack.studio.core import StudioError
    from slopepack.studio.server import launch

    try:
        launch(root, port, open_browser)
    except (StudioError, OSError) as err:
        typer.echo(f"Studio could not start: {err}", err=True)
        raise typer.Exit(code=1) from err
