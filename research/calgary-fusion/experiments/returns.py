"""Extract co-registered return attributes and plot measured intensity (no RGB)."""

import sys
from pathlib import Path
import laspy
from laspy.copc import Bounds
import numpy as np
from scipy import ndimage
from matplotlib import pyplot as plt
from reconstruct import ROOT, read, save, stats
from acquire import download, check_cloud_crs
import httpx


def observe(name, cache, http):
    inp = ROOT / "inputs" / name
    receipt = read(inp / "receipt.json")
    bb = np.array(receipt["bbox_2955"])
    subsets = []
    for url in receipt["copc_tiles"]:
        tile = cache / url.split("/")[-1]
        download(http, url, tile)
        with laspy.CopcReader.open(tile) as cr:
            check_cloud_crs(cr.header.parse_crs())
            receipt.setdefault("tile_headers", {})[url] = {
                "horizontal_epsg": 2955,
                "vertical_epsg": 6647,
                "point_format": cr.header.point_format.id,
            }
            q = cr.query(Bounds(bb[:2], bb[2:]))
            cols = [
                q.x,
                q.y,
                q.z,
                q.classification,
                q.intensity,
                q.return_number,
                q.number_of_returns,
                q.withheld,
                q.overlap,
            ]
            subsets.append(np.column_stack(cols))
    save(inp / "receipt.json", receipt)
    a = np.concatenate(subsets)
    src = np.load(inp / "returns.npz")["xyz_class"]
    assert np.array_equal(src, a[:, :4])
    np.savez_compressed(
        inp / "return-attributes.npz",
        intensity=a[:, 4].astype("uint16"),
        return_number=a[:, 5].astype("uint8"),
        number_of_returns=a[:, 6].astype("uint8"),
        withheld=a[:, 7].astype(bool),
        overlap=a[:, 8].astype(bool),
    )
    assert not a[a[:, 3] == 2, 7].any(), "withheld ground requires explicit exclusion"
    print(name, "withheld", int(a[:, 7].sum()), "overlap", int(a[:, 8].sum()))
    arr = np.load(ROOT / "scenes" / name / "aligned.npz")
    w = int(bb[2] - bb[0])
    sz = (w * 4, w * 4)
    col = np.floor((a[:, 0] - bb[0]) * 4).astype(int)
    row = np.floor((bb[3] - a[:, 1]) * 4).astype(int)
    good = (
        (a[:, 7] == 0)
        & (row >= 0)
        & (col >= 0)
        & (row < sz[0])
        & (col < sz[1])
        & (~np.isin(a[:, 3], [7, 18]))
    )
    top = np.full(sz, -np.inf)
    np.maximum.at(top, (row[good], col[good]), a[good, 2])
    ids = np.flatnonzero(good)
    hits = ids[np.isclose(a[ids, 2], top[row[ids], col[ids]], rtol=0, atol=0.001)]
    signal = np.full(sz, np.nan)
    signal[row[hits], col[hits]] = a[hits, 4]
    roof = np.isfinite(arr["city_rooftop"])
    inner = ndimage.binary_erosion(roof)
    diff = arr["dsm"] - arr["city_rooftop"]
    offsets = {}
    if roof.any():
        for east in range(-2, 3):
            for north in range(-2, 3):
                shifted = ndimage.shift(roof.astype(int), (-north, east), order=0, cval=0).astype(
                    bool
                )
                offsets[f"{east},{north}"] = float(
                    (shifted & arr["roof"]).sum() / (shifted | arr["roof"]).sum()
                )
    save(
        ROOT / "evidence" / f"{name}-interpretation.json",
        {
            "offset_sensitivity_iou_east_north_m": offsets,
            "withheld_count": int(a[:, 7].sum()),
            "overlap_flag_count": int(a[:, 8].sum()),
            "multi_return_points": int((a[:, 6] > 1).sum()),
            "occupied_top_return_cells": int(np.isfinite(signal).sum()),
            "total_cells": int(signal.size),
            "roof_interior_outside_city_canopy_dsm_disagreement": stats(
                diff[inner & ~arr["canopy"]]
            ),
            "roof_interior_inside_city_canopy_dsm_disagreement": stats(diff[inner & arr["canopy"]]),
        },
    )
    fig, ax = plt.subplots(1, 3, figsize=(12, 4.4), layout="constrained")
    ax[0].imshow(
        signal,
        cmap="gray",
        vmin=np.nanpercentile(signal, 5),
        vmax=np.nanpercentile(signal, 95),
        extent=(0, w, 0, w),
    )
    ax[0].set_title("Top-return intensity at 25 cm")
    ax[1].imshow(arr["ndsm"], extent=(0, w, 0, w), cmap="viridis")
    ax[1].set_title("Height above ground at 1 m")
    ax[2].imshow(arr["ndsm"], extent=(0, w, 0, w), cmap="gray")

    def outline(mask, color):
        if mask.any():
            ax[2].contour(
                np.arange(w) + 0.5,
                np.arange(w)[::-1] + 0.5,
                mask.astype(float),
                levels=[0.5],
                colors=color,
                linewidths=1,
            )

    outline(roof, "#f16d44")
    outline(arr["canopy"], "#24c993")
    ax[2].set_title("Orange building / green canopy")
    for axy in ax:
        axy.set_xlabel("East (m)")
    fig.suptitle(name.title() + " Park  |  measured returns and dated object evidence")
    fig.savefig(ROOT / "evidence" / f"{name}-returns.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    with httpx.Client(timeout=120, follow_redirects=True) as http:
        for s in ["riley", "nose"]:
            observe(s, Path(sys.argv[1]), http)
