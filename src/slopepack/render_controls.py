"""Shared portable input and per-pixel control artifact contract."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from slopepack.scene_contract import AssetRef, Camera, Geometry, SceneManifest


def json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def read_asset(root: Path, asset: AssetRef) -> bytes:
    path = (root / asset.path).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"asset escapes the scene bundle: {asset.path}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != asset.sha256:
        raise ValueError(f"asset digest mismatch: {asset.path}")
    return data


def prepare_render(manifest_path: Path, camera_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    source = manifest_path.read_bytes()
    scene = SceneManifest.model_validate_json(source)
    camera = next((cam for cam in scene.cameras if cam.id == camera_id), None)
    if camera is None:
        raise ValueError(f"unknown camera: {camera_id}")
    camera: Camera
    root = manifest_path.parent.resolve()
    camera_data = camera.model_dump(mode="json")
    eligible = [item for item in scene.objects if item.geometry is not None]
    semantics = {kind: i for i, kind in enumerate(sorted({item.kind for item in eligible}), 1)}
    objects, geometry = [], []
    for code, item in enumerate(sorted(eligible, key=lambda obj: obj.id), 1):
        asset = item.visible_geometry or item.geometry
        assert asset is not None
        mesh = Geometry.model_validate_json(read_asset(root, asset))
        info = {
            "code": code,
            "id": item.id,
            "kind": item.kind,
            "role": item.role,
            "protected": item.protected,
            "semantic_code": semantics[item.kind],
        }
        objects.append(info)
        geometry.append(info | mesh.model_dump(mode="json"))
    payload = {"camera": camera_data, "objects": geometry}
    metadata = {
        "version": 1,
        "source_manifest_sha256": hashlib.sha256(source).hexdigest(),
        "accepted_surface_sha256": scene.accepted_surface_sha256,
        "revision_sha256": hashlib.sha256(
            json_bytes(
                {
                    "accepted_surface_sha256": scene.accepted_surface_sha256,
                    "design": scene.design.model_dump(mode="json") if scene.design else None,
                }
            )
        ).hexdigest(),
        "camera_id": camera_id,
        "camera_sha256": hashlib.sha256(json_bytes(camera_data)).hexdigest(),
        "width_px": camera.width_px,
        "height_px": camera.height_px,
        "objects": objects,
    }
    return payload, metadata


def save_controls(
    folder: Path,
    metadata: dict[str, Any],
    rgb: bytes,
    clay: bytes,
    ids: np.ndarray,
    depth: np.ndarray,
) -> Path:
    shape = metadata["height_px"], metadata["width_px"]
    ids = np.asarray(ids, dtype="<u4").reshape(shape)
    depth = np.asarray(depth, dtype="<f4").reshape(shape)
    palette = np.asarray([0] + [item["semantic_code"] for item in metadata["objects"]], dtype="<u2")
    if ids.max() >= len(palette):
        raise ValueError("renderer emitted an unknown object ID")
    valid = ids != 0
    if not np.all(np.isfinite(depth[valid]) & (depth[valid] > 0)):
        raise ValueError("renderer emitted invalid depth on a visible object")
    depth = np.where(valid, depth, np.float32(np.nan)).astype("<f4")
    semantics = palette[ids]
    edges = np.zeros(shape, dtype="u1")
    for a, b, sa, sb, da, db in (
        (edges[:-1], edges[1:], semantics[:-1], semantics[1:], depth[:-1], depth[1:]),
        (
            edges[:, :-1],
            edges[:, 1:],
            semantics[:, :-1],
            semantics[:, 1:],
            depth[:, :-1],
            depth[:, 1:],
        ),
    ):
        edge = (sa != sb) | (np.abs(da - db) > 0.20)
        a |= edge
        b |= edge
    artifacts = {
        "rgb": ("rgb.png", "sRGB PNG", rgb),
        "clay": ("clay.png", "sRGB PNG", clay),
        "object_id": ("object-id.u32", "little-endian uint32", ids.tobytes()),
        "semantic_id": ("semantic-id.u16", "little-endian uint16", semantics.tobytes()),
        "depth": ("depth.f32", "little-endian float32 axial metres", depth.tobytes()),
        "valid": ("valid.u8", "uint8 0 invalid 1 valid", valid.astype("u1").tobytes()),
        "edges": ("edges.u8", "uint8 0 clear 1 edge", edges.tobytes()),
    }
    passes = {}
    for name, (file, encoding, data) in artifacts.items():
        (folder / file).write_bytes(data)
        passes[name] = {
            "file": file,
            "encoding": encoding,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    path = folder / "render.json"
    path.write_bytes(json_bytes(metadata | {"pixel_origin": "top-left", "passes": passes}))
    return path
