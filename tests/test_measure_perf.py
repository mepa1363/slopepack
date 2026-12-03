"""T12 measurement harness: schema, exact budget logic and the no-fabricated-pass rule."""

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from slopepack import gdalcli
from slopepack.cli import VIEWER_HTML
from tests.conftest import make_plane_lot
from tests.test_qa import _checkpoint_file

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_perf.py"
_spec = importlib.util.spec_from_file_location("measure_perf", SCRIPT)
assert _spec is not None and _spec.loader is not None
perf = importlib.util.module_from_spec(_spec)
sys.modules["measure_perf"] = perf
_spec.loader.exec_module(perf)

STRICT = os.environ.get("SLOPEPACK_STRICT_TESTS") == "1"


def _unavailable(reason: str) -> None:
    if STRICT:
        pytest.fail(reason)
    pytest.skip(reason)


def _need_pipeline() -> None:
    if not (gdalcli.shutil.which("gdal_contour") and gdalcli.shutil.which("ogr2ogr")):
        _unavailable("GDAL command-line tools not installed")


def _need_viewer() -> None:
    if not VIEWER_HTML.is_file():
        _unavailable("run npm run build in viewer/ first")


def _host(**kw) -> "perf.HostAssessment":
    base = {"pipeline_reasons": [], "render_reasons": []}
    return perf.HostAssessment(**{**base, **kw})


