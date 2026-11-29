"""Produce the L1–L4 contact sheets and backend comparison from measured images."""

import argparse
import hashlib
import json
import statistics
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[3]
evidence = root / "docs/rd-v3/evidence"
parser = argparse.ArgumentParser()
parser.add_argument("transports", type=Path)
source = parser.parse_args().transports


def table(cells, columns, destination, width=320):
    height = width * 9 // 16
    image = Image.new(
        "RGB",
        (width * columns, (height + 26) * ((len(cells) + columns - 1) // columns)),
        (245, 244, 237),
    )
    draw = ImageDraw.Draw(image)
    for i, (name, path) in enumerate(cells):
        with Image.open(path) as frame:
            assert frame.width / frame.height == 16 / 9
            xy = (width * (i % columns), (height + 26) * (i // columns))
            image.paste(frame.convert("RGB").resize((width, height), Image.Resampling.LANCZOS), xy)
            draw.text((xy[0] + 8, xy[1] + height + 5), name, fill=(30, 38, 35))
    image.save(destination, quality=91)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


modes = ["webgl-r170", "webgpu", "webgpu-lawn", "fallback-lawn", "webgpu-r187", "pathtrace"]
backend = evidence / "backends"
figures = []
hashes = set()
for mode in modes:
    packet = json.loads((backend / f"{mode}.json").read_text())
    rows = packet["rows"]
    assert len(rows) == 3 and all(row["status"] == "measured" for row in rows)
    assert digest(backend / rows[0]["image"]["file"]) == rows[0]["image"]["sha256"]
    hashes.update(r["geometryHash"] for r in rows)
    figures.append(
        dict(
            mode=mode,
            actualBackend=rows[0]["actualBackend"],
            viewport=rows[0]["viewport"],
            siteHash=rows[0]["siteHash"],
            revisionHash=rows[0]["revisionHash"],
            geometryHash=rows[0]["geometryHash"],
            triangles=rows[0]["triangles"],
            frameP95Ms=[
                round(float(np.percentile(r["rafIntervalsMs"], 95)), 3)
                for r in rows
                if r["rafIntervalsMs"]
            ],
            gpuPassMedianMs=[
                round(statistics.median(v for v in r["gpuPassMs"] if v is not None), 3)
                for r in rows
                if any(v is not None for v in r["gpuPassMs"])
            ],
            durationMs=[round(r["durationMs"], 2) for r in rows],
            usableMs=[round(r["timeOriginToUsableMs"], 2) for r in rows],
        )
    )
assert len(hashes) == 1
(backend / "summary.json").write_text(json.dumps(figures, indent=2) + "\n")
table([(m, backend / f"{m}.png") for m in modes], 3, backend / "backend-comparison.jpg")
offline = evidence / "offline"
receipt = json.loads((offline / "offline.json").read_text())
assert len(receipt["rows"]) == 23
for row in receipt["rows"]:
    assert digest(offline / row["image"]) == row["sha256"]
    assert row["importedSunDirectionErrorDeg"] < 0.05
renders = []
for site in ("flat", "moderate", "steep"):
    folder = source / site
    data = json.loads((folder / "site.json").read_text())
    cells = []
    for cam in data["cameras"]:
        for tier in ("L1", "L2", "L3", "L4"):
            query = dict(
                schema=1,
                siteHash=data["siteHash"],
                revisionHash=data["revisionHash"],
                camera=cam,
                viewport=[960, 540],
                lighting={"instant": "2026-06-21T12:00:00-06:00", "timezone": "America/Edmonton"},
                quality=tier,
            )
            if tier == "L4":
                row = next(
                    r
                    for r in receipt["rows"]
                    if r["site"] == site
                    and r["camera"] == cam
                    and r["engine"] == "CYCLES"
                    and r["repeat"] == 1
                )
                assert row["geometryHashAtExport"] == data["geometryHash"]
                assert digest(folder / (cam["id"] + ".gltf")) == row["gltfSha256"]
                path = offline / row["image"]
                duration = row["seconds"] * 1000
                query["rendererVersion"] = f"Blender {receipt['blender']} Cycles"
                warnings = [
                    "Illustrative synthetic scene. AgX and world illumination differ from "
                    "raster ACES and hemisphere."
                ]
            else:
                row = next(r for r in data["frames"] if r["camera"] == cam and r["quality"] == tier)
                for key in ["eye", "up", "target"]:
                    assert np.max(np.abs(np.array(cam[key]) - row["actual"][key])) < 1e-9
                raw = folder / row["path"]
                assert digest(raw) == row["sha256"]
                path = offline / f"{site}-{cam['id']}-{tier}.jpg"
                with Image.open(raw) as frame:
                    frame.convert("RGB").save(path, quality=86)
                duration = row["durationMs"]
                warnings = row["warnings"]
                query["rendererVersion"] = "slopepack-appearance-v1/three-r178"
            cells.append((cam["id"] + "  /  " + tier, path))
            renders.append(
                dict(
                    request=query,
                    passes=[
                        dict(kind="RGB", path=str(path.relative_to(root)), sha256=digest(path))
                    ],
                    durationMs=duration,
                    warnings=warnings,
                )
            )
    table(cells, 4, offline / (site + "-all-tiers.jpg"))
(offline / "matched-results.json").write_text(json.dumps(renders, indent=2) + "\n")
full = evidence / "full-appearance"
reference = next(
    r for r in receipt["rows"] if r["site"] == "moderate" and r["camera"]["id"] == "eye-se"
)
full_cells = [("Editor L3 / WebGL2", offline / "moderate-eye-se-L3.jpg")]
baseline = json.loads((full / "webgpu-r187.json").read_text())["rows"][0]
for mode in ("webgpu-r187", "pathtrace"):
    packet = json.loads((full / (mode + ".json")).read_text())
    assert packet["sharedGltfSha256"] == reference["gltfSha256"]
    assert len(packet["rows"]) == 3
    assert digest(full / (mode + ".png")) == packet["rows"][0]["image"]["sha256"]
    for r in packet["rows"]:
        for key in (
            "siteHash",
            "revisionHash",
            "geometryHash",
            "triangles",
            "view",
            "projection",
            "actualLightEnu",
        ):
            assert r[key] == baseline[key]
        assert r["status"] == "measured" and r["viewport"] == [960, 540]
        assert r["camera"] == reference["camera"]
        if mode == "pathtrace":
            assert r["counts"]["min"] == 12
    full_cells.append((mode + " / matched PBR", full / (mode + ".png")))
full_cells.extend(
    [
        ("Blender Eevee", offline / "moderate-eye-se-BLENDER_EEVEE.png"),
        ("Blender Cycles", offline / "moderate-eye-se-CYCLES.png"),
    ]
)
table(full_cells, 3, full / "matched-backends.jpg")
