"""Record public metadata and immutable source links. Read-only GitHub/registry GETs."""

import concurrent.futures
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = {
    "OG-01": ["opengeos/maplibre-gl-geo-editor", "geoman-io/maplibre-geoman"],
    "OG-02": ["opengeos/segment-geospatial"],
    "OG-03": ["opengeos/maplibre-gl-lidar"],
    "OG-04": ["opengeos/maplibre-gl-splat", "sparkjsdev/spark"],
    "OG-05": ["opengeos/GeoLibre"],
    "OG-06": ["opengeos/whitebox-wasm", "opengeos/lidar"],
    "OG-07": ["opengeos/geoai"],
    "OG-08": ["opengeos/leafmap", "opengeos/anymap"],
    "A": ["mrdoob/three.js", "gkjohnson/three-mesh-bvh", "mapbox/earcut"],
    "B": ["excalidraw/excalidraw", "tldraw/tldraw"],
    "C": ["maplibre/maplibre-gl-js"],
    "D": ["blender/blender"],
    "E": ["BabylonJS/Babylon.js", "CesiumGS/cesium"],
}


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path]))


def inspect(item):
    label, repo = item
    meta = api("repos/" + repo)
    head = api(f"repos/{repo}/commits/{meta['default_branch']}")
    license_file = api(f"repos/{repo}/license?ref={head['sha']}") if meta["license"] else {}
    try:
        release = api(f"repos/{repo}/releases?per_page=1")
    except subprocess.CalledProcessError:
        release = []
    return dict(
        candidate=label,
        repo=repo,
        head=head["sha"],
        pushed=meta["pushed_at"],
        archived=meta["archived"],
        release=release[0]["tag_name"] if release else None,
        license=(meta["license"] or {}).get("spdx_id"),
        license_url=license_file.get("html_url"),
        source=f"https://github.com/{repo}/tree/{head['sha']}",
    )


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(inspect, ((k, r) for k, repos in CANDIDATES.items() for r in repos)))
    (ROOT / "evidence/upstream.json").write_text(json.dumps(rows, indent=2) + "\n")
