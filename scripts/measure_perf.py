"""T12 measurement harness: pipeline time, pack size, first render, orbit FPS, input latency.

Usage: uv run python scripts/measure_perf.py --lot lots/<lot> --out lots/<lot>/work/perf/<run>.json

The lot is never modified. Pipeline steps run on a private scratch copy (cold, then warm), so the
lot's own project.lock and pack stay as they were. The report holds a short hash of the lot
folder name, never the name, an address or a path. Budget verdicts follow docs/SPEC.md section 8 and
docs/STUDIO_V0.md section 12: a budget that depends on hardware is `unknown` unless the host is
representative (not CI, not an emulated phone, not headless, not software WebGL). See
docs/PERFORMANCE_RUNBOOK.md.
"""

import argparse
import functools
import hashlib
import http.server
import json
import math
import os
import platform
import re
import secrets
import shutil
import socket
import ssl
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote

from playwright.sync_api import Browser, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pyproj.exceptions import ProjError
from rasterio.errors import RasterioError

from slopepack.cli import VIEWER_HTML
from slopepack.gdalcli import GdalError
from slopepack.geodesy import DatumMismatchError
from slopepack.grids import GridError
from slopepack.project import Lock, LotPaths, ProjectConfig
from slopepack.steps.check import check as check_step
from slopepack.steps.clip import clip as clip_step
from slopepack.steps.derive import derive as derive_step
from slopepack.steps.package import package as package_step

SCHEMA_VERSION = "1"
Status = Literal["pass", "fail", "unknown"]
DeviceClass = Literal["laptop", "phone"]
PackProfile = Literal["without_scan", "with_scan"]

# Steps that need the network (or a scan) and are never timed here.
NOT_TIMED = ("resolve", "dem", "fuse")
# Errors a pipeline step can raise (FileNotFoundError is an OSError, KeyError a LookupError).
_STEP_ERRORS = (
    ValueError,
    OSError,
    LookupError,
    RasterioError,
    ProjError,
    GdalError,
    GridError,
    DatumMismatchError,
)
_SOFTWARE_GL = ("swiftshader", "llvmpipe", "softpipe", "software", "basic render")
_CI_VARIABLES = ("CI", "GITHUB_ACTIONS")
# Studio authoring latency has no approved budget yet (STUDIO_V0 section 12). This one is
# proposed, and every verdict that uses it is marked provisional.
PROPOSED_LATENCY_P95_MS = 100.0
# An orbit run is a valid FPS sample only when the viewer drew at least this share of the frames
# the page counted. Below it the drag did not drive rendering (see docs/adr/0019).
MIN_DRAWN_SHARE = 0.9
# Sustained FPS passes at this share of the target, so a 60 Hz panel that shows 59.9 fps is not
# a false fail (docs/adr/0019).
FPS_TOLERANCE = 0.95
DATASET_ID_LENGTH = 12
_PHONE_VIEWPORT = {"width": 412, "height": 915}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HostInfo(Strict):
    platform: str
    machine: str
    python: str
    cpu_count: int | None
    ci: bool


class BrowserInfo(Strict):
    name: str
    version: str
    headless: bool
    webgl_renderer: str | None
    software_rendering: bool
    emulation: Literal["phone"] | None


class HostAssessment(Strict):
    """Why a result may not stand for real hardware. Empty lists mean representative."""

    pipeline_reasons: list[str]
    render_reasons: list[str]


class StepTiming(Strict):
    step: str
    seconds: float = Field(ge=0)
    skipped: bool


class PipelineResult(Strict):
    cold: list[StepTiming]
    warm: list[StepTiming]
    cold_total_s: float | None
    warm_total_s: float | None
    not_timed: list[str]
    error: str | None


class PackResult(Strict):
    bytes_total: int | None
    files: dict[str, int]
    profile: PackProfile


class Latency(Strict):
    samples: int
    p50_ms: float
    p95_ms: float
    max_ms: float


class OrbitResult(Strict):
    duration_s: float
    frames: int
    drawn_frames: int  # frames the viewer actually drew (WebGL clear calls), not rAF ticks
    fps: float  # drawn frames per second of the run
    frame_ms_p95: float
    render_ms_mean: float | None  # viewer benchmark(): forced-complete render, GPU included
    valid: bool  # false when far fewer frames were drawn than the page counted


class RenderResult(Strict):
    first_render_ms_cold: float | None
    first_render_ms_warm: float | None
    orbit: OrbitResult | None
    input_latency: dict[str, Latency]
    reason: str | None


class StudioResult(Strict):
    status: Literal["measured", "unknown"]
    reason: str | None
    plan_drawing: Latency | None = None


class BudgetResult(Strict):
    id: str
    label: str
    unit: str
    device_class: DeviceClass
    direction: Literal["max", "min"]
    limit: float
    measured: float | None
    status: Status
    reason: str
    pass_threshold: float  # the value that passes: the limit, or the limit with tolerance
    provisional: bool


class PerfReport(Strict):
    schema_version: str
    dataset_id: str
    timestamp_utc: str
    host: HostInfo
    browser: BrowserInfo
    assessment: HostAssessment
    pipeline: PipelineResult
    pack: PackResult
    render: RenderResult
    studio: StudioResult
    budgets: list[BudgetResult]


class Measured(Strict):
    """The numbers the budget logic reads."""

    pack_bytes: int | None = None
    pack_profile: PackProfile = "without_scan"
    pack_lower_bound_reasons: list[str] = Field(default_factory=list)  # a pass cannot stand
    orbit_invalid_reason: str | None = None
    pipeline_seconds: float | None = None
    pipeline_steps_complete: bool = False
    first_render_s: float | None = None
    orbit_fps: float | None = None
    latency_p95_ms: dict[str, float] = Field(default_factory=dict)


