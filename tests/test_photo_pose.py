"""Pose from point pairs, with exact answers from a synthetic camera (ADR 0026)."""

import math

import numpy as np
import pytest

from slopepack.photo_pose import Pair, gate_px, solve_pose
from tests.pose_helpers import EYE, POINTS, F, H, W, distance, project, true_forward

NOISE = [(0.3, -0.3), (-0.3, 0.3), (0.3, 0.3), (-0.3, -0.3), (0.3, -0.3), (-0.3, 0.3)]


def pairs(points=POINTS, shift=None) -> list[Pair]:
    out = []
    for k, p in enumerate(points):
        u, v = project(p)
        du, dv = (shift or {}).get(k, (0.0, 0.0))
        out.append(Pair(u + du, v + dv, p))
    return out


def forward_of(result) -> np.ndarray:
    right, up, forward = result.camera.basis()
    return forward


def test_gate_scales_with_the_long_side() -> None:
    assert gate_px(1600, 1200) == 10.0
    assert gate_px(4032, 3024) == pytest.approx(25.2)
    assert gate_px(1200, 1600) == 10.0


def test_six_parameters_recover_the_pose_exactly() -> None:
    got = solve_pose(pairs(), W, H, F)
    assert got.status == "inferred" and got.params == 6 and got.label == "illustrative"
    assert got.reason is None
    assert distance(got.camera.eye, EYE) < 1e-6
    assert np.linalg.norm(forward_of(got) - true_forward()) < 1e-9
    assert got.fit_rms_px < 1e-6
    assert got.held_out_px < 1e-4 and got.gate_px == 10.0


def test_seven_parameters_recover_the_focal_length() -> None:
    got = solve_pose(pairs(), W, H, None)
    assert got.status == "inferred" and got.params == 7
    f = H / 2 / np.tan(np.radians(got.camera.projection.vertical_fov_deg) / 2)
    assert f == pytest.approx(F, abs=1e-4)
    assert distance(got.camera.eye, EYE) < 1e-3


def test_half_a_pixel_of_noise_still_gives_an_inferred_pose() -> None:
    noisy = [
        Pair(pr.u + du, pr.v + dv, pr.point) for pr, (du, dv) in zip(pairs(), NOISE, strict=True)
    ]
    got = solve_pose(noisy, W, H, F)
    assert got.status == "inferred"
    assert 0 < got.fit_rms_px < 0.5
    assert got.held_out_px <= got.gate_px


def test_four_pairs_are_unknown() -> None:
    got = solve_pose(pairs(POINTS[:4]), W, H, F)
    assert got.status == "unknown" and got.camera is None and got.label == "illustrative"
    assert "at least 5" in got.reason


def test_five_collinear_pairs_are_unknown() -> None:
    line = [(k * 1.0, 2.0 * k, 0.5 * k) for k in range(5)]
    got = solve_pose(pairs(line), W, H, F)
    assert got.status == "unknown" and got.camera is None
    assert "collinear" in got.reason


COPLANAR = [(0, 0, 0), (6, 0, 0), (6, 4, 0), (0, 4, 0), (3, 2, 0), (1, 3, 0)]


def test_coplanar_points_with_unknown_focal_are_unknown() -> None:
    got = solve_pose(pairs(COPLANAR), W, H, None)
    assert got.status == "unknown" and got.camera is None and got.params == 7
    assert "coplanar" in got.reason


def test_coplanar_points_with_known_focal_are_inferred() -> None:
    got = solve_pose(pairs(COPLANAR), W, H, F)
    assert got.status == "inferred" and got.params == 6
    assert distance(got.camera.eye, EYE) < 1e-4
    assert got.fit_rms_px < 1e-6


def test_ultra_wide_is_unknown_before_any_fit() -> None:
    got = solve_pose(pairs(), W, H, F, ultra_wide=True)
    assert got.status == "unknown" and got.camera is None
    assert "ultra-wide" in got.reason


def test_one_pair_displaced_by_60_px_is_unknown_with_the_held_out_error() -> None:
    got = solve_pose(pairs(shift={2: (60.0, 0.0)}), W, H, F)
    assert got.status == "unknown" and got.camera is None
    assert got.held_out_px > 10.0
    assert got.reason == (f"held-out error {got.held_out_px:.1f} px exceeds {got.gate_px:.1f} px")


def test_a_non_finite_error_is_reported_as_none() -> None:
    from slopepack.photo_pose import PoseResult

    result = PoseResult("unknown", "x", None, 6, math.inf, math.nan, 10.0)
    assert result.fit_rms_px is None and result.held_out_px is None


def test_a_fitted_ultra_wide_focal_length_is_unknown() -> None:
    f = 13 * math.hypot(W, H) / math.hypot(36, 24)  # a 13 mm 35 mm-equivalent lens
    exact = [Pair(*project(p, f=f), p) for p in POINTS]
    got = solve_pose(exact, W, H, None)
    assert got.status == "unknown" and got.camera is None and got.params == 7
    assert got.reason == "ultra-wide focal length fitted: lens distortion is not modelled"


def test_a_26_mm_equivalent_fit_is_not_ultra_wide() -> None:
    f = 26 * math.hypot(W, H) / math.hypot(36, 24)
    exact = [Pair(*project(p, f=f), p) for p in POINTS]
    assert solve_pose(exact, W, H, None).status == "inferred"
