"""Reimport glTF accessors and verify topological, regional and row-count invariants."""

import hashlib
import json
import struct
import numpy as np
from reconstruct import ROOT, read, save, roof_elevations
from slopepack.scene_contract import Geometry


def meshes(path):
    b = path.read_bytes()
    magic, version, length = struct.unpack_from("<4sII", b)
    assert magic == b"glTF" and version == 2 and length == len(b)
    n, tag = struct.unpack_from("<I4s", b, 12)
    assert tag == b"JSON"
    j = json.loads(b[20 : 20 + n])
    length, tag = struct.unpack_from("<I4s", b, 20 + n)
    assert tag == b"BIN\x00" and len(b) == 28 + n + length
    raw = b[28 + n :]
    out = {}

    def data(index, dtype):
        a = j["accessors"][index]
        v = j["bufferViews"][a["bufferView"]]
        arr = np.frombuffer(raw[v["byteOffset"] : v["byteOffset"] + v["byteLength"]], dtype)
        return arr.reshape(a["count"], -1)

    for node in j["nodes"]:
        prim = j["meshes"][node["mesh"]]["primitives"][0]
        v = data(prim["attributes"]["POSITION"], "<f4")
        tri = data(prim["indices"], "<u4").reshape(-1, 3)
        assert len(tri) and tri.max() < len(v) and np.isfinite(v).all()
        out[node["name"]] = (v, tri)
    return out


def main():
    result = {}
    for site in ["riley", "nose"]:
        d = ROOT / "scenes" / site
        j = read(d / "manifest.json")
        bound = read(ROOT / "inputs" / site / "receipt.json")["bbox_2955"]
        decoded = {f.stem: meshes(f) for f in sorted(d.glob("*.glb"))}
        parts = decoded["01-terrain"]["ground-hrdem"]
        base, tri = parts
        for mode in [
            "03-paired-surfaces",
            "04-above-ground",
            "05-buildings",
            "06-canopy",
            "09-semantic",
        ]:
            candidate = decoded[mode]["ground-hrdem"]
            assert all(np.array_equal(a, b) for a, b in zip(parts, candidate))
        grid = np.load(d / "aligned.npz")["terrain"]
        o = j["origin"]
        # Compute with float64 to avoid cancellation at projected northing 5.6e6.
        col = np.floor(base[:, 0].astype(float) + o["e"] - bound[0]).astype(int)
        row = np.floor(bound[3] + base[:, 2].astype(float) - o["n"]).astype(int)
        err = np.abs(base[:, 1].astype(float) + o["h"] - grid[row, col])
        assert err.max() < 1e-4 and len(tri) == 2 * (grid.shape[0] - 1) * (grid.shape[1] - 1)
        cloud = np.load(ROOT / "inputs" / site / "returns.npz")["xyz_class"]
        assert len(cloud) == j["returns"]
        assert (
            (cloud[:, 0] >= bound[0])
            & (cloud[:, 0] <= bound[2])
            & (cloud[:, 1] >= bound[1])
            & (cloud[:, 1] <= bound[3])
        ).all()
        assert all(
            len(np.load(ROOT / "inputs" / site / "return-attributes.npz")[k]) == len(cloud)
            for k in ("intensity", "withheld", "overlap")
        )
        for k, info in j["full_scene_exports"].items():
            assert hashlib.sha256((d / info["file"]).read_bytes()).hexdigest() == info["sha256"]
        result[site] = {
            "reimported_glbs": len(decoded),
            "same_ground_buffers_checked_variants": 5,
            "reimported_baseline_z_max_error_m": float(err.max()),
            "baseline_triangles": len(tri),
            "bounds_checked_returns": len(cloud),
        }
    obj = meshes(ROOT / "scenes/controlled/explicit-step.glb")["synthetic-breakline"]
    v, f = obj
    g = Geometry(
        primitive="triangles",
        vertices=np.stack((v[:, 0], -v[:, 2], v[:, 1]), axis=1).tolist(),
        indices=f.flatten().tolist(),
    )
    x, y = np.meshgrid(np.arange(1.013, 19, 0.037), np.arange(1.019, 19, 0.079))
    truth = 0.18 * x + 0.05 * y + 0.8 * (x >= 10)
    calc = roof_elevations([("explicit-step", g)], x, y)
    assert np.isfinite(calc).all() and np.abs(calc - truth).max() < 1e-5
    result["synthetic_step"] = {
        "exact_surface_withheld_probes": x.size,
        "mesh_vs_analytic_max_m": float(abs(calc - truth).max()),
    }
    save(ROOT / "evidence/verification.json", result)


if __name__ == "__main__":
    main()
