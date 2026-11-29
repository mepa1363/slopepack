"""Snapshot public candidate repositories and their licence, manifest and implementation paths."""

import concurrent.futures
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPOS = """
zz85/slop-cities
mrdoob/slop-newyork
martincollignon/copenhagen-twin
kinotus/slop-helsinki
strapcat/slop-glens-falls
zz85/slop-singapore
edwinzhng/slop-calgary
gkjohnson/three-gpu-pathtracer
gkjohnson/three-mesh-bvh
donmccurdy/glTF-Transform
sparkjsdev/spark
dimforge/rapier
opengeos/maplibre-gl-geo-editor
opengeos/segment-geospatial
opengeos/maplibre-gl-lidar
opengeos/maplibre-gl-splat
opengeos/GeoLibre
opengeos/whitebox-wasm
opengeos/lidar
opengeos/geoai
opengeos/leafmap
opengeos/anymap
unmap-dev/sdk-js
""".split()


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))


def pin(repo):
    prefix = f"repos/{repo}"
    meta = api(prefix)
    sha = api(f"{prefix}/commits/{meta['default_branch']}")["sha"]
    tree = api(f"{prefix}/git/trees/{sha}?recursive=1")
    files = [i["path"] for i in tree["tree"] if i["type"] == "blob"]
    return dict(
        repo=repo,
        commit=sha,
        archived=meta["archived"],
        pushedAt=meta["pushed_at"],
        license=(meta.get("license") or {}).get("spdx_id"),
        treeTruncated=tree.get("truncated"),
        licenseFiles=[
            p for p in files if re.search(r"(?i)(^|/)(LICEN[CS]E|NOTICE|ATTRIBUTION)([.-]|$)", p)
        ][:20],
        buildFiles=[
            p
            for p in files
            if p
            in (
                "package.json",
                "pnpm-lock.yaml",
                "pyproject.toml",
                "Cargo.toml",
                "Makefile",
                "index.html",
                "README.md",
            )
        ],
        technicalPaths=[
            p
            for p in files
            if re.search(
                r"(?i)(facade|terrain|lidar|solar|lighting|vegetation|tile.stream|gltf|atmosphere|pipeline|PORTING\.md)",
                p,
            )
            and p.endswith((".ts", ".py", ".js", ".md", ".mjs", ".rs"))
        ][:25],
    )


with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    entries = list(pool.map(pin, REPOS))
org = api("orgs/opengeos/repos?type=public&sort=updated&per_page=30")
out = {
    "observedUtc": subprocess.check_output(["date", "-u", "+%FT%TZ"], text=True).strip(),
    "repos": entries,
    "opengeosRecentlyUpdated": [r["full_name"] for r in org],
}
(ROOT / "docs/rd-v3/evidence/upstream-pins.json").write_text(json.dumps(out, indent=2) + "\n")