def _tree_hash(root: Path) -> str:
    """Hash of every file name and content under root."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        h.update(str(p.relative_to(root)).encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


def _by_id(budgets, budget_id: str):
    return next(b for b in budgets if b.id == budget_id)


# ---- pure budget logic: exact answers, no browser -------------------------------------------


def test_percentile_is_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]  # 1..100
    assert perf.percentile(values, 95) == 95.0
    assert perf.percentile([4.0, 1.0, 3.0, 2.0], 50) == 2.0
    assert perf.percentile([7.0], 95) == 7.0
    with pytest.raises(ValueError, match="no samples"):
        perf.percentile([], 95)


def test_representative_host_gets_real_verdicts_at_the_spec_edges() -> None:
    m = perf.Measured(
        pack_bytes=2_000_000,
        pack_profile="without_scan",
        pipeline_seconds=120.0,
        pipeline_steps_complete=True,
        first_render_s=2.0,
        orbit_fps=60.0,
        latency_p95_ms={"orbit": 100.0, "pan": 100.1},
    )
    got = {b.id: b.status for b in perf.evaluate_budgets(m, _host(), "laptop")}
    assert got["pack_size"] == "pass"  # exactly at the limit passes
    assert got["pipeline_time"] == "pass"
    assert got["first_render"] == "pass"
    assert got["orbit_fps"] == "pass"
    assert got["latency_orbit"] == "pass"
    assert got["latency_pan"] == "fail"  # 100.1 > 100


def test_phone_and_with_scan_targets() -> None:
    m = perf.Measured(
        pack_bytes=15_000_001,
        pack_profile="with_scan",
        first_render_s=5.0,
        orbit_fps=28.4,
    )
    got = _by_id_map(perf.evaluate_budgets(m, _host(), "phone"))
    assert got["pack_size"].status == "fail" and got["pack_size"].limit == 15_000_000
    assert got["first_render"].status == "pass" and got["first_render"].limit == 5.0
    assert got["orbit_fps"].status == "fail" and got["orbit_fps"].limit == 30.0
    assert got["orbit_fps"].pass_threshold == pytest.approx(28.5)  # 0.95 x 30


def test_fps_tolerance_is_95_percent_of_the_target() -> None:
    def status(fps: float) -> str:
        m = perf.Measured(pack_bytes=1, pack_profile="without_scan", orbit_fps=fps)
        return _by_id(perf.evaluate_budgets(m, _host(), "laptop"), "orbit_fps").status

    assert status(57.0) == "pass"  # a 60 Hz panel that reports 59.9 or 57 is not a false fail
    assert status(56.9) == "fail"
    m = perf.Measured(pack_bytes=1, pack_profile="without_scan", orbit_fps=60.0)
    assert _by_id(perf.evaluate_budgets(m, _host(), "laptop"), "orbit_fps").pass_threshold == 57.0


def test_orbit_run_that_drew_too_few_frames_is_unknown() -> None:
    m = perf.Measured(
        pack_bytes=1,
        pack_profile="without_scan",
        orbit_fps=60.0,
        orbit_invalid_reason="the viewer drew 10 of 100 counted frames",
    )
    b = _by_id(perf.evaluate_budgets(m, _host(), "laptop"), "orbit_fps")
    assert b.status == "unknown" and "drew 10 of 100" in b.reason and b.measured is None


@pytest.mark.parametrize(
    "reason",
    [
        "the one-page PDF was skipped (--no-pdf)",
        "the portable index.html is missing",
        "the lot has scan inputs that this harness does not package",
    ],
)
def test_pack_size_pass_with_a_missing_part_is_unknown_but_fail_stands(reason: str) -> None:
    small = perf.Measured(pack_bytes=1_000, pack_lower_bound_reasons=[reason])
    b = _by_id(perf.evaluate_budgets(small, _host(), "laptop"), "pack_size")
    assert b.status == "unknown" and "lower bound" in b.reason and reason in b.reason
    big = small.model_copy(update={"pack_bytes": 2_000_001})
    assert _by_id(perf.evaluate_budgets(big, _host(), "laptop"), "pack_size").status == "fail"


def test_every_budget_has_an_explicit_limit() -> None:
    limits = perf._limits("laptop", "without_scan")
    assert {"latency_orbit", "latency_pan", "latency_studio_plan"} <= set(limits)
    ids = {b.id for b in perf.evaluate_budgets(perf.Measured(), _host(), "laptop")}
    assert ids == set(limits)  # no budget without a limit, no limit without a budget
    assert all(b.provisional == b.id.startswith("latency_") for b in perf.evaluate_budgets(
        perf.Measured(), _host(), "laptop"))  # fmt: skip


def test_measure_pack_profile_detection(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert perf.measure_pack(empty).bytes_total is None

    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "index.html").write_bytes(b"x" * 10)
    (plain / "pack.json").write_text('{"layers": {}}')
    (plain / "data").mkdir()
    (plain / "data" / "a.csv").write_bytes(b"yy")
    got = perf.measure_pack(plain)
    assert got.profile == "without_scan" and got.bytes_total == 10 + 14 + 2
    assert got.files == {"data/a.csv": 2, "index.html": 10, "pack.json": 14}

    glb = tmp_path / "glb"
    glb.mkdir()
    (glb / "scan.glb").write_bytes(b"g")
    assert perf.measure_pack(glb).profile == "with_scan"

    aligned = tmp_path / "aligned"
    aligned.mkdir()
    (aligned / "pack.json").write_text('{"alignment_scan": {"n": 1}}')
    assert perf.measure_pack(aligned).profile == "with_scan"


def test_redactor_removes_paths_addresses_and_pydantic_inputs() -> None:
    text = (
        "FileNotFoundError: /private/var/folders/ab/T/slopepack-perf-x/lot/work/site.json missing "
        "for 123 EXAMPLE ST SW; 1 validation error for X\n  Input should be a number "
        "[type=float_parsing, input_value='123 EXAMPLE ST SW', input_type=str]"
    )
    out = perf.redact_text(
        text, ["/private/var/folders/ab/T/slopepack-perf-x", "123 EXAMPLE ST SW"]
    )
    assert "EXAMPLE" not in out and "/private" not in out and "/var" not in out
    assert "<lot>/lot/work/site.json missing for <private>" in out
    assert "input_value=<redacted>" in out
    assert perf.redact_text("ratio 3/4 ok", []) == "ratio 3/4 ok"


def _by_id_map(budgets):
    return {b.id: b for b in budgets}


def test_unrepresentative_host_never_yields_a_hardware_pass() -> None:
    m = perf.Measured(
        pack_bytes=1_000,
        pack_profile="without_scan",
        pipeline_seconds=1.0,
        pipeline_steps_complete=True,
        first_render_s=0.1,
        orbit_fps=120.0,
        latency_p95_ms={"orbit": 1.0, "pan": 1.0, "studio_plan": 1.0},
    )
    host = _host(
        pipeline_reasons=["CI environment"], render_reasons=["software WebGL (SwiftShader)"]
    )
    got = _by_id_map(perf.evaluate_budgets(m, host, "laptop"))
    assert got["pack_size"].status == "pass"  # bytes do not depend on hardware
    for budget_id in ("pipeline_time", "first_render", "orbit_fps", "latency_orbit"):
        assert got[budget_id].status == "unknown", budget_id
        assert got[budget_id].reason
    assert "SwiftShader" in got["orbit_fps"].reason
    assert "CI" in got["pipeline_time"].reason


def test_missing_measurement_is_unknown_with_reason() -> None:
    m = perf.Measured(pack_bytes=None, pack_profile="without_scan")
    got = _by_id_map(perf.evaluate_budgets(m, _host(), "laptop"))
    assert got["pack_size"].status == "unknown"
    assert got["first_render"].status == "unknown" and "not measured" in got["first_render"].reason


def test_pipeline_subset_cannot_pass_but_can_fail() -> None:
    # Network steps are not timed, so a fast subset is only a lower bound.
    fast = perf.Measured(
        pack_bytes=1,
        pack_profile="without_scan",
        pipeline_seconds=5.0,
        pipeline_steps_complete=False,
    )
    slow = fast.model_copy(update={"pipeline_seconds": 121.0})
    assert _by_id(perf.evaluate_budgets(fast, _host(), "laptop"), "pipeline_time").status == (
        "unknown"
    )
    assert _by_id(perf.evaluate_budgets(slow, _host(), "laptop"), "pipeline_time").status == "fail"


def test_headless_browser_is_not_representative() -> None:
    a = perf.assess_host(webgl_renderer="Apple M3", emulated=False, headless=True)
    assert any("headless" in r for r in a.render_reasons)
    assert a.pipeline_reasons == [] or os.environ.get("CI")
    got = _by_id_map(perf.evaluate_budgets(
        perf.Measured(pack_bytes=1, first_render_s=0.1, orbit_fps=60.0), a, "laptop"))  # fmt: skip
    assert got["first_render"].status == "unknown" and "headless" in got["first_render"].reason
    headed = perf.assess_host(webgl_renderer="Apple M3", emulated=False, headless=False)
    assert not any("headless" in r for r in headed.render_reasons)


def test_ci_environment_and_software_gl_are_not_representative(monkeypatch) -> None:
    monkeypatch.setenv("CI", "true")
    a = perf.assess_host(webgl_renderer="Apple M3", emulated=False)
    assert a.pipeline_reasons and a.render_reasons
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert perf.assess_host(webgl_renderer="Apple M3", emulated=False).render_reasons == []
    soft = perf.assess_host(webgl_renderer="Google SwiftShader", emulated=False)
    assert soft.render_reasons and soft.pipeline_reasons == []
    assert perf.assess_host(webgl_renderer=None, emulated=False).render_reasons
    emu = perf.assess_host(webgl_renderer="Apple M3", emulated=True)
    assert any("emulat" in r for r in emu.render_reasons)


# ---- end to end on a synthetic lot ----------------------------------------------------------


@pytest.mark.viewer
def test_report_schema_on_synthetic_lot(lot, tmp_path: Path, monkeypatch) -> None:
    _need_pipeline()
    _need_viewer()
    monkeypatch.setenv("CI", "true")  # the render budgets must then be unknown
    make_plane_lot(lot, a=-0.3, b=0.05)
    tree_before = _tree_hash(lot.root)
    out = tmp_path / "perf.json"
    code = perf.main(
        [
            "--lot",
            str(lot.root),
            "--out",
            str(out),
            "--orbit-seconds",
            "0.5",
            "--no-pdf",
            "--skip-studio",
        ]
    )
    assert code == 0
    text = out.read_text()
    report = perf.PerfReport.model_validate_json(text)

    assert report.dataset_id == hashlib.sha256(b"lot-001").hexdigest()[:12]
    assert "lot-001" not in text and "EXAMPLE ST" not in text  # no folder name, no address
    assert str(lot.root) not in text and str(tmp_path) not in text
    assert report.timestamp_utc.endswith("Z")
    assert report.host.ci is True

    cold = [s.step for s in report.pipeline.cold]
    assert cold == ["clip", "derive", "package"]  # check: no options.gpkg in this lot
    assert [s.step for s in report.pipeline.warm] == cold
    assert not any(s.skipped for s in report.pipeline.cold)
    assert all(s.skipped for s in report.pipeline.warm)  # project.lock skip logic
    assert {"resolve", "dem"} <= set(report.pipeline.not_timed)

    pack_dir = lot.pack  # the original lot is not touched
    assert _tree_hash(lot.root) == tree_before  # the lot itself is never touched
    assert not (pack_dir / "index.html").exists()
    assert report.pack.bytes_total == sum(report.pack.files.values())
    assert "index.html" in report.pack.files and report.pack.profile == "without_scan"

    assert report.render.first_render_ms_cold is not None
    assert report.render.orbit is not None and report.render.orbit.frames > 0
    assert 0 < report.render.orbit.drawn_frames <= report.render.orbit.frames + 1
    assert report.render.input_latency["orbit"].samples > 0
    assert report.render.input_latency["pan"].p95_ms >= 0

    budgets = {b.id: b for b in report.budgets}
    # --no-pdf leaves the PDF out of the pack, so the size is only a lower bound.
    assert budgets["pack_size"].status == "unknown"
    assert "lower bound" in budgets["pack_size"].reason and "PDF" in budgets["pack_size"].reason
    assert not report.pack.files.get("sheet.pdf")
    for budget_id in ("pipeline_time", "first_render", "orbit_fps", "latency_orbit"):
        assert budgets[budget_id].status == "unknown"
    assert report.studio.status == "unknown" and report.studio.reason


@pytest.mark.viewer
def test_studio_plan_drawing_latency_is_measured(lot, tmp_path: Path, monkeypatch) -> None:
    from slopepack.studio.server import DIST

    _need_pipeline()
    _need_viewer()
    if not (DIST / "studio.html").is_file():
        _unavailable("run npm run build in viewer/ to build Studio")
    monkeypatch.setenv("CI", "true")
    make_plane_lot(lot, a=-0.3, b=0.05)
    out = tmp_path / "studio.json"
    code = perf.main(
        ["--lot", str(lot.root), "--out", str(out), "--orbit-seconds", "0.5", "--no-pdf"]
    )
    assert code == 0
    report = perf.PerfReport.model_validate_json(out.read_text())
    assert report.studio.status == "measured" and report.studio.reason is None
    assert report.studio.plan_drawing is not None and report.studio.plan_drawing.samples > 0
    budget = {b.id: b for b in report.budgets}["latency_studio_plan"]
    assert budget.measured == report.studio.plan_drawing.p95_ms
    assert budget.status == "unknown" and budget.provisional  # CI host: never a pass


@pytest.mark.viewer
def test_phone_emulation_is_always_unknown(lot, tmp_path: Path, monkeypatch) -> None:
    _need_pipeline()
    _need_viewer()
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    make_plane_lot(lot, a=-0.3, b=0.05)
    out = tmp_path / "phone.json"
    code = perf.main(
        [
            "--lot", str(lot.root), "--out", str(out), "--orbit-seconds", "0.5",
            "--no-pdf", "--phone-emulation", "--skip-studio",
        ]
    )  # fmt: skip
    assert code == 0
    report = perf.PerfReport.model_validate_json(out.read_text())
    assert report.browser.emulation == "phone"
    assert any("emulat" in r for r in report.assessment.render_reasons)
    budgets = {b.id: b for b in report.budgets}
    for budget_id in ("first_render", "orbit_fps", "latency_orbit", "latency_pan"):
        assert budgets[budget_id].status == "unknown", budget_id
        assert budgets[budget_id].device_class == "phone"
        if budget_id != "orbit_fps":  # orbit may instead be unknown for too few drawn frames
            assert "emulated phone" in budgets[budget_id].reason  # whatever else also blocks


@pytest.mark.viewer
def test_step_failure_is_recorded_without_paths_or_address(lot, tmp_path: Path) -> None:
    _need_pipeline()
    _need_viewer()
    make_plane_lot(lot, a=-0.3, b=0.05)
    (lot.work / "dem_sources.json").unlink()  # clip must fail, naming a file
    out = tmp_path / "failed.json"
    code = perf.main(["--lot", str(lot.root), "--out", str(out), "--no-pdf", "--skip-studio"])
    assert code == 1
    text = out.read_text()
    report = perf.PerfReport.model_validate_json(text)
    assert report.pipeline.error and "dem_sources" in report.pipeline.error
    for banned in ("EXAMPLE ST", "/private", "/var/", "/Users", "/tmp", str(tmp_path)):
        assert banned not in text, banned
    assert {b.id: b for b in report.budgets}["pack_size"].status == "unknown"


@pytest.mark.viewer
def test_calibrated_lot_keeps_its_qa_evidence_in_the_scratch_copy(lot, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from slopepack.cli import app

    _need_pipeline()
    _need_viewer()
    make_plane_lot(lot, a=0, b=0)
    checkpoints = tmp_path / "checkpoints.csv"
    _checkpoint_file(checkpoints)
    result = CliRunner().invoke(
        app,
        ["qa", "--lot", str(lot.root), "--checkpoints", str(checkpoints),
         "--record-sigma", "measured"],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert (lot.root / "project.json").is_file() and (lot.work / "qa_evidence").is_dir()
    out = tmp_path / "calibrated.json"
    code = perf.main(["--lot", str(lot.root), "--out", str(out), "--no-pdf", "--skip-studio"])
    report = perf.PerfReport.model_validate_json(out.read_text())
    assert code == 0 and report.pipeline.error is None, report.pipeline.error
    assert [s.step for s in report.pipeline.cold] == ["clip", "derive", "package"]
    assert not report.pipeline.cold[0].skipped  # clip ran with the calibration applied


def test_refuses_when_the_viewer_is_not_built(lot, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(perf, "VIEWER_HTML", tmp_path / "missing" / "index.html")
    code = perf.main(["--lot", str(lot.root), "--out", str(tmp_path / "o.json")])
    assert code == 2 and not (tmp_path / "o.json").exists()


def test_refuses_a_missing_lot(tmp_path: Path) -> None:
    code = perf.main(["--lot", str(tmp_path / "nope"), "--out", str(tmp_path / "o.json")])
    assert code == 2
    assert not (tmp_path / "o.json").exists()


def test_report_model_rejects_unknown_fields_and_bad_status() -> None:
    with pytest.raises(ValueError):
        perf.BudgetResult.model_validate(
            {
                "id": "x", "label": "x", "unit": "s", "device_class": "laptop",
                "direction": "max", "limit": 1.0, "measured": None, "status": "maybe",
                "reason": "r", "provisional": False,
            }
        )  # fmt: skip
    assert json.loads(perf.Measured(pack_bytes=1, pack_profile="with_scan").model_dump_json())


# ---- M0-05 bake-off page ----------------------------------------------------------------------

BAKEOFF_DIST = Path(__file__).resolve().parents[1] / "viewer" / "bakeoff-dist"


def _bakeoff_raw(**over) -> dict:
    raw = {
        "requested": "webgl", "backend": "webgl2", "seconds": 10, "frames": 600, "fps": 60.0,
        "frameMsP50": 16.6, "frameMsP95": 17.5, "drawCalls": 42, "triangles": 1_193_026,
        "geometries": 15, "textures": 8, "heapMB": 80, "gpu": "Apple M2",
        "userAgent": "Mozilla/5.0 (Macintosh)", "devicePixelRatio": 2, "viewport": [1200, 800],
        "scene": {"terrainCells": 512, "plants": 200, "species": 10, "grassBlades": 50000,
                  "shadowMap": 2048, "gtao": True},
    }  # fmt: skip
    return {**raw, **over}


def _orbit(report):
    return next(b for b in report.budgets if b.id == "orbit_fps")


def test_bakeoff_on_a_real_laptop_gpu_gets_a_verdict(monkeypatch) -> None:
    for name in perf._CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    kwargs = {"device": "laptop", "headless": False, "real_device": True}
    ok = perf.bakeoff_report(_bakeoff_raw(fps=60.0), **kwargs)
    assert (_orbit(ok).status, _orbit(ok).pass_threshold) == ("pass", 57.0)
    slow = perf.bakeoff_report(_bakeoff_raw(fps=40.0, frames=400), **kwargs)
    assert _orbit(slow).status == "fail"


def test_bakeoff_webgpu_that_fell_back_is_unknown_for_webgpu(monkeypatch) -> None:
    for name in perf._CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    report = perf.bakeoff_report(
        _bakeoff_raw(requested="webgpu", backend="webgl2"),
        device="laptop", headless=False, real_device=True,
    )  # fmt: skip
    assert _orbit(report).status == "unknown"
    assert "fell back to webgl2" in _orbit(report).reason


def test_bakeoff_a_phone_run_nobody_vouched_for_is_unknown(monkeypatch) -> None:
    for name in perf._CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    report = perf.bakeoff_report(
        _bakeoff_raw(fps=60.0), device="phone", headless=False, real_device=False
    )
    assert _orbit(report).status == "unknown"
    assert "--real-device" in _orbit(report).reason


@pytest.mark.parametrize("renderer", ["webgpu", "webgl"])
def test_bakeoff_software_webgl_is_unknown_with_a_reason(tmp_path, renderer) -> None:
    if not (BAKEOFF_DIST / "bakeoff.html").is_file():
        _unavailable("run npm run build in viewer/ first (bakeoff-dist)")
    out = tmp_path / "bakeoff.json"
    code = perf.main(
        ["--page", "bakeoff", "--renderer", renderer, "--out", str(out), "--orbit-seconds", "2"]
    )
    assert code == 0
    report = perf.BakeoffReport.model_validate_json(out.read_text())
    assert report.requested == renderer
    orbit = _orbit(report)
    assert orbit.status == "unknown"
    assert "software WebGL" in orbit.reason or "headless" in orbit.reason
    assert orbit.measured is not None  # it ran and measured; it just cannot stand for hardware


def test_bakeoff_needs_no_lot_but_a_lot_run_still_needs_one(tmp_path) -> None:
    assert perf.main(["--out", str(tmp_path / "x.json")]) == 2  # page defaults to lot


def _post(url: str, body: bytes) -> int:
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url, data=body, method="POST", headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request) as response:  # noqa: S310 (loopback test server)
            return response.status
    except urllib.error.HTTPError as err:
        return err.code


def test_bakeoff_server_takes_one_small_result_and_nothing_else(tmp_path, monkeypatch) -> None:
    import threading

    (tmp_path / "bakeoff.html").write_text("<html></html>")
    monkeypatch.setattr(perf, "BAKEOFF_DIST", tmp_path)
    got: list[dict] = []
    server = perf._static_server("127.0.0.1", 0, on_result=got.append)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert _post(f"{base}/result", b'{"fps": 31}') == 204
        assert got == [{"fps": 31}]
        assert _post(f"{base}/result", b"x" * (perf._MAX_RESULT_BYTES + 1)) == 413
        assert _post(f"{base}/elsewhere", b"{}") == 404
        assert _post(f"{base}/result", b"not json") == 400
        assert got == [{"fps": 31}]  # nothing else was accepted
    finally:
        server.shutdown()
    read_only = perf._static_server("127.0.0.1", 0)
    threading.Thread(target=read_only.serve_forever, daemon=True).start()
    try:
        assert _post(f"http://127.0.0.1:{read_only.server_address[1]}/result", b"{}") == 404
    finally:
        read_only.shutdown()


# ---- bake-off: holes the review found ----------------------------------------------------------


def _no_ci(monkeypatch) -> None:
    for name in perf._CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)


REAL = {"device": "laptop", "headless": False, "real_device": True}
SWIFTSHADER = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)))"


@pytest.mark.parametrize("requested", ["webgpu", "webgl"])
def test_bakeoff_software_gl_is_unknown_even_when_everything_else_is_vouched_for(
    monkeypatch, requested
) -> None:
    _no_ci(monkeypatch)
    raw = _bakeoff_raw(requested=requested, backend="webgl2", gpu=SWIFTSHADER)
    orbit = _orbit(perf.bakeoff_report(raw, **REAL))
    assert orbit.status == "unknown"
    assert "software WebGL renderer" in orbit.reason


@pytest.mark.parametrize("gpu", [None, "", "   "])
def test_bakeoff_a_blank_gpu_name_is_unknown(monkeypatch, gpu) -> None:
    _no_ci(monkeypatch)
    orbit = _orbit(perf.bakeoff_report(_bakeoff_raw(gpu=gpu), **REAL))
    assert orbit.status == "unknown"
    assert "WebGL renderer unknown" in orbit.reason


@pytest.mark.parametrize(
    "over",
    [{"frames": 0, "fps": 0.0}, {"frames": 3}, {"fps": 200.0}],
    ids=["no frames", "too few frames", "fps disagrees with frames and seconds"],
)
def test_bakeoff_a_run_that_does_not_add_up_is_unknown(monkeypatch, over) -> None:
    _no_ci(monkeypatch)
    orbit = _orbit(perf.bakeoff_report(_bakeoff_raw(**over), **REAL))
    assert orbit.status == "unknown"


def test_bakeoff_a_phone_must_look_like_one(monkeypatch) -> None:
    _no_ci(monkeypatch)
    phone = {"device": "phone", "headless": False, "real_device": True}
    desktop = _bakeoff_raw(
        userAgent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", maxTouchPoints=0
    )
    assert _orbit(perf.bakeoff_report(desktop, **phone)).status == "unknown"
    assert "does not look like a phone" in _orbit(perf.bakeoff_report(desktop, **phone)).reason
    iphone = _bakeoff_raw(
        userAgent="Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)",
        maxTouchPoints=5,
        fps=30.0,
        frames=300,
    )
    assert _orbit(perf.bakeoff_report(iphone, **phone)).status == "pass"
    automated = _bakeoff_raw(
        userAgent=iphone_ua(), maxTouchPoints=5, webdriver=True, fps=30.0, frames=300
    )
    assert _orbit(perf.bakeoff_report(automated, **phone)).status == "unknown"


def iphone_ua() -> str:
    return "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"


def test_bakeoff_a_phone_posting_to_a_laptop_run_is_unknown(monkeypatch) -> None:
    _no_ci(monkeypatch)
    raw = _bakeoff_raw(userAgent=iphone_ua(), maxTouchPoints=5)
    orbit = _orbit(perf.bakeoff_report(raw, **REAL))
    assert orbit.status == "unknown"
    assert "looks like a phone" in orbit.reason


def test_bakeoff_webgpu_missing_over_plain_http_says_why(monkeypatch) -> None:
    _no_ci(monkeypatch)
    raw = _bakeoff_raw(requested="webgpu", backend="webgl2", secureContext=False)
    assert "secure context" in _orbit(perf.bakeoff_report(raw, **REAL)).reason


def test_bakeoff_server_wants_the_token_json_and_a_sane_length(tmp_path, monkeypatch) -> None:
    import socket
    import threading

    (tmp_path / "bakeoff.html").write_text("<html></html>")
    monkeypatch.setattr(perf, "BAKEOFF_DIST", tmp_path)
    got: list = []
    server = perf._static_server("127.0.0.1", 0, on_result=got.append, token="s3cret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def raw_post(path: str, headers: str, body: bytes = b"{}") -> int:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(f"POST {path} HTTP/1.1\r\nHost: x\r\n{headers}\r\n".encode() + body)
            return int(s.recv(64).split()[1])

    json_type = "Content-Type: application/json\r\n"
    try:
        ok = f"{json_type}Content-Length: 2\r\n"
        assert raw_post("/result?token=s3cret", ok) == 204
        assert raw_post("/result", ok) == 403  # no token
        assert raw_post("/result?token=wrong", ok) == 403
        assert (
            raw_post("/result?token=s3cret", "Content-Type: text/plain\r\nContent-Length: 2\r\n")
            == 415
        )
        assert raw_post("/result?token=s3cret", f"{json_type}Content-Length: -1\r\n") == 400
        assert raw_post("/result?token=s3cret", f"{json_type}Content-Length: abc\r\n") == 400
        assert raw_post("/result?token=s3cret", f"{json_type}Content-Length: 3\r\n", b"[1]") == 400
        assert got == [{}]
    finally:
        server.shutdown()


def test_bakeoff_flags_that_would_be_ignored_are_refused(tmp_path) -> None:
    out = str(tmp_path / "x.json")
    assert perf.main(["--page", "bakeoff", "--out", out, "--phone-emulation"]) == 2
    assert perf.main(["--page", "bakeoff", "--out", out, "--device", "phone"]) == 2
    assert perf.main(["--page", "bakeoff", "--out", out, "--real-device"]) == 2
    assert perf.main(["--page", "bakeoff", "--serve", "--out", out]) == 2  # --device is required


# ---- bake-off stress and memory estimate -------------------------------------------------------


def test_bakeoff_url_carries_the_renderer_seconds_and_optional_blades() -> None:
    base = "http://127.0.0.1:1/bakeoff.html"
    assert perf._bakeoff_url(base, "webgpu", 10, None) == f"{base}?renderer=webgpu&seconds=10"
    assert (
        perf._bakeoff_url(base, "webgl", 5, 400000)
        == f"{base}?renderer=webgl&seconds=5&blades=400000"
    )


def test_bakeoff_url_can_ask_for_the_real_yard_grass() -> None:
    base = "http://127.0.0.1:1/bakeoff.html"
    assert (
        perf._bakeoff_url(base, "webgl", 5, None, grass="yard")
        == f"{base}?renderer=webgl&seconds=5&grass=yard"
    )
    assert (
        perf._bakeoff_url(base, "webgl", 5, 400000, grass="yard")
        == f"{base}?renderer=webgl&seconds=5&blades=400000&grass=yard"
    )
    assert (
        perf._bakeoff_url(base, "webgl", 5, None, grass=None) == f"{base}?renderer=webgl&seconds=5"
    )


def test_bakeoff_url_carries_the_phone_grass_radius() -> None:
    base = "http://127.0.0.1:1/bakeoff.html"
    assert (
        perf._bakeoff_url(base, "webgl", 5, None, grass="yard", radius_m=8)
        == f"{base}?renderer=webgl&seconds=5&grass=yard&r=8"
    )
    assert (
        perf._bakeoff_url(base, "webgl", 5, None, radius_m=8) == f"{base}?renderer=webgl&seconds=5"
    )


def test_a_run_that_did_not_draw_the_asked_for_grass_is_refused(monkeypatch) -> None:
    for name in perf._CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    kwargs = {"device": "laptop", "headless": False, "real_device": True}
    synthetic = _bakeoff_raw()  # an old build ignores ?grass=yard and says nothing
    with pytest.raises(ValueError, match="grass"):
        perf.bakeoff_report(synthetic, expect_grass="yard", **kwargs)
    yard = _bakeoff_raw(scene={**synthetic["scene"], "grass": "yard"})
    assert perf.bakeoff_report(yard, expect_grass="yard", **kwargs).requested == "webgl"
    assert perf.bakeoff_report(synthetic, **kwargs).requested == "webgl"


def test_bakeoff_grass_must_be_a_known_kind(tmp_path) -> None:
    out = str(tmp_path / "x.json")
    with pytest.raises(SystemExit):
        perf.main(["--page", "bakeoff", "--out", out, "--grass", "meadow"])


def test_bakeoff_report_keeps_the_gpu_memory_estimate_labelled_as_one(monkeypatch) -> None:
    _no_ci(monkeypatch)
    report = perf.bakeoff_report(_bakeoff_raw(estimatedGpuMB=96.5), **REAL)
    assert report.measured.estimated_gpu_mb == 96.5
    assert "estimate" in perf.BakeoffMeasured.model_fields["estimated_gpu_mb"].description.lower()


def test_bakeoff_blades_must_be_a_positive_number(tmp_path) -> None:
    out = str(tmp_path / "x.json")
    assert perf.main(["--page", "bakeoff", "--out", out, "--blades", "0"]) == 2
