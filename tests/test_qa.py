"""Exact QA residuals on declared synthetic surfaces, with no network."""

import csv
import json
import math
import os
from pathlib import Path

import pytest
import rasterio
from typer.testing import CliRunner

from slopepack.cli import app
from slopepack.provenance import read_raster_sidecar
from slopepack.steps.clip import clip
from tests.conftest import make_plane_lot


def _invoke(lot, *args):
    return CliRunner().invoke(app, ["qa", "--lot", str(lot.root), *map(str, args)])


def _checkpoint_file(path, count=5):
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "x", "y", "height_m", "vertical_datum"])
        for i in range(count):
            writer.writerow(
                [f"station-{i}", 705002.5 + i, 5659002.5, 1000.25 - (i - 2) / 8, "CGVD2013"]
            )


def _report(lot):
    return json.loads((lot.work / "qa.json").read_text())


def test_absolute_checkpoint_exact_residuals_and_explicit_override(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    path = tmp_path / "checkpoints.csv"
    _checkpoint_file(path)

    result = _invoke(lot, "--checkpoints", path)
    assert result.exit_code == 0, result.output
    assert not (lot.root / "project.json").exists()
    measured = _report(lot)["classes"]["measured"]
    assert measured["n"] == 5 and measured["status"] == "fail"
    assert measured["mean_bias_m"] == -0.25
    assert measured["rmse_m"] == pytest.approx(math.sqrt(0.09375))
    assert measured["max_abs_m"] == measured["p95_abs_m"] == 0.5
    assert _report(lot)["classes"]["inferred"]["status"] == "unknown"

    result = _invoke(lot, "--checkpoints", path, "--record-sigma", "measured")
    assert result.exit_code == 0, result.output
    assert (lot.root / "project.json").is_file()
    assert read_raster_sidecar(lot.work / "dem.tif").cells["measured"].sigma_from == "assumed"
    assert not clip(lot)["skipped"]
    record = read_raster_sidecar(lot.work / "dem.tif").cells["measured"]
    assert record.sigma_from == "measured"
    assert record.sigma_v_m == pytest.approx(math.sqrt(0.09375))
    assert clip(lot)["skipped"]
    assert _invoke(lot, "--checkpoints", path).exit_code == 0
    reused = _report(lot)["classes"]["measured"]
    assert reused["status"] == "unknown" and "calibration" in reused["reason"]

    project = lot.root / "project.json"
    relative = Path(os.path.relpath(lot.work / "dem.tif"))
    assert _invoke(lot, "--checkpoints", path, "--surface", relative).exit_code == 0
    assert _report(lot)["classes"]["measured"]["status"] == "unknown"
    original = project.read_text()
    project.unlink()
    assert _invoke(lot, "--checkpoints", path).exit_code == 0
    assert _report(lot)["classes"]["measured"]["status"] == "unknown"
    project.write_text(original)
    edited = json.loads(project.read_text())
    edited["classes"]["measured"]["sigma_v_m"] = 1.5
    project.write_text(json.dumps(edited))
    with pytest.raises(ValueError, match="does not match its archived QA evidence"):
        clip(lot)


def test_four_checkpoints_never_pass_or_record_sigma(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    path = tmp_path / "four.csv"
    _checkpoint_file(path, count=4)
    assert _invoke(lot, "--against", path).exit_code == 0
    measured = _report(lot)["classes"]["measured"]
    assert measured["n"] == 4 and measured["status"] == "unknown"
    assert "five" in measured["reason"]
    rejected = _invoke(lot, "--checkpoints", path, "--record-sigma", "measured")
    assert rejected.exit_code != 0 and "five" in rejected.output
    assert not (lot.root / "project.json").exists()


def test_reference_dem_requires_vertical_datum_and_scores_both_classes(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    reference = tmp_path / "reference.tif"
    with rasterio.open(lot.work / "dem.tif") as tested:
        z = tested.read(1)
        valid = z != tested.nodata
        z[valid] -= 0.125
        with rasterio.open(reference, "w", **tested.profile) as dest:
            dest.write(z, 1)
    refused = _invoke(lot, "--against", reference)
    assert refused.exit_code != 0 and "vertical datum" in refused.output
    accepted = _invoke(lot, "--against", reference, "--against-datum", "CGVD2013")
    assert accepted.exit_code == 0, accepted.output
    for class_name in ("measured", "inferred"):
        result = _report(lot)["classes"][class_name]
        assert result["n"] >= 5
        assert result["mean_bias_m"] == result["rmse_m"] == result["p95_abs_m"] == 0.125
    with rasterio.open(reference, "r+") as dest:
        dest.update_tags(VERTICAL_DATUM="CGVD28")
    refusal = _invoke(lot, "--against", reference, "--against-datum", "CGVD2013")
    assert refusal.exit_code != 0 and "conflicting" in refusal.output


def test_coarse_reference_does_not_inflate_observation_count_and_honours_scale(
    lot, tmp_path
) -> None:
    import numpy as np
    from rasterio.transform import from_origin

    make_plane_lot(lot, a=0, b=0)
    reference = tmp_path / "coarse.tif"
    with rasterio.open(
        reference,
        "w",
        driver="GTiff",
        dtype="int16",
        width=2,
        height=2,
        count=1,
        crs="EPSG:2955",
        transform=from_origin(704985, 5659050, 30, 30),
    ) as dest:
        dest.write(np.full((2, 2), 199, dtype="int16"), 1)
        dest.scales = (0.5,)
        dest.offsets = (900.375,)
        dest.update_tags(VERTICAL_DATUM="CGVD2013")
    assert _invoke(lot, "--against", reference).exit_code == 0
    measured = _report(lot)["classes"]["measured"]
    assert measured["n"] > 5 and measured["n_reference_cells"] == 4
    assert measured["rmse_m"] == pytest.approx(0.125, abs=1e-12)
    assert measured["status"] == "unknown"

    with rasterio.open(reference, "r+") as dest:
        dest.set_band_unit(1, "ft")
    refused = _invoke(lot, "--against", reference)
    assert refused.exit_code != 0 and "metres" in refused.output


def test_tested_raster_tag_must_agree_with_sidecar(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    with rasterio.open(lot.work / "dem.tif", "r+") as dem:
        dem.update_tags(VERTICAL_DATUM="CGVD28")
    path = tmp_path / "points.csv"
    _checkpoint_file(path)
    result = _invoke(lot, "--checkpoints", path)
    assert result.exit_code != 0 and "mixed vertical datums" in result.output


def test_relative_template_refuses_missing_anchors(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    path = tmp_path / "tape.csv"
    path.write_text("id,set,tape_m_from_start,height_m_above_first_point\n1,front,0,0\n")
    result = _invoke(lot, "--checkpoints", path)
    assert result.exit_code != 0 and "anchors" in result.output


def test_relative_tape_recovers_exact_one_metre_shift(lot, tmp_path) -> None:
    make_plane_lot(lot, a=0, b=0)
    x0, y0 = 705002.5, 5659002.5
    with rasterio.open(lot.work / "dem.tif", "r+") as dem:
        z = dem.read(1)
        for col in range(dem.width):
            x, _ = dem.xy(0, col)
            z[z[:, col] != dem.nodata, col] = 1000 + (x - x0) ** 2 / 8
        dem.write(z, 1)
    path = tmp_path / "tape.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "set", "tape_m_from_start", "height_m_above_first_point"])
        for d in range(6):
            writer.writerow([f"C{d}", "front", d, ((d + 1) ** 2 - 1) / 8])
    anchors = tmp_path / "anchors.json"
    anchors.write_text(
        json.dumps(
            {
                "front": {
                    "x": x0,
                    "y": y0,
                    "bearings_deg": {f"C{d}": 90 for d in range(1, 6)},
                    "max_shift_m": 2,
                    "shift_step_m": 0.25,
                },
            }
        )
    )
    result = _invoke(lot, "--checkpoints", path, "--anchors", anchors)
    assert result.exit_code == 0, result.output
    front = _report(lot)["sets"]["front"]
    assert front["nominal"]["mean_bias_m"] == -0.75
    assert front["nominal"]["rmse_m"] == pytest.approx(math.sqrt(11) / 4)
    assert front["nominal"]["p95_abs_m"] == 1.25
    assert front["best_fit"]["shift_m"] == 1
    assert front["best_fit"]["rmse_m"] == 0
    assert front["best_fit"]["status"] == "unknown"
    assert not (lot.root / "project.json").exists()


def test_override_refuses_changed_surface(lot, tmp_path) -> None:
    from slopepack.project import ProjectConfig

    make_plane_lot(lot, a=0, b=0)
    path = tmp_path / "checkpoints.csv"
    _checkpoint_file(path)
    assert _invoke(lot, "--against", path, "--record-sigma", "measured").exit_code == 0
    config = ProjectConfig.load(lot.project_yaml)
    config.dem.buffer_m = 7
    config.save(lot.project_yaml)
    with pytest.raises(ValueError, match="does not match this DEM and mask"):
        clip(lot)
    assert not (lot.work / "dem.tif.provenance.json").exists()


def test_cgvd28_checkpoints_are_converted_before_comparison(lot, tmp_path, monkeypatch) -> None:
    from slopepack.steps import qa

    make_plane_lot(lot, a=0, b=0)
    path = tmp_path / "checkpoint.csv"
    path.write_text("id,x,y,height_m,vertical_datum\nQ1,705002.5,5659002.5,999.875,CGVD28\n")
    calls = []

    def known_grid(x, y, z, src_crs):
        calls.append((x.tolist(), y.tolist(), z.tolist(), src_crs))
        return z + 0.125

    monkeypatch.setattr(qa, "cgvd28_to_cgvd2013", known_grid)
    assert _invoke(lot, "--checkpoints", path).exit_code == 0
    assert calls == [([705002.5], [5659002.5], [999.875], "EPSG:2955")]
    (sample,) = _report(lot)["samples"]
    assert sample["reference_cgvd2013_m"] == 1000
    assert sample["error_m"] == 0