# ---- statistics and budget logic ------------------------------------------------------------


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile: the smallest value with at least pct % of samples at or below."""
    if not values:
        raise ValueError("no samples")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def assess_host(
    *, webgl_renderer: str | None, emulated: bool, headless: bool = False
) -> HostAssessment:
    """Decide whether this host can support a hardware budget verdict."""
    ci = [name for name in _CI_VARIABLES if os.environ.get(name)]
    pipeline = [f"CI environment ({ci[0]} is set)"] if ci else []
    render = list(pipeline)
    if headless:
        render.append("headless browser (may render without the real display path; use --headed)")
    if emulated:
        render.append("emulated phone: a desktop browser pretending to be a phone")
    if webgl_renderer is None:
        render.append("WebGL renderer unknown, so software rendering cannot be ruled out")
    elif any(tag in webgl_renderer.lower() for tag in _SOFTWARE_GL):
        render.append(f"software WebGL renderer ({webgl_renderer})")
    return HostAssessment(pipeline_reasons=pipeline, render_reasons=render)


_LATENCY_KEYS = (
    ("orbit", "Orbit"),
    ("pan", "Pan"),
    ("studio_plan", "Studio plan drawing"),
)


def _limits(device: DeviceClass, profile: PackProfile) -> dict[str, tuple[float, str]]:
    """Every budget's limit and unit. Looked up by id with no default."""
    scan = profile == "with_scan"
    laptop = device == "laptop"
    limits = {
        "pack_size": (15_000_000.0 if scan else 2_000_000.0, "bytes"),
        "pipeline_time": (600.0 if scan else 120.0, "s"),
        "first_render": ((3.0 if scan else 2.0) if laptop else (5.0 if scan else 3.0), "s"),
        "orbit_fps": (60.0 if laptop else 30.0, "fps"),
    }
    for key, _ in _LATENCY_KEYS:
        limits[f"latency_{key}"] = (PROPOSED_LATENCY_P95_MS, "ms")
    return limits


def _verdict(
    *, direction: str, limit: float, value: float | None, blockers: list[str], missing: str
) -> tuple[Status, str]:
    """`limit` is the value that passes (tolerance already applied)."""
    if value is None:
        return "unknown", f"not measured: {missing}"
    if blockers:
        return "unknown", "not representative hardware: " + "; ".join(blockers)
    ok = value <= limit if direction == "max" else value >= limit
    return ("pass" if ok else "fail"), "measured on representative hardware"


def evaluate_budgets(m: Measured, host: HostAssessment, device: DeviceClass) -> list[BudgetResult]:
    """One verdict per budget. `unknown` whenever the data cannot support pass or fail."""
    limits = _limits(device, m.pack_profile)
    out: list[BudgetResult] = []

    def add(
        budget_id: str, label: str, direction: Literal["max", "min"], value: float | None,
        status: Status, reason: str, threshold: float | None = None, provisional: bool = False,
    ) -> None:  # fmt: skip
        limit, unit = limits[budget_id]
        out.append(
            BudgetResult(
                id=budget_id, label=label, unit=unit, device_class=device, direction=direction,
                limit=limit, measured=value, status=status, reason=reason,
                pass_threshold=limit if threshold is None else threshold, provisional=provisional,
            )
        )  # fmt: skip

    # Bytes do not depend on the host. A size over the limit fails anywhere. A size under it
    # passes only if nothing the pack should hold is missing (a missing part is a lower bound).
    limit = limits["pack_size"][0]
    status, reason = _verdict(
        direction="max", limit=limit, value=m.pack_bytes, blockers=[],
        missing="no pack was written",
    )  # fmt: skip
    if status == "pass" and m.pack_lower_bound_reasons:
        status = "unknown"
        reason = "size is only a lower bound: " + "; ".join(m.pack_lower_bound_reasons)
    add("pack_size", "Pack size", "max", m.pack_bytes, status, reason)

    # A subset of steps is a lower bound: it can show a fail but never a pass.
    limit = limits["pipeline_time"][0]
    status, reason = _verdict(
        direction="max", limit=limit, value=m.pipeline_seconds, blockers=host.pipeline_reasons,
        missing="no pipeline step ran",
    )  # fmt: skip
    if status == "pass" and not m.pipeline_steps_complete:
        status = "unknown"
        reason = "network steps (resolve, dem) are not timed here, so this is only a lower bound"
    add("pipeline_time", "slopepack run time", "max", m.pipeline_seconds, status, reason)

    limit = limits["first_render"][0]
    status, reason = _verdict(
        direction="max", limit=limit, value=m.first_render_s,
        blockers=host.render_reasons, missing="the built pack was not rendered",
    )  # fmt: skip
    add("first_render", "First render", "max", m.first_render_s, status, reason)

    limit = limits["orbit_fps"][0]
    threshold = FPS_TOLERANCE * limit
    fps = None if m.orbit_invalid_reason else m.orbit_fps
    status, reason = _verdict(
        direction="min", limit=threshold, value=fps, blockers=host.render_reasons,
        missing=m.orbit_invalid_reason or "the orbit run did not complete",
    )  # fmt: skip
    add("orbit_fps", "Orbit frame rate", "min", fps, status, reason, threshold=threshold)

    for key, label in _LATENCY_KEYS:
        budget_id = f"latency_{key}"
        latency = m.latency_p95_ms.get(key)
        status, reason = _verdict(
            direction="max", limit=limits[budget_id][0], value=latency,
            blockers=host.render_reasons, missing=f"no {key} input events were measured",
        )  # fmt: skip
        if status != "unknown":
            reason += " (provisional: proposed budget, not approved, not certified)"
        add(budget_id, f"{label} p95 input-to-frame latency", "max", latency, status, reason,
            provisional=True)  # fmt: skip
    return out


# ---- redaction ------------------------------------------------------------------------------

