"""Run the deterministic renderer bake-off on matched synthetic scene revisions."""

import argparse
import base64
import json
import math
import platform
import re
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
from playwright.sync_api import sync_playwright

from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes, prepare_render, read_asset
from slopepack.scene_contract import AssetRef
from tests.spatial_benchmark import build_benchmark

CASES = (
    ("flat-development", "A", "overview"),
    ("flat-development", "B", "eye-level"),
    ("flat-development", "B", "oblique"),
    ("wide-step-held-out", "A", "overview"),
    ("wide-step-held-out", "B", "eye-level"),
    ("wide-step-held-out", "B", "oblique"),
)
MODES = ("three", "eevee", "cycles-cpu", "cycles-metal")
_BINDING = ("source_manifest_sha256", "revision_sha256", "camera_sha256", "width_px", "height_px")


def read_bundle(path: Path) -> tuple[dict, dict[str, bytes]]:
    manifest = json.loads(path.read_bytes())
    files = {
        key: read_asset(path.parent.resolve(), AssetRef(path=entry["file"], sha256=entry["sha256"]))
        for key, entry in manifest["passes"].items()
    }
    return manifest, files


def compare(baseline: Path, candidate: Path, annotation: dict, expected: dict) -> dict[str, Any]:
    ref, ref_bytes = read_bundle(baseline)
    got, data = read_bundle(candidate)
    if any(ref.get(key) != expected[key] or got.get(key) != expected[key] for key in _BINDING):
        raise ValueError("renderer bundle revision or camera mismatch")
    if ref["objects"] != got["objects"]:
        raise ValueError("renderer object code mapping mismatch")
    width, height = expected["width_px"], expected["height_px"]
    shape = height, width
    rid = np.frombuffer(ref_bytes["object_id"], dtype="<u4").reshape(shape)
    cid = np.frombuffer(data["object_id"], dtype="<u4").reshape(shape)
    palette = np.asarray([0] + [item["semantic_code"] for item in got["objects"]], dtype="<u2")
    for artifact, ids in ((ref_bytes, rid), (data, cid)):
        flags = np.frombuffer(artifact["valid"], dtype="u1").reshape(shape)
        semantic = np.frombuffer(artifact["semantic_id"], dtype="<u2").reshape(shape)
        if not np.array_equal(flags, ids != 0) or not np.array_equal(semantic, palette[ids]):
            raise ValueError("renderer bundle validity or semantic pass mismatch")
    ref_depth = np.frombuffer(ref_bytes["depth"], dtype="<f4").reshape(shape)
    dep = np.frombuffer(data["depth"], dtype="<f4").reshape(shape)
    ref_edge = np.frombuffer(ref_bytes["edges"], dtype="u1").reshape(shape) != 0
    edges = np.frombuffer(data["edges"], dtype="u1").reshape(shape) != 0
    interior = (rid == cid) & (rid != 0) & ~ref_edge & ~edges
    if not np.any(interior):
        raise ValueError("renderer bundles have no shared valid interior pixels")
    error = np.abs(ref_depth[interior] - dep[interior])
    if not np.isfinite(error).all():
        raise ValueError("renderer bundle has invalid depth inside its object mask")
    x, y = annotation["semantic_mask_probe"]["pixel"]
    reference_id = annotation["semantic_mask_probe"]["object_id"]
    codes = {row["code"]: row for row in got["objects"]}
    probe = codes.get(int(cid[y, x]))
    union = np.count_nonzero(ref_edge | edges)
    return {
        "probe_expected": reference_id,
        "probe_observed": probe["id"] if probe else None,
        "probe_match": bool(probe and probe["id"] == reference_id),
        "common_interior_pixels": int(interior.sum()),
        "max_interior_depth_disagreement_m": float(error.max()),
        "pixel_object_agreement": float((cid == rid).mean()),
        "validity_agreement": float(((cid != 0) == (rid != 0)).mean()),
        "edge_iou": float(np.count_nonzero(ref_edge & edges) / union) if union else None,
        "protected_visible": [
            row["id"] for code, row in codes.items() if row["protected"] and code in cid
        ],
    }


