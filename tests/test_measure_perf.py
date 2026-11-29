"""T12 measurement harness: schema, exact budget logic and the no-fabricated-pass rule."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

from slopepack import gdalcli
from slopepack.cli import VIEWER_HTML
from tests.conftest import make_plane_lot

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
        orbit_fps=29.9,
    )
    got = _by_id_map(perf.evaluate_budgets(m, _host(), "phone"))
    assert got["pack_size"].status == "fail" and got["pack_size"].limit == 15_000_000
    assert got["first_render"].status == "pass" and got["first_render"].limit == 5.0
    assert got["orbit_fps"].status == "fail" and got["orbit_fps"].limit == 30.0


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
    lock_before = lot.lock.read_text()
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

    assert report.dataset_id == "lot-001"
    assert "EXAMPLE ST" not in text and str(lot.root) not in text  # no address, no path
    assert report.timestamp_utc.endswith("Z")
    assert report.host.ci is True

    cold = [s.step for s in report.pipeline.cold]
    assert cold == ["clip", "derive", "package"]  # check: no options.gpkg in this lot
    assert [s.step for s in report.pipeline.warm] == cold
    assert not any(s.skipped for s in report.pipeline.cold)
    assert all(s.skipped for s in report.pipeline.warm)  # project.lock skip logic
    assert {"resolve", "dem"} <= set(report.pipeline.not_timed)

    pack_dir = lot.pack  # the original lot is not touched
    assert lot.lock.read_text() == lock_before and not (pack_dir / "index.html").exists()
    assert report.pack.bytes_total == sum(report.pack.files.values())
    assert "index.html" in report.pack.files and report.pack.profile == "without_scan"

    assert report.render.first_render_ms_cold is not None
    assert report.render.orbit is not None and report.render.orbit.frames > 0
    assert report.render.input_latency["orbit"].samples > 0
    assert report.render.input_latency["pan"].p95_ms >= 0

    budgets = {b.id: b for b in report.budgets}
    assert budgets["pack_size"].status == "pass"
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
    assert report.studio.plan_drawing is not None and report.studio.plan_drawing.samples >= 100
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
    for b in report.budgets:
        if b.id in {"first_render", "orbit_fps", "latency_orbit", "latency_pan"}:
            assert b.status == "unknown" and "emulat" in b.reason
            assert b.device_class == "phone"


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
