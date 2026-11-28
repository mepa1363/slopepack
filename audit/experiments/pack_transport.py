"""Read a private pack locally. Emit only non-identifying transport checks."""

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import rasterio


def compare(root):
    pack = json.loads((root / "pack/pack.json").read_text())
    grid, origin = pack["heightfield"], pack["origin"]
    blob = (
        gzip.decompress((root / "pack/terrain.bin.gz").read_bytes())
        if grid.get("encoding") == "gzip"
        else (root / "pack/terrain.bin").read_bytes()
    )
    dims = (grid["height"], grid["width"])

    def values(name, dtype):
        b = next(b for b in grid["buffers"] if b["name"] == name)
        return np.frombuffer(blob, dtype, count=np.prod(dims), offset=b["offset"]).reshape(dims)

    with (
        rasterio.open(root / "work/dem.tif") as dem,
        rasterio.open(root / "work/dem_mask.tif") as m,
    ):
        z = dem.read(1)
        kept = m.read(1) > 0
        shown = values("z", "<f4").astype(float) + origin["h"]
        cx, cy = dem.xy(0, 0)
        return {
            "same_shape": shown.shape == z.shape,
            "CRS_matches": dem.crs.to_string() == origin["crs"],
            "same_validity": np.array_equal(kept, np.isfinite(shown)),
            "same_source_mask": np.array_equal(m.read(1), values("status", "u1")),
            "grid_anchor_error_m": float(
                np.hypot(origin["e"] + grid["x0"] - cx, origin["n"] + grid["y0"] - cy)
            ),
            "cell_spacing_matches": abs(grid["cell_m"] - dem.transform.a) < 1e-8,
            "height_transport_max_error_m": float(np.max(np.abs(shown[kept] - z[kept]))),
            "base_qa_report_present": (root / "work/qa.json").exists(),
            "reference": "same-source accepted base DEM; transport check only",
        }


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2))
