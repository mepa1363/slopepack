"""Check the local v2 deliverables and numerical gates using only the Python standard library."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

RD = Path(__file__).resolve().parents[1]
ROOT = RD.parents[1]
DOCS = ROOT / "docs/spatial-canvas-rd"
EVIDENCE = RD / "evidence"


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


docs = (
    "baseline research architecture interaction-spec experiment-matrix benchmark-results "
    "decision-record implementation-backlog opengeos-evaluation dependency-decision-matrix "
    "hybrid-reconstruction source-accuracy-report"
).split()
for name in docs:
    report = DOCS / (name + ".md")
    for target in re.findall(r"\[[^\]]*\]\(([^ )]+)\)", report.read_text()):
        if target.startswith(("https://", "http://", "#")):
            continue
        require((report.parent / target.split("#")[0]).exists(), f"Missing {target} from {name}")

fixture = read(RD / "fixtures.json")
condition = read(EVIDENCE / "conditioning.json")
require(condition["fixture_sha256"] == sha(RD / "fixtures.json"), "Frozen fixture changed")
grid = set(product(fixture["slope_dz_de"], fixture["cameras"]))
pairs = read(EVIDENCE / "render-pairs.json")
require({(r["site"], r["view"]) for r in pairs} == grid, "Missing renderer pair")
require(all(r["id_agreement"] > 0.9994 for r in pairs), "Global ID agreement")
require(any(r["locked_building_iou"] < 0.7 for r in pairs), "Original failure missing")
require(
    read(EVIDENCE / "steep-recovery.json")["revised_locked_building_iou"] > 0.99, "Steep recovery"
)
require({(r["site"], r["camera"]) for r in condition["rows"]} == grid, "Missing deterministic site")
require(sum(len(r["mocks"]) for r in condition["rows"]) == 36, "Missing dry runs")
require(
    all(s["locked_changed"] == 0 for r in condition["rows"] for s in r["mocks"]),
    "Masked mock changed fixed pixels",
)
a = read(EVIDENCE / "image-assessment.json")
for ledger, count in [
    ("local-ai", 6),
    ("local-ai-fp32", 18),
    ("local-ai-grid", 72),
    ("local-ai-park", 9),
]:
    folder = EVIDENCE / ledger
    data = read(folder / "results.json")
    rows = data["rows"]
    require(len(rows) == count == a["runs"][ledger]["calls"], f"Wrong number of {ledger} cases")
    require(
        len({(r["site"], r["camera"], r["seed"], r["explicit_edge_scale"]) for r in rows}) == count,
        "Duplicate model case",
    )
    require(
        data["costs_usd"] == 0 and data["external_inference_calls"] == 0, "Unexpected provider use"
    )
    for row in rows:
        require(sha(folder / row["image"]) == row["sha256"], "Changed model output")
        if not any(row["filtered"]):
            require((folder / ("localized-" + row["image"])).is_file(), "Missing local composite")
    if ledger == "local-ai-grid":
        require(
            {(r["site"], r["camera"], r["seed"], r["explicit_edge_scale"]) for r in rows}
            == {
                (site, cam, seed, scale)
                for site, cam in grid
                for seed in (11, 23, 37)
                for scale in (0, 1)
            },
            "Incomplete camera/seed/conditioning matrix",
        )
review = read(RD / "editor/evidence/review-replay.json")
require(
    review["recovery_survives_two_reloads"]
    and review["saved_mesh_identical_from_splat_and_mesh_mode"],
    "Native recovery or appearance separation failed",
)
park = read(RD / "editor/evidence/park.json")
require(
    abs(park["independent_area_m2"] - 12) < 1e-7 and "topCGVD2013M" not in park["partial"],
    "Park footprint",
)
blend = read(EVIDENCE / "blender.json")
require(
    blend["baseline_before"] == blend["baseline_after"] and len(blend["rejected_decks"]) == 4,
    "Blender source guard",
)
require(abs(blend["geometry_nodes_path"]["width_m"] - 0.8) < 0.001, "Blender path width")
require(read(EVIDENCE / "planner-replay.json")["undoRedoAndReloadExact"], "Planner handoff")
for recording in [
    "editor/evidence/workflow",
    "map/evidence/map-to-native",
    "hybrid/evidence/appearance",
]:
    require(
        (RD / (recording + ".webm")).read_bytes()[:4] == b"\x1a\x45\xdf\xa3", "Missing recording"
    )
print(
    "Verified 12 reports, renderer and model matrices, recordings and integrity checks."
)
