"""Optional Blender acceptance on the same portable scene and A3 fiducials."""

import base64
import json
import os
from pathlib import Path

import numpy as np
import pytest
from playwright.sync_api import sync_playwright

from slopepack.render_blender import render_blender
from tests.spatial_benchmark import build_benchmark

BLENDER = os.environ.get("SLOPEPACK_BLENDER")


@pytest.mark.optional_tool
@pytest.mark.skipif(not BLENDER, reason="set SLOPEPACK_BLENDER to the optional executable")
@pytest.mark.parametrize(
    ("engine", "camera"), [("eevee", "camera:overview"), ("cycles", "camera:eye-level")]
)
def test_blender_control_parity(tmp_path: Path, engine: str, camera: str) -> None:
    corpus = tmp_path / "corpus"
    site = build_benchmark(corpus, site_ids={"flat-development"})["sites"]["flat-development"]
    source = corpus / site["alternatives"]["B"]["manifest"]["path"]
    record = next(
        row for row in site["annotations"] if row["option"] == "B" and row["camera_id"] == camera
    )
    output = tmp_path / engine
    manifest_path = render_blender(
        source,
        camera,
        output,
        executable=Path(BLENDER),
        engine=engine,
        fiducials={"landmark": record["landmark"]["world"]},
    )
    manifest = json.loads(manifest_path.read_bytes())
    run = json.loads((output / "run.json").read_bytes())
    assert run["geometry_error_m"] <= 0.01
    actual = run["fiducials"]["landmark"]
    assert np.linalg.norm(np.subtract(actual[:2], record["landmark"]["pixel_depth"][:2])) <= 2
    ids = np.fromfile(output / "object-id.u32", dtype="<u4").reshape((400, 500))
    depth = np.fromfile(output / "depth.f32", dtype="<f4").reshape((400, 500))
    x, y = record["semantic_mask_probe"]["pixel"]
    labels = {item["code"]: item for item in manifest["objects"]}
    assert labels[ids[y, x]]["id"] == record["semantic_mask_probe"]["object_id"]
    assert depth[y, x] == pytest.approx(30 if engine == "eevee" else 16, abs=0.01)
    assert (output / "rgb.png").read_bytes() != (output / "clay.png").read_bytes()
    if camera == "camera:eye-level":
        # The actual wall top is at row 196.25. Compare the strong colour transition
        # recorded in Blender's RGB output with the first wall pixel in the BVH.
        expected_row = 196.25
        rgb = base64.b64encode((output / "rgb.png").read_bytes()).decode()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                page = browser.new_page(offline=True)
                pixels = page.evaluate(
                    """async src => {
                  const img = new Image();
                  img.src = 'data:image/png;base64,' + src;
                  await img.decode();
                  const canvas = document.createElement('canvas');
                  canvas.width = img.width;
                  canvas.height = img.height;
                  const context = canvas.getContext('2d');
                  context.drawImage(img, 0, 0);
                  return Array.from(context.getImageData(250, 192, 1, 10).data);
                }""",
                    rgb,
                )
            finally:
                browser.close()
        colors = np.asarray(pixels).reshape((-1, 4))[:, :3]
        transition = 193 + int(np.argmax(np.linalg.norm(np.diff(colors, axis=0), axis=1)))
        wall_code = ids[y, x]
        wall_start = int(np.flatnonzero(ids[:, 250] == wall_code)[0])
        assert abs(wall_start - expected_row) <= 2
        assert abs(transition - wall_start) <= 2
