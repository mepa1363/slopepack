"""Independent checks of the frozen spatial benchmark truth."""

import json
from math import radians, tan
from pathlib import Path

import numpy as np
import pytest
import rasterio

from slopepack.qa_calibration import content_sha256
from slopepack.scene_contract import Geometry, SceneManifest, project_to_local, project_to_pixel
from tests import spatial_benchmark
from tests.spatial_benchmark import CORPUS_PATH, build_benchmark


@pytest.fixture(scope="module")
def benchmark(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("synthetic-benchmark") / "corpus"
    index = build_benchmark(root)
    return root, index, json.loads(CORPUS_PATH.read_bytes())


def _ray_hit(
    triangles: np.ndarray,
    start: np.ndarray,
    direction: np.ndarray,
) -> float:
    """Nearest positive ray/triangle hit (double-sided Möller–Trumbore)."""
    a, b, c = np.moveaxis(triangles, 1, 0)
    ab, ac = b - a, c - a
    h = np.cross(direction, ac)
    determinant = np.einsum("ij,ij->i", ab, h)
    nonparallel = np.abs(determinant) > 1e-10
    factor = np.divide(1, determinant, out=np.zeros_like(determinant), where=nonparallel)
    q = start - a
    u = factor * np.einsum("ij,ij->i", q, h)
    w = np.cross(q, ab)
    v = factor * (w @ direction)
    distance = factor * np.einsum("ij,ij->i", ac, w)
    valid = nonparallel & (u >= -1e-8) & (v >= -1e-8) & (u + v <= 1 + 1e-8) & (distance > 0)
    return float(distance[valid].min(initial=np.inf))


def _read_asset(path, ref):
    asset = path.parent / ref.path
    assert content_sha256(asset) == ref.sha256
    return asset


def _pixel_ray(camera, column, row):
    right, up, forward = camera.basis()
    u = (column + 0.5 - camera.width_px / 2) / (camera.height_px / 2)
    v = (camera.height_px / 2 - row - 0.5) / (camera.height_px / 2)
    offset = u * right + v * up
    if camera.projection.type == "orthographic":
        return np.asarray(camera.eye) + offset * camera.projection.vertical_span_m / 2, forward
    vector = forward + offset * tan(radians(camera.projection.vertical_fov_deg) / 2)
    return np.asarray(camera.eye), vector / np.linalg.norm(vector)


def test_benchmark_cameras_landmarks_masks_and_option_checks(benchmark) -> None:
    root, index, truth = benchmark
    assert index["corpus_sha256"] == content_sha256(CORPUS_PATH)
    assert len(index["sites"]) == 4
    baseline_path = CORPUS_PATH.with_name("geometry-sha256-v1.json")
    expected_digests = json.loads(baseline_path.read_bytes())["geometry_sha256"]
    assert {
        site_id: {
            selection: artifact["geometry_sha256"]
            for selection, artifact in site["alternatives"].items()
        }
        for site_id, site in index["sites"].items()
    } == expected_digests
    assert {item["split"] for item in index["sites"].values()} == {"development", "held-out"}
    assert sum(len(site["annotations"]) for site in truth["sites"]) == 24
    answers = set()
    for site in truth["sites"]:
        actual = index["sites"][site["id"]]
        assert actual["split"] == site["split"]
        for alternative in ("A", "B"):
            scene_ref = actual["alternatives"][alternative]["manifest"]
            path = root / scene_ref["path"]
            assert content_sha256(path) == scene_ref["sha256"]
            scene = SceneManifest.model_validate_json(path.read_bytes())
            assert [scene.origin.e, scene.origin.n, scene.origin.h] == site["origin"]
            assert set(actual["alternatives"][alternative]["camera_ids"]) == {
                camera["id"] for camera in site["cameras"]
            }
            checks = json.loads(_read_asset(path, scene.design.checks).read_bytes())
            walls = next(row for row in checks["options"] if row["option"] == alternative)["walls"]
            expected = site["checks"][alternative]
            assert [row["max_height_m"]["value"] for row in walls] == expected["wall_heights_m"]
            assert [row["permit"] for row in walls] == expected["permits"]
            assert [row["length_m"]["value"] for row in walls] == expected["wall_lengths_m"]
            assert [row["combined_height_m"]["value"] for row in walls] == expected[
                "combined_heights_m"
            ]
            meshes = {}
            for item in scene.objects:
                if item.geometry is not None:
                    asset = _read_asset(path, item.visible_geometry or item.geometry)
                    meshes[item.id] = Geometry.model_validate_json(asset.read_bytes())
            ground = next(obj for obj in scene.objects if obj.kind == "terrain")
            canonical = Geometry.model_validate_json(
                _read_asset(path, ground.geometry).read_bytes()
            )
            vertices = set(canonical.vertices)
            for world in site["accepted_height_probes"]:
                assert project_to_local(tuple(world), scene.origin) in vertices
            for mask in site["masks"]["protected"]:
                keep = next(obj for obj in scene.objects if obj.id == mask["object_id"])
                assert keep.protected
                coordinates = np.array(meshes[keep.id].vertices)
                observed = [*coordinates[:, :2].min(axis=0), *coordinates[:, :2].max(axis=0)]
                assert observed == mask["plan_bounds"]
            status = next(mask for mask in scene.surface_masks if mask.role == "surface_status")
            with rasterio.open(_read_asset(path, status.asset)) as raster:
                for probe in site["masks"]["ground_status_probes"]:
                    loc = (scene.origin.e + probe["local"][0], scene.origin.n + probe["local"][1])
                    (value,) = next(raster.sample([loc]))
                    assert value == status.classes[probe["class"]]
            triangles = {
                key: np.array(mesh.vertices)[np.array(mesh.indices).reshape(-1, 3)]
                for key, mesh in meshes.items()
                if mesh.primitive == "triangles"
            }
            annotations = [row for row in site["annotations"] if row["option"] == alternative]
            assert len(annotations) == 3
            for annotation in annotations:
                mark = annotation["landmark"]
                camera = next(cam for cam in scene.cameras if cam.id == annotation["camera_id"])
                local = np.array(project_to_local(tuple(mark["world"]), scene.origin))
                assert project_to_pixel(tuple(local), camera) == pytest.approx(mark["pixel_depth"])
                if camera.projection.type == "perspective":
                    start = np.asarray(camera.eye)
                else:
                    forward = np.subtract(camera.target, camera.eye)
                    start = local - forward / np.linalg.norm(forward) * mark["pixel_depth"][2]
                delta = local - start
                distance = np.linalg.norm(delta)
                direction = delta / distance
                hits = {
                    item_id: _ray_hit(faces, start, direction)
                    for item_id, faces in triangles.items()
                }
                front = min(hits, key=hits.get)
                assert front == mark["first_visible_id"], (site["id"], alternative, camera.id)
                if mark["visibility"] == "visible":
                    assert hits[front] == pytest.approx(distance)
                else:
                    assert hits[front] < distance
                    assert hits[mark["target_id"]] == pytest.approx(distance)
                probe = annotation["semantic_mask_probe"]
                mask_origin, mask_ray = _pixel_ray(camera, *probe["pixel"])
                mask_hits = {
                    item_id: _ray_hit(faces, mask_origin, mask_ray)
                    for item_id, faces in triangles.items()
                }
                closest = min(mask_hits, key=mask_hits.get)
                assert mask_hits[closest] != np.inf
                assert closest == probe["object_id"], (site["id"], alternative, camera.id)
                signature = (alternative, camera.id, *probe["pixel"])
                assert signature not in answers
                answers.add(signature)


def test_benchmark_rebuild_hashes_and_failed_edit(benchmark, tmp_path: Path) -> None:
    _, index, _ = benchmark
    original = index["sites"]["flat-development"]
    replay = build_benchmark(tmp_path / "repeat", site_ids={"flat-development"})
    assert replay["sites"]["flat-development"] == original
    assert replay["invalid_edit"] == index["invalid_edit"]
    assert replay["invalid_edit"]["status"] == "rejected"
    assert replay["invalid_edit"]["accepted_assets_unchanged"] is True
    assert replay["environment"]["architecture"]


def test_benchmark_target_can_be_retried_after_failure(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "retry"

    def fail(*args, **kwargs):
        raise RuntimeError("fixture setup failed")

    with monkeypatch.context() as patch:
        patch.setattr(spatial_benchmark, "_make_lot", fail)
        with pytest.raises(RuntimeError, match="fixture setup failed"):
            build_benchmark(root, site_ids={"wide-step-held-out"})
    assert not root.exists()
    build_benchmark(root, site_ids={"wide-step-held-out"})
    assert (root / "benchmark.json").exists()
