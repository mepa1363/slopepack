"""Profile a bounded HTTP range read of a real public COPC tile against the frozen extract."""

import json
import time
from pathlib import Path

import laspy
import numpy as np
from laspy.copc import Bounds

ROOT = Path(__file__).resolve().parent
src = ROOT.parents[1] / "calgary-fusion/inputs/nose"
receipt = json.loads((src / "receipt.json").read_text())
url = receipt["copc_tiles"][0]
x, y = receipt["bbox_2955"][:2]
low = np.array([x + 14, y + 14])
high = low + 10
tick = time.perf_counter()
with laspy.CopcReader.open(url, http_num_threads=3) as reader:
    xyz = reader.query(Bounds(low, high))
    n = reader.header.point_count
full = np.load(src / "returns.npz")["xyz_class"]
mask = ((full[:, :2] >= low) & (full[:, :2] <= high)).all(axis=1)


# Order can vary by COPC node traversal, so compare sorted tuples at storage precision.
def sorted_rows(array):
    return array[np.lexsort(array.T[::-1])]


local = sorted_rows(full[mask])
remote = sorted_rows(np.c_[xyz.x, xyz.y, xyz.z, xyz.classification])
assert np.array_equal(local, remote)
(ROOT / "evidence/copc-window.json").write_text(
    json.dumps(
        dict(
            tile=url,
            whole_tile_count=n,
            bounds_2955=[*low, *high],
            streamed_points=len(remote),
            exact_match=True,
            elapsed_s=time.perf_counter() - tick,
            transport="laspy HTTP range reader, 3 fetch threads",
        ),
        indent=2,
    )
    + "\n"
)
