"""Prepare a private canvas workspace from a published property pack and a placed iPhone PLY."""

import argparse
import gzip
import hashlib
import json
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import ezdxf
import numpy as np
from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from plyfile import PlyData
from scipy.spatial.transform import Rotation

from slopepack.packschema import Pack
from slopepack.project import Lock
from slopepack.steps.exports import FILES as DATA_FILES


def digest(data):
    return hashlib.sha256(data).hexdigest()


def placed_points(scan, placement, origin, limit=200_000):
    with scan.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if placement.get("scan_sha256") != actual:
            raise ValueError("Saved placement belongs to a different PLY")
        if placement.get("version") != 1 or placement.get("kind") != "visual_scan_placement":
            raise ValueError("Expected a version 1 visual scan placement")
        if any(placement["origin"].get(k) != origin[k] for k in ("e", "n", "h", "crs", "vdatum")):
            raise ValueError("Saved placement belongs to a different terrain frame")
        stream.seek(0)
        ply = PlyData.read(stream)
        if any(el.name != "vertex" and el.count for el in ply.elements):
            raise ValueError("A vertex-only point cloud is required")
        vertices = ply["vertex"].data
        if len(vertices) == 0:
            raise ValueError("Empty point cloud")
        sample = vertices[
            np.arange(min(len(vertices), limit)) * len(vertices) // min(len(vertices), limit)
        ]
        xyz = np.column_stack([sample[k] for k in ("x", "y", "z")]).astype(float)
        names = sample.dtype.names
        rgb = (
            np.column_stack([sample[k] for k in ("red", "green", "blue")]).astype("uint8")
            if all(k in names for k in ("red", "green", "blue"))
            else np.full(xyz.shape, 188, "uint8")
        )
    pivot = np.asarray(placement["source_pivot"], dtype=float)
    q = np.asarray(placement["quaternion_three_east_up_south"], dtype=float)
    scale = placement["uniform_scale"]
    if (
        pivot.shape != (3,)
        or q.shape != (4,)
        or not np.isclose(np.linalg.norm(q), 1, atol=1e-6, rtol=0)
        or not 0.01 <= scale <= 100
    ):
        raise ValueError("Invalid placement rotation, pivot or scale")
    xyz -= pivot
    axis = placement["source_up_axis"]
    if axis == "Z":
        xyz = xyz[:, [0, 2, 1]] * [1, 1, -1]
    elif axis != "Y":
        raise ValueError("Unsupported source up axis")
    p = placement["pivot"]
    offset = [p["easting"] - origin["e"], p["elevation"] - origin["h"], origin["n"] - p["northing"]]
    xyz = Rotation.from_quat(q).apply(xyz * scale) + offset
    if not np.isfinite(xyz).all():
        raise ValueError("Invalid point or placement")
    return xyz.astype("<f4"), rgb, len(vertices), actual


def check_source_pack(pack_dir):
    local_lock = pack_dir / "package.lock"
    lock = Lock(local_lock if local_lock.exists() else pack_dir.parent / "project.lock")
    outputs = [
        pack_dir / name for name in ("pack.json", "terrain.bin.gz", "site.dxf", "index.html")
    ]
    outputs.extend(pack_dir / "data" / name for name in DATA_FILES)
    if (pack_dir / "sheet.pdf").exists():
        outputs.append(pack_dir / "sheet.pdf")
    entry = lock.steps.get("package")
    if not entry or lock.is_stale("package", entry["inputs"], outputs):
        raise ValueError("The original package output receipt does not match these site files")


def prepare(pack_dir, scan, placement_file, output):
    pack_dir = pack_dir.resolve()
    protected = [
        scan,
        placement_file,
        *(pack_dir / name for name in ("pack.json", "terrain.bin.gz", "site.dxf")),
    ]
    if output.suffix != ".slopepack" or any(output.resolve() == p.resolve() for p in protected):
        raise ValueError("Choose a separate .slopepack output file")
    check_source_pack(pack_dir)
    raw = (pack_dir / "pack.json").read_bytes()
    pack = Pack.model_validate_json(raw)
    if not pack.observations or pack.heightfield.encoding != "gzip":
        raise ValueError("Select a gzip terrain pack with paired federal surface observations")
    terrain = (pack_dir / "terrain.bin.gz").read_bytes()
    payload = gzip.decompress(terrain)
    for b in pack.heightfield.buffers:
        end = b.offset + b.length * (4 if b.dtype == "float32" else 1)
        if b.length != pack.heightfield.width * pack.heightfield.height or end > len(payload):
            raise ValueError("Terrain data does not match the property pack")
    placement = json.loads(placement_file.read_bytes())
    xyz, rgb, count, scan_hash = placed_points(scan, placement, pack.origin.model_dump())
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp)
        cad = folder / "site.dxf"
        cad.write_bytes((pack_dir / "site.dxf").read_bytes())
        check_source_pack(pack_dir)
        drawing = ezdxf.readfile(cad)
        if drawing.header["$INSUNITS"] != 6 or drawing.audit().has_errors:
            raise ValueError("CAD export failed metric drawing audit")
        backend = svg.SVGBackend()
        Frontend(RenderContext(drawing), backend).draw_layout(drawing.modelspace())
        plan = backend.get_string(layout.Page(0, 0)).encode()
        files = {
            "pack.json": raw,
            "terrain.bin.gz": terrain,
            "positions.bin": xyz.tobytes(),
            "colors.bin": rgb.tobytes(),
            "site.dxf": cad.read_bytes(),
            "cad.svg": plan,
        }
        meta = {
            "version": 1,
            "scan_sha256": scan_hash,
            "source_points": count,
            "display_points": len(xyz),
            "placement": "visual draft awaiting independent controls",
            "cad_entities": len(drawing.modelspace()),
            "units": "m",
            "files": {k: digest(v) for k, v in files.items()},
        }
        staged = folder / "workspace.zip"
        with ZipFile(staged, "w", ZIP_DEFLATED, compresslevel=4) as archive:
            archive.writestr("workspace.json", json.dumps(meta))
            for name, data in files.items():
                archive.writestr(name, data)
        os.chmod(staged, 0o600)
        os.replace(staged, output)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pack_dir", "scan", "placement", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = prepare(args.pack_dir, args.scan, args.placement, args.output)
    print(
        f"Prepared {result['display_points']:,} display points from "
        f"{result['source_points']:,} source points and {result['cad_entities']} CAD entities."
    )