_PATH = re.compile(r"(?<![\w:>])(?:[A-Za-z]:)?(?:/[^\s'\"<>:,;()\[\]{}]+){2,}")
_INPUT_VALUE = re.compile(r"input_value=.*?(?=, input_type|\]|$)", re.DOTALL)


def redact_text(text: str, terms: Sequence[str]) -> str:
    """Remove paths, pydantic inputs and any private term (the address, folder prefixes).

    `terms` are replaced first and longest first, so a lot path becomes <lot> and not <path>.
    """
    for term in sorted((t for t in terms if t), key=len, reverse=True):
        text = text.replace(term, "<lot>" if "/" in term else "<private>")
    text = _INPUT_VALUE.sub("input_value=<redacted>", text)
    return _PATH.sub("<path>", text)


# ---- pipeline -------------------------------------------------------------------------------


def dataset_id(lot: LotPaths) -> str:
    """A short hash of the lot folder name. The name itself can be an address or a client."""
    return hashlib.sha256(lot.root.name.encode()).hexdigest()[:DATASET_ID_LENGTH]


def _scratch_copy(lot: LotPaths, dest: Path) -> LotPaths:
    """Copy the lot's inputs (not outputs, not project.lock) to a private folder."""
    dest.mkdir()
    skip = {"work", "pack", "project.lock", ".studio"}
    for item in lot.root.iterdir():
        if item.name in skip or item.is_symlink():
            continue
        if item.is_dir():
            shutil.copytree(item, dest / item.name, symlinks=False)
        else:
            shutil.copy2(item, dest / item.name)
    (dest / "work").mkdir()
    for name in ("site.json", "dem_sources.json"):  # outputs of the network steps: inputs here
        if (lot.work / name).is_file():
            shutil.copy2(lot.work / name, dest / "work" / name)
    if (lot.work / "qa_evidence").is_dir():  # archived QA evidence that project.json cites
        shutil.copytree(lot.work / "qa_evidence", dest / "work" / "qa_evidence", symlinks=False)
    scratch = LotPaths(dest)
    scratch.ensure()
    return scratch


def _step_runners(lot: LotPaths, *, no_pdf: bool) -> list[tuple[str, Callable[[], dict[str, Any]]]]:
    html = VIEWER_HTML if VIEWER_HTML.is_file() else None
    runners: list[tuple[str, Callable[[], dict[str, Any]]]] = [
        ("clip", lambda: clip_step(lot)),
        ("derive", lambda: derive_step(lot)),
    ]
    if (lot.root / "options.gpkg").is_file():
        runners.append(("check", lambda: check_step(lot)))
    runners.append(("package", lambda: package_step(lot, html, no_pdf=no_pdf)))
    return runners


def _run_steps(
    runners: list[tuple[str, Callable[[], dict[str, Any]]]],
) -> list[StepTiming]:
    timings: list[StepTiming] = []
    for name, run in runners:
        start = time.perf_counter()
        result = run()
        timings.append(
            StepTiming(
                step=name,
                seconds=round(time.perf_counter() - start, 4),
                skipped=bool(result.get("skipped", False)),
            )
        )
    return timings


def run_pipeline(scratch: LotPaths, *, no_pdf: bool) -> PipelineResult:
    """Cold run (no lock, no outputs), then a warm run that must hit project.lock skips."""
    runners = _step_runners(scratch, no_pdf=no_pdf)
    cold: list[StepTiming] = []
    warm: list[StepTiming] = []
    error: str | None = None
    try:
        cold = _run_steps(runners)
        warm = _run_steps(runners)
    except _STEP_ERRORS as err:
        error = f"{type(err).__name__}: {err}"
    return PipelineResult(
        cold=cold,
        warm=warm,
        cold_total_s=round(sum(s.seconds for s in cold), 4) if cold else None,
        warm_total_s=round(sum(s.seconds for s in warm), 4) if warm else None,
        not_timed=list(NOT_TIMED),
        error=error,
    )


def measure_pack(pack_dir: Path) -> PackResult:
    """Every file the package step left in pack/, in bytes."""
    files = {
        str(p.relative_to(pack_dir)): p.stat().st_size
        for p in sorted(pack_dir.rglob("*"))
        if p.is_file()
    }
    scan = any(name.endswith(".glb") for name in files)
    if not scan and (pack_dir / "pack.json").is_file():
        scan = '"alignment_scan"' in (pack_dir / "pack.json").read_text(encoding="utf-8")
    return PackResult(
        bytes_total=sum(files.values()) if files else None,
        files=files,
        profile="with_scan" if scan else "without_scan",
    )


# ---- browser --------------------------------------------------------------------------------

