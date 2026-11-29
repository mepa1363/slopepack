"""Cross-check all five terrain adapters and frozen registrations against independent controls."""

import json
from time import perf_counter

import numpy as np
from controls import BENCH, HERE, save, sha
from PIL import Image, ImageDraw, ImageFont
from query import terrain


def check(name, points):
    before = sha(BENCH)
    trials = []
    for _ in range(3):
        start = perf_counter()
        reads = [terrain(name, x, y) for x, y in points]
        trials.append((perf_counter() - start) * 1000)
    assert before == sha(BENCH) and all(x["units"] == "m" for x in reads)
    return {"samples": reads, "threeQueryBatchMs": trials}


def support_map(name, obs, draw, at_x):
    with np.load(HERE / obs["assetFile"]) as source:
        v = source["ground_vertices_m"]
        triangles = source["triangles"]
    slope = json.loads(BENCH.read_bytes())["sites"][name]["site"]["slope"]
    scale = 12
    x0, y0 = at_x + 15, 42

    def point(p):
        return (x0 + scale * (p[0] + 12), y0 + scale * (10 - p[1]))

    draw.rectangle([x0, y0, x0 + 24 * scale, y0 + 20 * scale], fill="#8e6577")
    for ids in triangles:
        vertices = v[ids]
        dz = np.mean(vertices[:, 2] - vertices[:, 0] * slope)
        # Fixed ±1 cm colour domain in each panel.
        t = min(1, abs(dz) / 0.01)
        pale = np.array([231, 238, 220])
        end = np.array([32, 91, 158] if dz < 0 else [205, 96, 49])
        rgb = tuple(np.round((1 - t) * pale + t * end).astype(int))
        draw.polygon([point(p) for p in vertices], fill=rgb)
    for tree in obs["trees"]:
        u, v = point([tree["east"], tree["north"]])
        draw.ellipse([u - 3, v - 3, u + 3, v + 3], outline="#101b12", width=1)
    draw.text(
        (x0, 12),
        f"{name.title()} · {100 * slope:g}% grade",
        font=ImageFont.load_default(size=18),
        fill="#253b30",
    )
    draw.text(
        (x0, y0 + 20 * scale + 8),
        "North up   |   24 x 20 m   |   Synthetic controls",
        font=ImageFont.load_default(size=14),
        fill="#253b30",
    )


if __name__ == "__main__":
    bench = json.loads(BENCH.read_bytes())
    obs = json.loads((HERE / "observations.json").read_bytes())
    assert obs["benchmarkFileSha256"] == sha(BENCH)
    result = {}
    img = Image.new("RGB", (955, 370), "#f6f4eb")
    draw = ImageDraw.Draw(img)
    for i, (key, entry) in enumerate(bench["sites"].items()):
        ob = obs["sites"][key]
        assert entry["siteHash"] == ob["siteHash"]
        assert (
            ob["registration"]["accepted"]["mode"] == "registered"
            and ob["registration"]["rejected"]["mode"] == "mesh-only"
        )
        assert ob["asset"]["license"] == "CC0-1.0" and all(
            t["species"] is None and t["review"] == "candidate" for t in ob["trees"]
        )
        result[key] = check(key, [(0, 0), (4, 0), (10, -7), (800, 0)])
        a, b, hole, outside = result[key]["samples"]
        errors = [abs(a["upM"]), abs(b["upM"] - 4 * entry["site"]["slope"])]
        result[key]["pointErrorAgainstAnalyticM"] = errors
        result[key]["noisySourceWithin1cmAtBothQueries"] = max(errors) <= 0.01
        assert result[key]["noisySourceWithin1cmAtBothQueries"] == (key != "steep")
        assert all(p["status"] == "unknown" and p["upM"] is None for p in [hole, outside])
        support_map(key, ob, draw, i * 316)
    for park in ["riley", "nose"]:
        result[park] = check(park, [(0, 0), (75, 1)])
        inside, outside = result[park]["samples"]
        assert inside["origin"]["crs"] == "EPSG:2955" and inside["verticalDatum"] == "CGVD2013"
        assert np.isfinite(inside["upM"]) and outside["status"] == "unknown"
    font = ImageFont.load_default(size=14)
    for i, (caption, colour) in enumerate(
        [("-1 cm", "#205b9e"), ("0", "#e7eedc"), ("+1 cm", "#cd6031"), ("Unknown", "#8e6577")]
    ):
        x = 15 + i * 112
        draw.rectangle([x, 327, x + 17, 344], fill=colour)
        draw.text((x + 22, 326), caption, font=font, fill="#253b30")
    draw.text(
        (486, 326),
        "Mean triangle error against known plane. Rings = tree candidates.",
        font=font,
        fill="#253b30",
    )
    img.save(HERE / "evidence/support-map.png")
    save(HERE / "evidence/query-checks.json", result)
