"""Compare four controlled renders of the same revision at a fixed seed."""

# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pillow==13.0.0"]
# ///
import argparse
import hashlib
import itertools
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[3]
PREVIOUS = ROOT / "docs/rd-v3/evidence/local-enhancement"
CAMS = ["eye-se", "eye-sw", "eye-nw", "eye-ne"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rgb(path):
    return np.asarray(Image.open(path).convert("RGB"))


def compare(source, dest):
    """Reproject pixel centres with measured synthetic depth into a second camera."""
    sid, depth, normal = source["id"], source["depth"], source["normal"]
    sy, sx = np.where(np.isin(sid, [2, 3, 4, 5, 6, 7]))
    h, w = sid.shape
    z = depth[sy, sx]
    proj = source["P"]
    eye = np.stack(
        [
            ((sx + 0.5) * 2 / w - 1) * z / proj[0, 0],
            (1 - (sy + 0.5) * 2 / h) * z / proj[1, 1],
            -z,
            np.ones_like(z),
        ],
        axis=0,
    )
    destination_eye = dest["V"] @ np.linalg.solve(source["V"], eye)
    clip = dest["P"] @ destination_eye
    ok = clip[3] > 0.08
    uv = clip[:2] / np.where(ok, clip[3], 1)
    dx = np.floor((uv[0] + 1) * w / 2).astype(int)
    dy = np.floor((1 - uv[1]) * h / 2).astype(int)
    ok &= (dx >= 0) & (dx < w) & (dy >= 0) & (dy < h)
    sy, sx, dy, dx, expected = sy[ok], sx[ok], dy[ok], dx[ok], -destination_eye[2, ok]
    same_id = sid[sy, sx] == dest["id"][dy, dx]
    close = np.abs(dest["depth"][dy, dx] - expected) <= 0.08
    # Angular agreement excludes adjacent faces at silhouette edges and corners.
    rotation = dest["V"][:3, :3] @ source["V"][:3, :3].T
    n1 = normal[sy, sx] @ rotation.T
    n2 = dest["normal"][dy, dx]
    ok = same_id & close & (np.einsum("ij,ij->i", n1, n2) > 0.97)
    sy, sx, dy, dx = sy[ok], sx[ok], dy[ok], dx[ok]
    rows = []
    for label, ids in (("locked house", [2]), ("proposals", [3, 4, 5, 6]), ("wall", [7])):
        use = np.isin(sid[sy, sx], ids)
        count = int(use.sum())
        row = {"surface": label, "matches": count}
        if count:
            for field in ("reference", "generated"):
                if field == "generated" and (source["filtered"] or dest["filtered"]):
                    continue
                a = source[field][sy[use], sx[use]].astype(float)
                b = dest[field][dy[use], dx[use]].astype(float)
                row[field + "MeanRgbDifference255"] = float(np.abs(a - b).mean())
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("controls", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--archived", action="store_true", help="Read the checked-in control layout"
    )
    args = parser.parse_args()
    srcs, runs = {}, []
    old = json.loads((PREVIOUS / "results.json").read_text())
    new = json.loads((args.out / "run/results.json").read_text())
    assert {k: v for k, v in old.items() if k != "rows"} == {
        k: v for k, v in new.items() if k != "rows"
    }
    index = json.loads((PREVIOUS / "inputs.json").read_text())
    sheet = Image.new("RGB", (3 * 384, 4 * 240), "#f2f1e9")
    draw = ImageDraw.Draw(sheet)
    for i, cam in enumerate(CAMS):
        previous = cam == CAMS[0]
        directory = PREVIOUS if previous else args.out / "run"
        [row] = [
            r
            for r in (old if previous else new)["rows"]
            if r["camera"] == cam and r["seed"] == 23 and r["explicit_edge_scale"] == 1.0
        ]
        folder = args.controls / "moderate" / cam
        if args.archived:
            folder = PREVIOUS if previous else args.controls / cam
        meta = json.loads((folder / "conditioning.json").read_text())
        assert any(p["checksums"] == meta["checksums"] for p in index)
        for name, digest in meta["checksums"].items():
            assert sha((folder / name).read_bytes()) == digest
        generated = directory / row["image"]
        assert sha(generated.read_bytes()) == row["sha256"]
        ref = rgb(folder / "rgb.png")
        locked = np.asarray(Image.open(folder / "edit-mask.png")) == 0
        assert sha(ref.tobytes()) == row["inputs"]["source_rgb_sha256"]
        assert sha(locked.astype("uint8").tobytes()) == row["inputs"]["locked_u8_sha256"]
        edges = 255 * np.fromfile(folder / "edges.u8", dtype="uint8").reshape(locked.shape)
        assert (
            sha(np.repeat(edges[:, :, None], 3, axis=2).tobytes())
            == row["inputs"]["control_rgb_sha256"]
        )
        snapshot = args.out / "controls" / cam
        if not previous and snapshot.resolve() != folder.resolve():
            snapshot.mkdir(parents=True, exist_ok=True)
            for file in (
                "rgb.png",
                "edit-mask.png",
                "edges.u8",
                "controls.npz",
                "conditioning.json",
                "clay.png",
            ):
                shutil.copy2(folder / file, snapshot / file)
        with np.load(folder / "controls.npz") as data:
            srcs[cam] = {
                "id": data["object_id"],
                "depth": data["depth_m"],
                "normal": data["view_normals"],
                "V": np.array(meta["camera"]["viewMatrix"]).reshape(4, 4).T,
                "P": np.array(meta["camera"]["projection"]).reshape(4, 4).T,
                "reference": ref,
                "generated": rgb(generated),
                "filtered": any(row["filtered"]),
            }
        camera_label = f"  {cam.upper()}"
        raw_label = "Filtered raw output" if any(row["filtered"]) else "Seed 23, edge scale 1"
        localized = directory / ("localized-" + row["image"])
        tiles = [(folder / "rgb.png", "Deterministic reference"), (generated, raw_label)]
        if localized.exists():
            assert np.array_equal(rgb(localized)[locked], ref[locked])
            tiles.append((localized, "Proposed surfaces composited"))
        else:
            assert any(row["filtered"])
            draw.text(
                (2 * 384 + 8, i * 240 + 100),
                "Compositing withheld for filtered image",
                fill="#26362d",
            )
        for j, (path, label) in enumerate(tiles):
            sheet.paste(Image.open(path).convert("RGB"), (j * 384, i * 240))
            draw.text((j * 384 + 5, i * 240 + 219), label + camera_label, fill="#26362d")
        runs.append(
            {
                "camera": cam,
                "seed": 23,
                "source": row["image"],
                "filtered": any(row["filtered"]),
                "elapsedSeconds": row["seconds"],
                "siteHash": meta["siteHash"],
                "revisionHash": meta["revisionHash"],
                "geometryHash": meta["geometryHash"],
                "referenceIdsPixelCounts": {
                    name: int((srcs[cam]["id"] == obj).sum()) for name, obj in meta["ids"].items()
                },
                "elapsedScope": "inference plus saving; excludes model load",
                "lockedPixels": int(locked.sum()),
                "lockedRawPixelsChanged": int(
                    np.any(srcs[cam]["generated"] != ref, axis=2)[locked].sum()
                ),
                "lockedCompositedPixelsChanged": 0 if localized.exists() else None,
            }
        )
    assert len({row["geometryHash"] for row in runs}) == 1
    assert len({row["revisionHash"] for row in runs}) == 1
    pairings = [
        {"from": a, "to": b, "measurements": compare(srcs[a], srcs[b])}
        for a, b in itertools.permutations(CAMS, 2)
    ]
    sheet.save(args.out / "four-cameras.jpg", quality=93)
    (args.out / "comparison.json").write_text(
        json.dumps({"views": runs, "directedPairs": pairings, "raters": 0}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