_COLLECT_JS = """() => {
  const s = window.__perf = { lat: [], intervals: [], last: null, running: true, drawn: 0 };
  window.__glDirty = false;
  const onMove = (e) => {
    const t0 = e.timeStamp;
    requestAnimationFrame(() => requestAnimationFrame(() => s.lat.push(performance.now() - t0)));
  };
  for (const type of ['pointermove', 'pointerdown'])
    document.addEventListener(type, onMove, { capture: true, passive: true });
  const loop = (t) => {
    if (!s.running) return;
    if (s.last !== null) s.intervals.push(t - s.last);
    if (window.__glDirty) { s.drawn++; window.__glDirty = false; }
    s.last = t;
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
  s.stop = () => {
    s.running = false;
    for (const type of ['pointermove', 'pointerdown'])
      document.removeEventListener(type, onMove, { capture: true });
  };
}"""
# Marks every WebGL clear(), so a frame the viewer really drew can be told from an idle rAF tick.
_GL_HOOK_JS = """() => {
  for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!C) continue;
    const clear = C.prototype.clear;
    C.prototype.clear = function (...args) {
      window.__glDirty = true;
      return clear.apply(this, args);
    };
  }
}"""
_WEBGL_JS = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  if (!gl) return null;
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
}"""


def _latency(samples: Sequence[float]) -> Latency | None:
    if not samples:
        return None
    return Latency(
        samples=len(samples),
        p50_ms=round(percentile(samples, 50), 2),
        p95_ms=round(percentile(samples, 95), 2),
        max_ms=round(max(samples), 2),
    )


def _drive(page: Page, centre: tuple[float, float], seconds: float) -> dict[str, Any]:
    """Drag in a circle for `seconds` while the page counts frames and input latency."""
    page.evaluate(_COLLECT_JS)
    radius = 0.15 * min(centre)
    page.mouse.move(*centre)
    page.mouse.down()
    start = time.perf_counter()
    while (elapsed := time.perf_counter() - start) < seconds:
        angle = elapsed * math.tau / 2.0
        page.mouse.move(centre[0] + radius * math.cos(angle), centre[1] + radius * math.sin(angle))
    page.mouse.up()
    page.wait_for_timeout(150)  # let the last double-rAF callbacks land
    data = page.evaluate("() => { window.__perf.stop(); return window.__perf; }")
    data["elapsed_s"] = time.perf_counter() - start
    return data


def _canvas_centre(page: Page) -> tuple[float, float]:
    box = page.locator("canvas").first.bounding_box()
    if box is None:
        raise ValueError("the viewer canvas has no size")
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def _wait_ready(page: Page, timeout_ms: float = 30_000) -> None:
    page.wait_for_function("window.__slopepack && window.__slopepack.ready", timeout=timeout_ms)


def measure_render(
    browser: Browser, index_html: Path, *, orbit_seconds: float, phone: bool
) -> tuple[RenderResult, float | None]:
    """First render (cold and warm load), orbit FPS and p95 input latency of the built pack."""
    kwargs: dict[str, Any] = {}
    if phone:
        kwargs = {"viewport": _PHONE_VIEWPORT, "is_mobile": True, "has_touch": True,
                  "device_scale_factor": 2.625}  # fmt: skip
    context = browser.new_context(**kwargs)
    context.add_init_script(f"({_GL_HOOK_JS})()")
    page = context.new_page()
    url = index_html.as_uri()
    page.goto(url)
    _wait_ready(page)
    cold = page.evaluate("window.__slopepack.firstRenderMs")
    page.reload()
    _wait_ready(page)
    warm = page.evaluate("window.__slopepack.firstRenderMs")

    page.evaluate("window.__slopepack.setTab('3d')")
    orbit = _drive(page, _canvas_centre(page), orbit_seconds)
    intervals = orbit["intervals"]
    orbit_result: OrbitResult | None = None
    if intervals:
        total_s = sum(intervals) / 1000
        drawn = int(orbit["drawn"])
        bench = page.evaluate("window.__slopepack.benchmark(20)")
        orbit_result = OrbitResult(
            duration_s=round(orbit["elapsed_s"], 3),
            frames=len(intervals) + 1,
            drawn_frames=drawn,
            fps=round(drawn / total_s, 2),
            frame_ms_p95=round(percentile(intervals, 95), 2),
            render_ms_mean=round(float(bench), 3) if bench else None,
            valid=drawn >= MIN_DRAWN_SHARE * len(intervals),
        )
    latency = {}
    if (lat := _latency(orbit["lat"])) is not None:
        latency["orbit"] = lat
    page.evaluate("window.__slopepack.setTab('plan')")
    pan = _drive(page, _canvas_centre(page), min(orbit_seconds, 3.0))
    if (lat := _latency(pan["lat"])) is not None:
        latency["pan"] = lat
    renderer = page.evaluate(_WEBGL_JS)
    context.close()
    result = RenderResult(
        first_render_ms_cold=round(float(cold), 2),
        first_render_ms_warm=round(float(warm), 2),
        orbit=orbit_result,
        input_latency=latency,
        reason=None,
    )
    return result, renderer


def measure_studio(browser: Browser, scratch: LotPaths, *, phone: bool) -> StudioResult:
    """Plan-view clicks and section drawing in Studio, served from a private scratch library."""
    from slopepack.studio.server import DIST, make_server

    if not (DIST / "studio.html").is_file():
        return StudioResult(status="unknown", reason="Studio is not built (npm run build)")
    try:
        server = make_server(scratch.root.parent)
    except OSError as err:
        return StudioResult(status="unknown", reason=f"Studio server could not start: {err}")
    with server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            return _studio_plan_latency(browser, server.origin, server.session, scratch, phone)
        finally:
            server.shutdown()
            thread.join()


def _studio_plan_latency(
    browser: Browser, origin: str, session: str, scratch: LotPaths, phone: bool
) -> StudioResult:
    kwargs: dict[str, Any] = {"viewport": _PHONE_VIEWPORT} if phone else {"viewport": {
        "width": 1440, "height": 900}}  # fmt: skip
    context = browser.new_context(**kwargs)
    page = context.new_page()
    page.set_default_timeout(15_000)
    try:
        page.goto(f"{origin}/#session={quote(session)}")
        page.get_by_role("button", name="Open").first.click()
        page.get_by_role("button", name="Plan", exact=True).click()
        plan = page.locator(".plan-map")
        plan.wait_for(state="visible")
        box = plan.bounding_box()
        if box is None:
            return StudioResult(status="unknown", reason="the Studio plan view has no size")

        def at(fx: float, fy: float) -> tuple[float, float]:
            return box["x"] + box["width"] * fx, box["y"] + box["height"] * fy

        page.evaluate(_COLLECT_JS)
        for i in range(30):  # point inspector clicks
            page.mouse.click(*at(0.3 + 0.4 * (i % 5) / 4, 0.3 + 0.4 * (i // 5) / 5))
            page.wait_for_timeout(30)
        for i in range(10):  # section drawing: arm the tool, then two plan clicks
            page.get_by_role("button", name="Draw section").click()
            page.mouse.click(*at(0.25 + 0.02 * i, 0.4))
            page.mouse.click(*at(0.7, 0.6 - 0.02 * i))
            page.wait_for_timeout(30)
        page.wait_for_timeout(150)
        samples = page.evaluate("() => { window.__perf.stop(); return window.__perf.lat; }")
    except PlaywrightError as err:
        return StudioResult(
            status="unknown", reason=f"Studio plan view could not be driven: {err.message[:200]}"
        )
    finally:
        context.close()
    latency = _latency(samples)
    if latency is None:
        return StudioResult(status="unknown", reason="no Studio plan input events were measured")
    return StudioResult(status="measured", reason=None, plan_drawing=latency)


# ---- main -----------------------------------------------------------------------------------


def _host_info() -> HostInfo:
    return HostInfo(
        platform=platform.platform(),
        machine=platform.machine(),
        python=platform.python_version(),
        cpu_count=os.cpu_count(),
        ci=any(os.environ.get(name) for name in _CI_VARIABLES),
    )


# ---- the M0-05 bake-off page ----------------------------------------------------------------

BAKEOFF_DIST = Path(__file__).resolve().parents[1] / "viewer" / "bakeoff-dist"
Requested = Literal["webgpu", "webgl"]
_MAX_RESULT_BYTES = 100_000
MIN_BAKEOFF_FRAMES = 30
_PHONE_UA = re.compile(r"iPhone|iPad|Android|Mobile", re.I)


class BakeoffMeasured(Strict):
    """What the bake-off page recorded about itself (viewer/src/yard/bakeoff/main.ts)."""

    backend: Literal["webgpu", "webgl2"]
    seconds: float
    frames: int
    fps: float
    frame_ms_p50: float
    frame_ms_p95: float
    draw_calls: int
    triangles: int
    geometries: int
    textures: int
    heap_mb: float | None
    estimated_gpu_mb: float | None = Field(
        default=None,
        description="An estimate from buffer sizes, not a reading of device memory.",
    )
    gpu: str | None
    user_agent: str
    device_pixel_ratio: float
    viewport: list[int]
    scene: dict[str, Any]
    secure_context: bool | None = None
    pixel_ratio: float | None = None
    drawing_buffer: list[int] | None = None
    max_touch_points: int | None = None
    webdriver: bool | None = None


class BakeoffReport(Strict):
    schema_version: str
    timestamp_utc: str
    requested: Requested
    device_class: DeviceClass
    assessment: HostAssessment
    measured: BakeoffMeasured
    budgets: list[BudgetResult]


def bakeoff_report(
    raw: dict[str, Any],
    *,
    device: DeviceClass,
    headless: bool,
    real_device: bool,
    expect_grass: str | None = None,
) -> BakeoffReport:
    """Turn the page's own numbers into a verdict. Hardware budgets stay `unknown` off real GPUs.

    `expect_grass` is what the run asked for (`--grass`): a page that did not draw it (an old
    build ignores the option) is refused, never reported as a pass for the wrong scene.
    """
    if expect_grass is not None and raw.get("scene", {}).get("grass") != expect_grass:
        raise ValueError(
            f"the page did not draw the asked-for grass ({expect_grass!r}); rebuild the viewer"
        )
    measured = BakeoffMeasured(
        backend=raw["backend"], seconds=raw["seconds"], frames=raw["frames"], fps=raw["fps"],
        frame_ms_p50=raw["frameMsP50"], frame_ms_p95=raw["frameMsP95"],
        draw_calls=raw["drawCalls"], triangles=raw["triangles"], geometries=raw["geometries"],
        textures=raw["textures"], heap_mb=raw.get("heapMB"),
        gpu=(raw.get("gpu") or "").strip() or None,
        user_agent=raw["userAgent"], device_pixel_ratio=raw["devicePixelRatio"],
        viewport=list(raw["viewport"]), scene=raw["scene"],
        estimated_gpu_mb=raw.get("estimatedGpuMB"),
        secure_context=raw.get("secureContext"), pixel_ratio=raw.get("pixelRatio"),
        drawing_buffer=raw.get("drawingBuffer"), max_touch_points=raw.get("maxTouchPoints"),
        webdriver=raw.get("webdriver"),
    )  # fmt: skip
    assessment = assess_host(webgl_renderer=measured.gpu, emulated=False, headless=headless)
    extra: list[str] = []
    if raw["requested"] == "webgpu" and measured.backend != "webgpu":
        why = (
            " (the page is not in a secure context, which hides WebGPU)"
            if raw.get("secureContext") is False
            else ""
        )
        extra.append(f"WebGPU was requested but the page fell back to {measured.backend}{why}")
    mobile = bool(_PHONE_UA.search(measured.user_agent)) or (
        "Macintosh" in measured.user_agent and (measured.max_touch_points or 0) > 0
    )
    if device == "phone":
        if not real_device:
            extra.append("a phone run needs --real-device, said by someone holding the phone")
        if not mobile:
            extra.append("the page does not look like a phone (its user agent and touch points)")
        if measured.webdriver:
            extra.append("the browser reports being automated (webdriver)")
    elif mobile:
        extra.append("the page looks like a phone but this run is laptop-class")
    assessment = assessment.model_copy(
        update={"render_reasons": [*assessment.render_reasons, *extra]}
    )
    limit = _limits(device, "without_scan")["orbit_fps"][0]
    threshold = FPS_TOLERANCE * limit
    expected = measured.frames / measured.seconds if measured.seconds > 0 else 0.0
    invalid: str | None = None
    if measured.frames < MIN_BAKEOFF_FRAMES:
        invalid = f"only {measured.frames} frames, fewer than the {MIN_BAKEOFF_FRAMES} needed"
    elif expected <= 0 or abs(measured.fps - expected) > 0.25 * expected:
        invalid = (
            f"fps {measured.fps} disagrees with {measured.frames} frames in {measured.seconds} s"
        )
    status, reason = _verdict(
        direction="min", limit=threshold, value=None if invalid else measured.fps,
        blockers=assessment.render_reasons, missing=invalid or "the page did not finish",
    )  # fmt: skip
    if invalid and assessment.render_reasons:  # say both, so a bad host is never hidden
        reason += "; also not representative hardware: " + "; ".join(assessment.render_reasons)
    budget = BudgetResult(
        id="orbit_fps", label="Bake-off orbit frame rate", unit="fps", device_class=device,
        direction="min", limit=limit, measured=measured.fps, status=status, reason=reason,
        pass_threshold=threshold, provisional=False,
    )  # fmt: skip
    return BakeoffReport(
        schema_version=SCHEMA_VERSION,
        timestamp_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        requested=raw["requested"], device_class=device, assessment=assessment,
        measured=measured, budgets=[budget],
    )  # fmt: skip


def _static_server(
    host: str,
    port: int,
    on_result: Callable[[dict[str, Any]], None] | None = None,
    token: str | None = None,
    tls: tuple[Path, Path] | None = None,
) -> http.server.ThreadingHTTPServer:
    """Serve bakeoff-dist read-only. POST /result (JSON, at most 100 kB, with the run's token)
    goes to `on_result`. Nothing else is writable and directories are not listed."""

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 (http.server API)
            path, _, query = self.path.partition("?")
            if path != "/result" or on_result is None:
                self.send_error(404)
                return
            given = parse_qs(query).get("token", [""])[0]
            if token is not None and not secrets.compare_digest(given, token):
                self.send_error(403)
                return
            if not (self.headers.get("content-type") or "").startswith("application/json"):
                self.send_error(415)
                return
            try:
                length = int(self.headers.get("content-length") or "")
            except ValueError:
                self.send_error(400)
                return
            if length <= 0:
                self.send_error(400)
                return
            if length > _MAX_RESULT_BYTES:
                self.send_error(413)
                return
            try:
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("not an object")
                on_result(body)
            except (ValueError, KeyError, TypeError, ValidationError):
                self.send_error(400, "bad result")
                return
            self.send_response(204)
            self.end_headers()

        def list_directory(self, path: Any) -> None:  # no folder listings
            self.send_error(404)

        def log_message(self, format: str, *args: Any) -> None:  # quiet
            pass

    handler = functools.partial(Handler, directory=str(BAKEOFF_DIST))
    server = http.server.ThreadingHTTPServer((host, port), handler)
    if tls is not None:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=tls[0], keyfile=tls[1])
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def _bakeoff_url(
    base: str,
    renderer: str,
    seconds: float,
    blades: int | None,
    grass: str | None = None,
    radius_m: float | None = None,
) -> str:
    url = f"{base}?renderer={renderer}&seconds={seconds:g}"
    url = url if blades is None else f"{url}&blades={blades}"
    if grass is None:
        return url
    url = f"{url}&grass={grass}"
    return url if radius_m is None else f"{url}&r={radius_m:g}"


def _grass_radius(args: argparse.Namespace) -> float | None:
    """The grass radius for the device class (8 m phone, 15 m laptop); None without --grass."""
    if not args.grass:
        return None
    return 8.0 if args.device == "phone" else 15.0


def measure_bakeoff(args: argparse.Namespace) -> BakeoffReport | None:
    """Run the page once in a local Chromium. Returns None if the browser cannot run it."""
    result: dict[str, Any] = {}
    server = _static_server("127.0.0.1", 0, on_result=result.update)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = _bakeoff_url(
        f"http://127.0.0.1:{server.server_address[1]}/bakeoff.html",
        args.renderer,
        args.orbit_seconds,
        args.blades,
        args.grass,
        _grass_radius(args),
    )
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=not args.headed)
            except PlaywrightError as err:
                print(
                    f"measure_perf: Chromium could not start: {err.message[:200]}", file=sys.stderr
                )
                return None
            try:
                page = browser.new_page(viewport={"width": 1200, "height": 800})
                page.goto(url)
                page.wait_for_function(
                    "window.__bakeoff && window.__bakeoff.done",
                    timeout=(args.orbit_seconds + 120) * 1000,
                )
                state = page.evaluate("window.__bakeoff")
            finally:
                browser.close()
    finally:
        server.shutdown()
    if "result" not in state:
        print(f"measure_perf: the bake-off page failed: {state.get('error')}", file=sys.stderr)
        return None
    try:
        return bakeoff_report(
            state["result"],
            device="laptop",
            headless=not args.headed,
            real_device=True,
            expect_grass=args.grass,
        )
    except (KeyError, TypeError, ValueError, ValidationError) as err:
        print(f"measure_perf: the bake-off page sent a bad result: {err}", file=sys.stderr)
        return None


def _lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # no packet is sent
            return str(probe.getsockname()[0])
        except OSError:
            return "127.0.0.1"


def _print_verdicts(report: BakeoffReport) -> None:
    for b in report.budgets:
        print(f"{b.status.upper():9} {b.id}: {b.measured} (limit {b.limit} {b.unit}) {b.reason}")


def serve_bakeoff(args: argparse.Namespace) -> int:
    """Serve the page so a phone can run it, and write each posted result to `--out` (a folder).

    Each run gets a random token in the URLs; a result without it is refused. `--real-device` is
    the owner's statement about the device they open the URLs on, and the report still checks
    that the page looks like a phone.
    """
    args.out.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(16)
    saved = 0

    def record(raw: dict[str, Any]) -> None:
        nonlocal saved
        agent = str(raw.get("userAgent", ""))
        report = bakeoff_report(
            raw,
            device=args.device,
            headless="HeadlessChrome" in agent,
            real_device=args.real_device,
            expect_grass=args.grass,
        )
        saved += 1
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        name = f"{report.requested}-{stamp}-{saved}.json"
        (args.out / name).write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"received {name}")
        _print_verdicts(report)

    tls = (args.cert, args.key) if args.cert and args.key else None
    host = "0.0.0.0" if args.lan else "127.0.0.1"  # noqa: S104 (explicit --lan opt-in)
    server = _static_server(host, args.port, on_result=record, token=token, tls=tls)
    where = _lan_address() if args.lan else "127.0.0.1"
    scheme = "https" if tls else "http"
    base = f"{scheme}://{where}:{server.server_address[1]}/bakeoff.html"
    print("Open on the device under test, one run each:")
    extra = f"&grass={args.grass}&r={_grass_radius(args):g}" if args.grass else ""
    print(f"  {base}?renderer=webgpu&token={token}{extra}")
    print(f"  {base}?renderer=webgl&token={token}{extra}")
    if not tls and args.lan:
        print(
            "Note: over plain http a phone hides WebGPU (it needs a secure context), so the\n"
            "webgpu run would fall back and read unknown. Use --cert/--key (see\n"
            "docs/verification/yard-bakeoff.md), or on Android: adb reverse tcp:PORT tcp:PORT\n"
            "and open the 127.0.0.1 URL."
        )
    print(f"Results are written to {args.out}. Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Measure slopepack performance (T12).")
    p.add_argument("--page", choices=["lot", "bakeoff"], default="lot", help="What to measure.")
    p.add_argument("--lot", type=Path, help="Lot folder (lots/<lot>). Needed for --page lot.")
    p.add_argument(
        "--out", type=Path, required=True,
        help="JSON report to write (with --serve: a folder for the reports).",
    )  # fmt: skip
    p.add_argument(
        "--renderer", choices=["webgpu", "webgl"], default="webgpu",
        help="Bake-off backend to ask for (webgl forces WebGL 2).",
    )  # fmt: skip
    p.add_argument(
        "--device", choices=["laptop", "phone"], default=None,
        help="Bake-off device class. Required with --serve.",
    )  # fmt: skip
    p.add_argument(
        "--real-device", action="store_true",
        help="Serve mode: state that a physical device is running the page.",
    )  # fmt: skip
    p.add_argument(
        "--serve", action="store_true", help="Serve the bake-off page for other devices."
    )
    p.add_argument(
        "--blades", type=int, help="Bake-off: grass blades (default 50000), to add load."
    )
    p.add_argument(
        "--grass",
        choices=["yard"],
        help="Bake-off: draw the real Yard Designer grass (lawn cells, tier cap) instead of the "
        "synthetic M0 patch.",
    )
    p.add_argument("--lan", action="store_true", help="With --serve: listen on the local network.")
    p.add_argument("--cert", type=Path, help="With --serve: TLS certificate (WebGPU needs https).")
    p.add_argument("--key", type=Path, help="With --serve: TLS private key for --cert.")
    p.add_argument("--port", type=int, default=8765, help="With --serve: port (default 8765).")
    p.add_argument("--orbit-seconds", type=float, default=10.0, help="Orbit duration (default 10).")
    p.add_argument(
        "--phone-emulation", action="store_true", help="Emulate a phone (always unknown)."
    )
    p.add_argument("--headed", action="store_true", help="Show the browser (real-GPU laptop runs).")
    p.add_argument("--no-pdf", action="store_true", help="Skip the one-page PDF in the pipeline.")
    p.add_argument("--skip-studio", action="store_true", help="Do not measure Studio actions.")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.page == "bakeoff":
        return _main_bakeoff(args)
    if args.lot is None:
        print("measure_perf: --lot is required for --page lot", file=sys.stderr)
        return 2
    if not (args.lot / "project.yaml").is_file():
        print(f"measure_perf: {args.lot} is not a lot folder (no project.yaml)", file=sys.stderr)
        return 2
    if args.orbit_seconds <= 0:
        print("measure_perf: --orbit-seconds must be positive", file=sys.stderr)
        return 2
    if not VIEWER_HTML.is_file():  # as `slopepack run` does: no viewer, no portable pack to time
        print("measure_perf: viewer isn't built. Run npm run build in viewer/.", file=sys.stderr)
        return 2
    lot = LotPaths(args.lot)
    device: DeviceClass = "phone" if args.phone_emulation else "laptop"
    with tempfile.TemporaryDirectory(prefix="slopepack-perf-") as tmp:
        scratch = _scratch_copy(lot, Path(tmp) / lot.root.name)
        terms = [str(scratch.root), tmp, str(lot.root), str(args.lot), _address(lot)]
        pipeline = run_pipeline(scratch, no_pdf=args.no_pdf)
        pack = (
            measure_pack(scratch.pack)
            if pipeline.error is None
            else PackResult(bytes_total=None, files={}, profile="without_scan")
        )
        render, studio, browser_info, renderer = _measure_browser(args, scratch, pack)
    # One redactor for every stored error string (pipeline, render, Studio).
    pipeline = pipeline.model_copy(update={"error": _redacted(pipeline.error, terms)})
    render = render.model_copy(update={"reason": _redacted(render.reason, terms)})
    studio = studio.model_copy(update={"reason": _redacted(studio.reason, terms)})
    assessment = assess_host(
        webgl_renderer=renderer, emulated=args.phone_emulation, headless=not args.headed
    )
    orbit = render.orbit
    measured = Measured(
        pack_bytes=pack.bytes_total,
        pack_profile=pack.profile,
        pack_lower_bound_reasons=pack_lower_bound_reasons(lot, pack, no_pdf=args.no_pdf),
        orbit_invalid_reason=(
            f"the viewer drew {orbit.drawn_frames} of {orbit.frames} counted frames, so the drag "
            "did not drive rendering"
            if orbit is not None and not orbit.valid
            else None
        ),
        # resolve and dem are network steps and are never timed, so the total is a lower bound.
        pipeline_seconds=pipeline.cold_total_s if pipeline.error is None else None,
        pipeline_steps_complete=False,
        first_render_s=(
            render.first_render_ms_cold / 1000 if render.first_render_ms_cold is not None else None
        ),
        orbit_fps=orbit.fps if orbit else None,
        latency_p95_ms={
            **{k: v.p95_ms for k, v in render.input_latency.items()},
            **({"studio_plan": studio.plan_drawing.p95_ms} if studio.plan_drawing else {}),
        },
    )
    report = PerfReport(
        schema_version=SCHEMA_VERSION,
        dataset_id=dataset_id(lot),
        timestamp_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        host=_host_info(),
        browser=browser_info,
        assessment=assessment,
        pipeline=pipeline,
        pack=pack,
        render=render,
        studio=studio,
        budgets=evaluate_budgets(measured, assessment, device),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    for b in report.budgets:
        mark = "*" if b.provisional and b.status != "unknown" else ""
        print(
            f"{b.status.upper() + mark:9} {b.id}: {b.measured} "
            f"(limit {b.limit} {b.unit}) {b.reason}"
        )
    if pipeline.error is not None:
        print(f"measure_perf: pipeline failed: {pipeline.error}", file=sys.stderr)
        return 1
    return 0


def _main_bakeoff(args: argparse.Namespace) -> int:
    if not (BAKEOFF_DIST / "bakeoff.html").is_file():
        print("measure_perf: bake-off not built. Run npm run build in viewer/.", file=sys.stderr)
        return 2
    if args.orbit_seconds <= 0:
        print("measure_perf: --orbit-seconds must be positive", file=sys.stderr)
        return 2
    if args.blades is not None and args.blades <= 0:
        print("measure_perf: --blades must be positive", file=sys.stderr)
        return 2
    if args.phone_emulation:
        print(
            "measure_perf: an emulated phone is never a verdict; not for the bake-off",
            file=sys.stderr,
        )
        return 2
    if args.serve:
        if args.device is None:
            print("measure_perf: --serve needs --device laptop|phone", file=sys.stderr)
            return 2
        if bool(args.cert) != bool(args.key):
            print("measure_perf: --cert and --key go together", file=sys.stderr)
            return 2
        return serve_bakeoff(args)
    if args.device not in (None, "laptop") or args.real_device:
        print(
            "measure_perf: --device phone and --real-device are for --serve; local = laptop",
            file=sys.stderr,
        )
        return 2
    report = measure_bakeoff(args)
    if report is None:
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    _print_verdicts(report)
    return 0


def _address(lot: LotPaths) -> str:
    try:
        return ProjectConfig.load(lot.project_yaml).address
    except (OSError, ValueError) as err:
        raise ValueError(f"cannot read {lot.project_yaml.name}: {type(err).__name__}") from err


def _redacted(text: str | None, terms: Sequence[str]) -> str | None:
    return None if text is None else redact_text(text, terms)


def pack_lower_bound_reasons(lot: LotPaths, pack: PackResult, *, no_pdf: bool) -> list[str]:
    """Why a measured pack size may be smaller than the real pack. Empty means complete."""
    reasons = []
    if no_pdf:
        reasons.append("the one-page PDF was skipped (--no-pdf)")
    if "index.html" not in pack.files:
        reasons.append("the portable index.html is missing")
    if (lot.work / "scan_fit.json").is_file() or "fuse" in Lock(lot.lock).steps:
        reasons.append("the lot has scan inputs that this harness does not package")
    return reasons


def _measure_browser(
    args: argparse.Namespace, scratch: LotPaths, pack: PackResult
) -> tuple[RenderResult, StudioResult, BrowserInfo, str | None]:
    index = scratch.pack / "index.html"
    empty = RenderResult(
        first_render_ms_cold=None, first_render_ms_warm=None, orbit=None,
        input_latency={}, reason=None,
    )  # fmt: skip
    studio = StudioResult(status="unknown", reason="skipped by --skip-studio")
    info = BrowserInfo(
        name="chromium", version="not launched", headless=not args.headed,
        webgl_renderer=None, software_rendering=False,
        emulation="phone" if args.phone_emulation else None,
    )  # fmt: skip
    if "index.html" not in pack.files:
        reason = "no built pack/index.html (run npm run build in viewer/, and the pipeline)"
        return empty.model_copy(update={"reason": reason}), studio, info, None
    renderer: str | None = None
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=not args.headed)
        except PlaywrightError as err:
            reason = f"Chromium could not start: {err.message[:200]}"
            return empty.model_copy(update={"reason": reason}), studio, info, None
        try:
            try:
                render, renderer = measure_render(
                    browser, index, orbit_seconds=args.orbit_seconds, phone=args.phone_emulation
                )
            except (PlaywrightError, ValueError) as err:
                message = getattr(err, "message", str(err))
                render = empty.model_copy(update={"reason": f"browser run failed: {message[:200]}"})
            if not args.skip_studio:  # its own failure must not wipe the render result
                try:
                    studio = measure_studio(browser, scratch, phone=args.phone_emulation)
                except (PlaywrightError, ValueError, OSError) as err:
                    message = getattr(err, "message", str(err))
                    studio = StudioResult(
                        status="unknown", reason=f"Studio run failed: {message[:200]}"
                    )
        finally:
            info = info.model_copy(
                update={
                    "version": browser.version,
                    "webgl_renderer": renderer,
                    "software_rendering": renderer is not None
                    and any(t in renderer.lower() for t in _SOFTWARE_GL),
                }
            )
            browser.close()
    return render, studio, info, renderer


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValidationError as err:
        print(f"measure_perf: report failed validation: {err}", file=sys.stderr)
        sys.exit(1)
