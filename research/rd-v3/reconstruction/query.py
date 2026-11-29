"""Read-only queries over registered synthetic triangle fixtures. ENU in metres."""

import argparse
import json
import struct
from functools import lru_cache

import numpy as np
from controls import HERE, sha


def park_mesh(name):
    # Only the two known, hash-pinned terrain GLBs are supported in this adapter.
    scene = HERE.parents[1] / "calgary-fusion/scenes" / name
    manifest = json.loads((scene / "manifest.json").read_bytes())
    record = manifest["full_scene_exports"]["01-terrain"]
    path = scene / "01-terrain.glb"
    if sha(path) != record["sha256"]:
        raise ValueError("Park mesh checksum differs")
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + n])
    raw = data[28 + n :]
    prim = doc["meshes"][0]["primitives"][0]

    def array(index, kind, components):
        accessor = doc["accessors"][index]
        buf = doc["bufferViews"][accessor["bufferView"]]
        assert "byteStride" not in buf and buf["buffer"] == 0
        return np.frombuffer(
            raw,
            kind,
            count=accessor["count"] * components,
            offset=buf.get("byteOffset", 0) + accessor.get("byteOffset", 0),
        ).reshape(-1, components)

    vertices = array(prim["attributes"]["POSITION"], "<f4", 3)
    vertex_enu = np.column_stack([vertices[:, 0], -vertices[:, 2], vertices[:, 1]])
    triangles = vertex_enu[array(prim["indices"], "<u4", 1).reshape(-1, 3)].astype(float)
    bounds = [*vertex_enu[:, :2].min(0), *vertex_enu[:, :2].max(0)]
    obs = dict(
        siteHash=manifest["semantic_ground_geometry_sha256"],
        asset={"contentHash": record["sha256"]},
        confidence="DTM reconstruction; field accuracy unverified",
        origin=manifest["origin"],
        support={"bounds": bounds},
    )
    return obs, triangles


@lru_cache(maxsize=5)
def load_site(name):
    if name in ["nose", "riley"]:
        obs, tri = park_mesh(name)
        return obs, tri, tri[:, :, :2].min(axis=1), tri[:, :, :2].max(axis=1)
    observations = json.loads((HERE / "observations.json").read_bytes())["sites"]
    if name not in observations:
        raise ValueError("Unknown benchmark")
    result = observations[name]
    path = HERE / result["assetFile"]
    if sha(path) != result["asset"]["contentHash"]:
        raise ValueError("Observation file hash differs")
    with np.load(path) as data:
        tri = data["ground_vertices_m"][data["triangles"]].astype("float64")
    return result, tri, tri[:, :, :2].min(axis=1), tri[:, :, :2].max(axis=1)


def terrain(name, east, north):
    pos = np.array([east, north], dtype=float)
    if not np.isfinite(pos).all():
        raise ValueError("Expected finite local east,north metres")
    obs, triangles, low, high = load_site(name)
    base = {
        "siteHash": obs["siteHash"],
        "units": "m",
        "east": east,
        "north": north,
        "sourceHash": obs["asset"]["contentHash"],
        "verticalDatum": obs.get("origin", {}).get("vdatum", "synthetic local zero"),
        "origin": obs.get("origin"),
    }
    xmin, ymin, xmax, ymax = obs["support"]["bounds"]
    covered = xmin <= east <= xmax and ymin <= north <= ymax
    eligible = np.flatnonzero(((low <= pos) & (pos <= high)).all(axis=1)) if covered else []
    for index in eligible:
        a, b, c = triangles[index]
        w = np.linalg.solve(np.column_stack([b[:2] - a[:2], c[:2] - a[:2]]), pos - a[:2])
        if w.min() >= -1.0e-9 and w.sum() <= 1 + 1.0e-9:
            grad = np.linalg.solve([b[:2] - a[:2], c[:2] - a[:2]], [b[2] - a[2], c[2] - a[2]])
            return dict(
                base,
                status=obs["confidence"],
                upM=float(a[2] + w @ [b[2] - a[2], c[2] - a[2]]),
                gradientENU=grad.tolist(),
                triangle=int(index),
            )
    return dict(base, status="unknown", upM=None, reason="No supported ground triangle")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("site", choices=["flat", "moderate", "steep", "riley", "nose"])
    parser.add_argument("east", type=float)
    parser.add_argument("north", type=float)
    args = parser.parse_args()
    print(json.dumps(terrain(args.site, args.east, args.north), indent=2))
