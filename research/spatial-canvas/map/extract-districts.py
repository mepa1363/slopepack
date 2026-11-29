"""Regenerate the local Unmap context from the pinned Data Explorer snapshot."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

revision = "54b87cf47cf1ccb9893b3e07a7347315bfcb0d50"
source = "apps/data-explorer/data/calgary-communities.geojson"
raw = subprocess.check_output(["git", "-C", sys.argv[1], "show", f"{revision}:{source}"])
assert (
    hashlib.sha256(raw).hexdigest()
    == "6e1fb6be927212a6f0f4b8b269a135ffd3eb3dd37cfab8640bed002375ecbd6d"
)
names = {
    "EAU CLAIRE",
    "DOWNTOWN COMMERCIAL CORE",
    "CHINATOWN",
    "SUNNYSIDE",
    "HILLHURST",
    "BELTLINE",
    "DOWNTOWN WEST END",
    "DOWNTOWN EAST VILLAGE",
    "CRESCENT HEIGHTS",
    "BRIDGELAND/RIVERSIDE",
    "CLIFF BUNGALOW",
    "MISSION",
    "LOWER MOUNT ROYAL",
}
collection = json.loads(raw)
collection["features"] = [
    {**feature, "properties": {"name": feature["properties"]["name"]}}
    for feature in collection["features"]
    if feature["properties"]["name"].upper() in names
]
assert len(collection["features"]) == len(names)
destination = Path(__file__).parent / "public" / "districts.geojson"
destination.write_text(json.dumps(collection, separators=(",", ":")) + "\n")
