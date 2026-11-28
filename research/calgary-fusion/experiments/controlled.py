"""Synthetic 20 m hillside. Grid spacing, a surveyed breakline and a hidden object."""

import numpy as np
from matplotlib import pyplot as plt
from rasterio.transform import from_origin
from slopepack.scene_glb import write_glb
from slopepack.scene_geometry import Mesh
from slopepack.packschema import Origin
from reconstruct import ROOT, grid_obj, stats, save

STEP_X = 10.0


def truth(x, y):
    return 0.18 * x + 0.05 * y + 0.8 * (x >= STEP_X)


def main():
    path = ROOT / "scenes" / "controlled"
    path.mkdir(exist_ok=True)
    # Withhold a regular evaluation lattice from every interpolation grid.
    a = np.arange(1.013, 19, 0.037)
    b = np.arange(1.019, 19, 0.079)
    px, py = np.meshgrid(a, b)
    ref = truth(px, py)
    metrics = {}
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    ax.plot(a, truth(a, 10), color="black", lw=2, label="Known surface")
    for res in [2.0, 1.0, 0.2]:
        t = from_origin(0, 20, res, res)
        n = round(20 / res)
        rr, cc = np.indices((n, n))
        x, y = t @ (cc + 0.5, rr + 0.5)
        z = truth(x, y)
        # Both triangles on this particular surface interpolate identically to a
        # 1D piecewise linear function of x plus the exact linear y term.
        pred = np.interp(px, x[0], z[-1] - 0.05 * y[-1]) + 0.05 * py
        vals = stats(pred - ref)
        vals["max_m"] = float(abs(pred - ref).max())
        metrics[str(res)] = vals
        g = grid_obj(z, t, Origin(e=0, n=0, h=0, method="Synthetic local zero"))
        (path / ("grid-" + str(res) + "m.glb")).write_bytes(write_glb([("synthetic-ground", g)]))
        ax.plot(a, np.interp(a, x[0], z[-1] - 0.05 * y[-1]) + 0.5, label=f"{res:g} m samples")
    # The two terrain facets meet a vertical wall at the independently specified
    # toe and crest. No triangle bridges the slope discontinuity.
    mesh = Mesh()
    for start, end, step in [(0, 10, 0), (10, 20, 0.8)]:
        bounds = [(start, 0), (end, 0), (end, 20), (start, 20)]
        poly = [(x, y, 0.18 * x + 0.05 * y + step) for x, y in bounds]
        for tri in [(0, 1, 2), (0, 2, 3)]:
            mesh.add(poly[i] for i in tri)
    for tri in [
        ((10, 0, 1.8), (10, 0, 2.6), (10, 20, 3.6)),
        ((10, 0, 1.8), (10, 20, 3.6), (10, 20, 2.8)),
    ]:
        mesh.add(tri)
    (path / "explicit-step.glb").write_bytes(
        write_glb([("synthetic-breakline", mesh.geometry("step"))])
    )
    # A roof masks an alternate doorway and a low object in every nadir cell.
    ground = truth(x, y)
    roof = (x > 3) & (x < 9) & (y > 6) & (y < 13)
    deck = roof & (x < 6)
    outer_a = np.where(roof, 8, ground)
    outer_b = np.maximum(outer_a, np.where(deck, ground + 0.8, ground))
    assert np.array_equal(outer_a, outer_b)
    metrics["occlusion"] = {
        "under_roof_designs": 2,
        "nadir_dsm_max_difference_m": float(abs(outer_a - outer_b).max()),
        "hidden_object_plan_area_m2": float(deck.sum() * 0.2**2),
    }
    save(path / "metrics.json", metrics)
    ax.set(
        xlim=(8.5, 11.5),
        xlabel="East (m)",
        ylabel="Elevation at north 10 m (m)",
        title="Known 0.8 m retaining step on an 18% eastward grade",
    )
    ax.legend()
    fig.savefig(ROOT / "evidence/controlled-step.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
