"""Check the portable Three.js passes against independent corpus answers."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from slopepack.qa_calibration import content_sha256
from slopepack.render_controls import json_bytes
from slopepack.render_three import THREE_SCRIPT, render_three
from tests.spatial_benchmark import CORPUS_PATH, build_benchmark

pytestmark = [
    pytest.mark.viewer,
    pytest.mark.skipif(not THREE_SCRIPT.is_file(), reason="run npm run build:spatial first"),
]


def test_committed_goldens_match_the_index() -> None:
    folder = CORPUS_PATH.parents[1] / "three-v1"
    index = json.loads((folder / "goldens.json").read_bytes())
    for label, record in index.items():
        for mode in ("rgb", "clay"):
            assert (
                content_sha256(folder / f"{label}-{mode}.png") == record["passes"][mode]["sha256"]
            )


def test_three_controls_match_real_projection_and_occlusion(tmp_path: Path) -> None:
    root = tmp_path / "corpus"
    site_id = "flat-development"
    data = build_benchmark(root, site_ids={site_id})["sites"][site_id]
    scene_file = root / data["alternatives"]["B"]["manifest"]["path"]
    outputs = {}
    for camera in ("camera:eye-level", "camera:overview"):
        path = render_three(scene_file, camera, tmp_path / camera.replace(":", "-"))
        manifest = json.loads(path.read_bytes())
        assert manifest["source_manifest_sha256"] == content_sha256(scene_file)
        assert manifest["camera_id"] == camera
        assert manifest["backend"]["adapter_sha256"] == content_sha256(THREE_SCRIPT)
        assert len(manifest["revision_sha256"]) == 64
        assert (manifest["width_px"], manifest["height_px"]) == (500, 400)
        for record in manifest["passes"].values():
            assert content_sha256(path.parent / record["file"]) == record["sha256"]
        ids = np.fromfile(path.parent / "object-id.u32", dtype="<u4").reshape((400, 500))
        depth = np.fromfile(path.parent / "depth.f32", dtype="<f4").reshape((400, 500))
        valid = np.fromfile(path.parent / "valid.u8", dtype="u1").reshape((400, 500))
        semantics = np.fromfile(path.parent / "semantic-id.u16", dtype="<u2").reshape((400, 500))
        ids_by_code = {item["code"]: item for item in manifest["objects"]}
        fixture = next(
            row
            for row in data["annotations"]
            if row["camera_id"] == camera and row["option"] == "B"
        )
        probe = fixture["semantic_mask_probe"]
        x, y = probe["pixel"]
        item = ids_by_code[ids[y, x]]
        assert item["id"] == probe["object_id"]
        assert ids_by_code[ids[y, x]]["semantic_code"] == semantics[y, x]
        assert depth[y, x] == pytest.approx(16 if "eye-level" in camera else 30, abs=0.01)
        assert np.array_equal(valid.astype(bool), ids != 0)
        assert np.array_equal(np.isfinite(depth), valid.astype(bool))
        assert not valid[0, 0]
        assert (path.parent / "rgb.png").read_bytes().startswith(b"\x89PNG")
        assert (path.parent / "rgb.png").read_bytes() != (path.parent / "clay.png").read_bytes()
        assert any(code in ids for code, item in ids_by_code.items() if item["protected"])
        outputs[camera] = manifest["passes"]
    again = render_three(scene_file, "camera:overview", tmp_path / "repeat")
    assert json.loads(again.read_bytes())["passes"] == outputs["camera:overview"]


def test_three_refuses_unknown_camera_without_publishing(tmp_path: Path) -> None:
    source = CORPUS_PATH.parents[1] / "scene-v1.json"
    output = tmp_path / "refused"
    with pytest.raises(ValueError, match="unknown camera"):
        render_three(source, "camera:missing", output)
    assert not output.exists()


def test_coplanar_grade_overlay_has_precedence_and_preserves_depth(tmp_path: Path) -> None:
    fixtures = CORPUS_PATH.parents[1]
    scene = json.loads((fixtures / "scene-v1.json").read_bytes())
    terrain = scene["objects"][0]
    shutil.copyfile(fixtures / terrain["geometry"]["path"], tmp_path / terrain["geometry"]["path"])
    mesh = tmp_path / "patch.json"
    mesh.write_bytes(
        json_bytes(
            {
                "primitive": "triangles",
                "vertices": [[0, 0, 0], [2, 0, 0], [0, 2, 0]],
                "indices": [0, 1, 2],
            }
        )
    )
    scene["design"]["selection"] = "garden"
    del scene["design"]["deck_depth_m"]
    scene["objects"] = [
        terrain,
        {
            "id": "exploration:planting",
            "kind": "planting",
            "role": "proposed",
            "provenance": ["concept.design", "ground.measured"],
            "geometry": {"path": mesh.name, "sha256": content_sha256(mesh)},
        },
    ]
    source = tmp_path / "scene.json"
    source.write_bytes(json_bytes(scene))
    output = tmp_path / "render"
    manifest = json.loads(render_three(source, "camera:plan", output).read_bytes())
    ids = np.fromfile(output / "object-id.u32", dtype="<u4").reshape((400, 800))
    depth = np.fromfile(output / "depth.f32", dtype="<f4").reshape((400, 800))
    tags = {item["code"]: item["id"] for item in manifest["objects"]}
    assert tags[ids[190, 410]] == "exploration:planting"
    assert tags[ids[190, 450]] == "terrain:accepted"
    assert depth[190, 410] == depth[190, 450] == 10