def _invoke(
    scene: Path, camera: str, output: Path, mode: str, blender: Path, fiducial: list[float]
) -> dict:
    args = [sys.executable, "-m"]
    if mode == "three":
        args.extend(["slopepack.render_three", str(scene)])
    else:
        args.extend(
            [
                "slopepack.render_blender",
                str(scene),
                "--blender",
                str(blender),
                "--engine",
                "eevee" if mode == "eevee" else "cycles",
                "--device",
                {"eevee": "default", "cycles-cpu": "cpu", "cycles-metal": "METAL"}[mode],
            ]
        )
    args.extend(["--camera", camera, "--output", str(output)])
    points = output.with_suffix(".fiducials.json")
    points.write_bytes(json_bytes({"primary": fiducial}))
    args.extend(["--fiducials", str(points)])
    timer = Path("/usr/bin/time")
    system = platform.system()
    time_flags = ["-l"] if system == "Darwin" else ["-f", "rss-kib=%M"]
    command = [str(timer), *time_flags, *args] if timer.is_file() else args
    started = perf_counter()
    result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    elapsed = perf_counter() - started
    if result.returncode:
        raise RuntimeError(f"{mode} render failed: {result.stderr[-1800:]}")
    memory = re.search(
        r"(\d+)\s+maximum resident set size" if system == "Darwin" else r"rss-kib=(\d+)",
        result.stderr,
    )
    return {
        "elapsed_s": elapsed,
        "adapter_peak_rss_bytes": int(memory[1]) * (1 if system == "Darwin" else 1024)
        if memory
        else None,
        "renderer_run": json.loads((output / "run.json").read_bytes()),
    }


def _contact(path: Path, images: list[tuple[str, Path]]) -> None:
    figures = []
    for label, source in images:
        data = base64.b64encode(source.read_bytes()).decode()
        figures.append(
            f'<figure><img src="data:image/png;base64,{data}">'
            f"<figcaption>{label}</figcaption></figure>"
        )
    css = (
        "body{margin:0;background:white;color:#202422;font:13px sans-serif;display:grid;"
        "grid-template-columns:repeat(4,240px);gap:8px}figure{margin:0}"
        "img{width:240px;height:192px;display:block}figcaption{padding:5px}"
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 984, "height": 450}, offline=True)
            page.set_content(f"<style>{css}</style>" + "".join(figures))
            page.screenshot(path=path, full_page=True)
        finally:
            browser.close()


def run(output: Path, blender: Path, *, metal: bool = False) -> dict:
    output = output.resolve()
    output.mkdir()
    corpus = output / "corpus"
    index = build_benchmark(corpus, site_ids={row[0] for row in CASES})
    scorecard = {
        "version": 1,
        "cases": [],
        "timing_scope": "fresh child process; repeat with warmed OS caches",
    }
    images = []
    for ordinal, (site_id, option, view) in enumerate(CASES):
        site = index["sites"][site_id]
        camera = f"camera:{view}"
        source = corpus / site["alternatives"][option]["manifest"]["path"]
        annotation = next(
            row
            for row in site["annotations"]
            if row["option"] == option and row["camera_id"] == camera
        )
        fixture_point = annotation["landmark"]["world"]
        _, expected = prepare_render(source, camera)
        rows = []
        for mode in MODES if metal else MODES[:-1]:
            label = f"{ordinal}-{mode}"
            target = output / label
            measured = _invoke(source, camera, target, mode, blender, fixture_point)
            metrics = compare(
                output / f"{ordinal}-three" / "render.json",
                target / "render.json",
                annotation,
                expected,
            )
            actual = measured["renderer_run"]["fiducials"]["primary"]
            metrics["fiducial_error_px"] = math.dist(
                actual[:2], annotation["landmark"]["pixel_depth"][:2]
            )
            metrics["geometry_error_m"] = measured["renderer_run"]["geometry_error_m"]
            warm = None
            render_index, _ = read_bundle(target / "render.json")
            if ordinal == 0:
                repeated = output / f"{label}-repeat"
                warm = _invoke(source, camera, repeated, mode, blender, fixture_point)
                repeat_index, _ = read_bundle(repeated / "render.json")
                if any(render_index[key] != repeat_index[key] for key in _BINDING):
                    raise ValueError("repeat bound to the wrong render inputs")
                differences = [
                    key
                    for key, artifact in render_index["passes"].items()
                    if artifact != repeat_index["passes"].get(key)
                ]
                warm["changed_passes"] = differences
                if set(differences) - {"rgb", "clay"}:
                    raise ValueError("repeat changed one or more control passes")
            if ordinal in (1, 5):
                images.append((f"{site_id} / {view} / {mode}", target / "rgb.png"))
            row = {
                "mode": mode,
                "render": label + "/render.json",
                "first": measured,
                "repeat": warm,
                "metrics": metrics,
                "pass_sha256": {
                    k: value["sha256"]
                    for k, value in json.loads((target / "render.json").read_bytes())[
                        "passes"
                    ].items()
                },
            }
            rows.append(row)
        scorecard["cases"].append(
            {
                "site": site_id,
                "split": site["split"],
                "option": option,
                "camera": camera,
                "binding": {key: expected[key] for key in _BINDING},
                "rows": rows,
            }
        )
    _contact(output / "contact.png", images)
    scorecard["contact_sha256"] = content_sha256(output / "contact.png")
    (output / "scorecard.json").write_bytes(json_bytes(scorecard))
    return scorecard


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--metal", action="store_true")
    args = parser.parse_args()
    run(args.output, args.blender, metal=args.metal)


if __name__ == "__main__":
    main()
