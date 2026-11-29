"""Compare the released OpenGeos WASI executable with analytic and production computations."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import rasterio
from rasterio.transform import from_origin
from scipy.ndimage import binary_erosion

from slopepack.terrain import horn_gradient, slope_pct
from slopepack.wbt import priority_flood_fill

RD = Path(__file__).resolve().parents[1]
binary = Path(sys.argv[1]).resolve()
rows = []


def tool(folder, name, args):
    start = perf_counter()
    proc = subprocess.run(
        [
            "node",
            "--no-warnings",
            str(RD / "field/wasi.mjs"),
            str(binary),
            str(folder),
            name,
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return {
        "wall_ms_cold_process": 1000 * (perf_counter() - start),
        **json.loads(proc.stderr.splitlines()[-1]),
    }


def raster(path):
    with rasterio.open(path) as dataset:
        return dataset.read(1, masked=True).astype(float).filled(np.nan)


def write(path, z):
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=z.shape[1],
        height=z.shape[0],
        count=1,
        dtype="float32",
        crs="EPSG:2955",
        nodata=-9999,
        transform=from_origin(705000, 5659000, 1, 1),
    ) as out:
        out.write(z.astype("float32"), 1)


with tempfile.TemporaryDirectory() as folder:
    scratch = Path(folder)
    for name, slope in json.loads((RD / "fixtures.json").read_bytes())["slope_dz_de"].items():
        plane = np.tile((np.arange(25) - 12) * slope, (21, 1))
        plane[5, 5] = -9999
        write(scratch / "dem.tif", plane)
        row = tool(
            scratch,
            "slope",
            ["--input=/work/dem.tif", "--output=/work/slope.tif", "--units=degrees"],
        )
        result = raster(scratch / "slope.tif")
        core = np.isfinite(horn_gradient(plane, plane != -9999, 1)[0])
        error = result[core] - np.degrees(np.arctan(slope))
        rows.append(
            dict(
                site=name,
                operation="slope",
                shape=list(result.shape),
                horn_valid_max_error_deg=float(np.nanmax(abs(error))),
                full_5x5_support_max_error_deg=float(
                    np.max(
                        abs(
                            result[binary_erosion(plane != -9999, structure=np.ones((5, 5)))]
                            - np.degrees(np.arctan(slope))
                        )
                    )
                ),
                withheld_by_reference_but_finite=int(np.isfinite(result[~core]).sum()),
                centre_hole_preserved=bool(np.isnan(result[5, 5])),
                **row,
            )
        )
    # Drainage depression has a 2x3 m level floor, 0.5 m below its level rim.
    pit = np.ones((21, 25))
    pit[8:10, 9:12] = 0.5
    write(scratch / "dem.tif", pit)
    canonical_fill = priority_flood_fill(pit, np.ones_like(pit, dtype=bool))
    for method in (
        "fill_depressions",
        "fill_depressions_wang_and_liu",
        "fill_depressions_planchon_and_darboux",
    ):
        row = tool(scratch, method, ["--input=/work/dem.tif", "--output=/work/fill.tif"])
        delta = raster(scratch / "fill.tif") - pit
        rows.append(
            dict(
                operation=method,
                expected_m3=3,
                actual_m3=float(delta.sum()),
                slopepack_reference_m3=float((canonical_fill - pit).sum()),
                changed_cells=int((abs(delta) > 1e-6).sum()),
                **row,
            )
        )

    # Use a projected one-metre real DEM window from the checked-in licensed park fixture.
    path = RD.parent / "calgary-fusion/inputs/nose/dem.tif"
    (scratch / "park.tif").write_bytes(path.read_bytes())
    row = tool(
        scratch,
        "slope",
        ["--input=/work/park.tif", "--output=/work/park-slope.tif", "--units=degrees"],
    )
    with rasterio.open(path) as ds:
        cell = ds.res[0]
    z = raster(path)
    ref = np.degrees(np.arctan(slope_pct(*horn_gradient(z, np.isfinite(z), cell)) / 100))
    obs = raster(scratch / "park-slope.tif")
    overlap = np.isfinite(ref) & np.isfinite(obs)
    diff = abs(obs[overlap] - ref[overlap])
    rows.append(
        dict(
            operation="real_park_slope_vs_Horn",
            cell_m=cell,
            pixels=int(diff.size),
            input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            p95_abs_deg=float(np.percentile(diff, 95)),
            max_abs_deg=float(diff.max()),
            unknown_neighbors_finite=int((~np.isfinite(ref) & np.isfinite(obs)).sum()),
            **row,
        )
    )
    # Metric centreline profile and balanced grade preview, analytic independent checks.
    x = np.arange(-11.5, 12)
    z = np.tile(x * 0.12, (20, 1))
    rows.append(
        dict(
            operation="reference_only_flatten_to_zero",
            cut_m3=float(z[z > 0].sum()),
            fill_m3=float(-z[z < 0].sum()),
            analytic_each_m3=0.5 * 12 * 1.44 * 20,
            horizontal_profile_m=24,
            profile_rise_m=24 * 0.12,
            slope_length_m=float(np.hypot(24, 24 * 0.12)),
        )
    )
(RD / "evidence/terrain.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
