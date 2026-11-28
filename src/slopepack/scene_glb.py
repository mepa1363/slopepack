"""Write slopepack's indexed, local-metric geometry as a glTF 2.0 binary."""

import json
import struct
from typing import Any

import numpy as np

from slopepack.scene_contract import Geometry


def write_glb(objects: list[tuple[str, Geometry]]) -> bytes:
    """Encode positions in Three/glTF axes, checking local float32 transport error."""
    blob = bytearray()
    views: list[dict[str, int]] = []
    accessors: list[dict[str, Any]] = []
    meshes = []
    nodes = []

    def view(data: np.ndarray, target: int) -> int:
        views.append(
            {
                "buffer": 0,
                "byteOffset": len(blob),
                "byteLength": data.nbytes,
                "target": target,
            }
        )
        blob.extend(data.tobytes())
        return len(views) - 1

    for object_id, geometry in objects:
        east, north, up = np.asarray(geometry.vertices, dtype=np.float64).T
        xyz = np.column_stack((east, up, -north))
        positions = xyz.astype("<f4")
        if (
            not np.isfinite(positions).all()
            or np.max(np.linalg.norm(xyz - positions, axis=1)) > 0.01
        ):
            raise ValueError(f"{object_id}: float32 GLB position exceeds 1 cm tolerance")
        indices = np.asarray(geometry.indices, dtype="<u4")
        position_index = len(accessors)
        accessors.extend(
            [
                {
                    "bufferView": view(positions, 34962),
                    "componentType": 5126,
                    "count": len(positions),
                    "type": "VEC3",
                    "min": positions.min(axis=0).tolist(),
                    "max": positions.max(axis=0).tolist(),
                },
                {
                    "bufferView": view(indices, 34963),
                    "componentType": 5125,
                    "count": len(indices),
                    "type": "SCALAR",
                },
            ]
        )
        primitive = {
            "attributes": {"POSITION": position_index},
            "indices": position_index + 1,
            "mode": 4 if geometry.primitive == "triangles" else 1,
            "material": 0,
        }
        nodes.append({"name": object_id, "mesh": len(meshes), "extras": {"object_id": object_id}})
        meshes.append({"primitives": [primitive]})

    document = {
        "asset": {"version": "2.0", "generator": "slopepack portable scene v1"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": [{"doubleSided": True}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    header = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    return b"".join(
        (
            struct.pack("<4sII", b"glTF", 2, 28 + len(header) + len(blob)),
            struct.pack("<I4s", len(header), b"JSON"),
            header,
            struct.pack("<I4s", len(blob), b"BIN\0"),
            blob,
        )
    )
