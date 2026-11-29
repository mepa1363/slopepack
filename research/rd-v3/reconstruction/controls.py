"""Generate reproducible synthetic scanner observations, fit controls and score held-out checks."""

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import find_objects, label, maximum_filter
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent / "benchmark.json"
GAP = [9, -8, 11, -6]
STEP = 0.5


def save(path, value):
    path.write_text(json.dumps(value, allow_nan=False, indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def registration(source, target):
    """Four parameters only: yaw plus three Cartesian translations. Row-major ENU."""
    a, b = source - source.mean(0), target - target.mean(0)
    yaw = np.arctan2(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), np.sum(a[:, :2] * b[:, :2]))
    c, s = np.cos(yaw), np.sin(yaw)
    transform = np.eye(4)
    transform[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    transform[:3, 3] = target.mean(0) - source.mean(0) @ transform[:3, :3].T
    return transform


def apply(points, transform):
    return points @ transform[:3, :3].T + transform[:3, 3]


def stats(delta):
    return dict(
        n=len(delta),
        biasM=float(np.mean(delta)),
        medianM=float(np.median(delta)),
        p95AbsM=float(np.percentile(abs(delta), 95)),
        rmseM=float(np.sqrt(np.mean(delta**2))),
    )


def canopy_peaks(enu, heights, bounds, cell, minimum_distance):
    """Rasterize max above-ground height, choose peaks, then suppress overlapping centres."""
    xmin, ymin, xmax, ymax = bounds
    shape = (int(np.ceil((ymax - ymin) / cell)), int(np.ceil((xmax - xmin) / cell)))
    col = np.floor((enu[:, 0] - xmin) / cell).astype(int)
    row = np.floor((enu[:, 1] - ymin) / cell).astype(int)
    valid = (
        (col >= 0)
        & (col < shape[1])
        & (row >= 0)
        & (row < shape[0])
        & (heights >= 2)
        & (heights <= 50)
    )
    image = np.full(shape, -np.inf)
    np.maximum.at(image, (row[valid], col[valid]), heights[valid])
    radius_cells = int(np.ceil(minimum_distance / cell))
    peak_mask = np.isfinite(image) & (image == maximum_filter(image, size=2 * radius_cells + 1))
    components, count = label(peak_mask)
    peaks = []
    for idx, slices in enumerate(find_objects(components, max_label=count), start=1):
        if slices is None:
            continue
        local = np.argwhere(components[slices] == idx)
        r, c = local[0] + [slices[0].start, slices[1].start]
        group = valid & (col == c) & (row == r)
        ids = np.flatnonzero(group)
        p = ids[np.argmax(heights[ids])]
        peaks.append([float(enu[p, 0]), float(enu[p, 1]), float(heights[p])])
    accepted = []
    for point in sorted(peaks, key=lambda peak: -peak[2]):
        if all(np.hypot(point[0] - q[0], point[1] - q[1]) >= minimum_distance for q in accepted):
            accepted.append(point)
    return np.asarray(accepted, dtype=float).reshape(-1, 3)


def browser_points(archive, name):
    """Pack only the already-registered NPZ arrays; LAS class 1 remains unclassified."""
    with np.load(archive, allow_pickle=False) as data:
        positions = np.ascontiguousarray(data["registered_enu_m"], dtype="<f4")
        classes = np.ascontiguousarray(data["las_class"], dtype="uint8")
    if positions.shape != (len(classes), 3) or not np.isfinite(positions).all():
        raise ValueError("Invalid registered cloud")
    payload = HERE / "evidence" / f"{name}-registered.bin"
    payload.write_bytes(positions.tobytes() + classes.tobytes())
    return dict(
        schema=1,
        file="evidence/" + payload.name,
        frame="site ENU metres",
        encoding="little-endian float32 XYZ then uint8 LAS classes",
        count=len(classes),
        sourceHash=sha(archive),
        contentHash=sha(payload),
        byteLength=payload.stat().st_size,
    )


def controls(entry, name):
    site = entry["site"]
    slope = site["slope"]
    rng = np.random.default_rng(812)
    xmin, ymin, xmax, ymax = site["bounds"]
    xs = np.arange(xmin, xmax + STEP / 2, STEP)
    ys = np.arange(ymin, ymax + STEP / 2, STEP)
    x, y = np.meshgrid(xs, ys)
    shape = x.shape
    known = ~((x >= GAP[0]) & (x <= GAP[2]) & (y >= GAP[1]) & (y <= GAP[3]))
    ground = np.column_stack([x[known], y[known], x[known] * slope])
    rings = []
    for tree in site["vegetation"]:
        angle = rng.uniform(0, 2 * np.pi, 500)
        radius = np.sqrt(rng.uniform(0, 1, 500))
        east, north = tree["east"] + radius * np.cos(angle), tree["north"] + radius * np.sin(angle)
        height = tree["heightM"] - 1.25 * radius**2
        rings.append(np.column_stack([east, north, east * slope + height]))
    roof = np.column_stack(
        [
            rng.uniform(-10, -4, 450),
            rng.uniform(3, 9, 450),
            np.full(450, site["house"]["roof_local_m"]),
        ]
    )
    actual = np.vstack([ground, *rings, roof])
    classes = np.r_[np.full(len(ground), 2), np.ones(len(actual) - len(ground))].astype(np.uint8)
    c, s = np.cos(0.34), np.sin(0.34)
    truth = np.array([[c, -s, 0, 2.4], [s, c, 0, -1.8], [0, 0, 1, 0.47], [0, 0, 0, 1]])

    def scan(known_points):
        return apply(known_points, np.linalg.inv(truth)) + rng.normal(
            0, 0.003, size=known_points.shape
        )

    scan_points = scan(actual)
    surveyed = np.array(
        [
            [-10, -8, 0],
            [10, -7, 0],
            [7, 7, 0],
            [-8, 7, 0],
            [-2, -4, 0],
            [6, 4, 0],
            [-5, 2, 0],
            [3, -7, 0],
        ],
        float,
    )
    surveyed[:, 2] = surveyed[:, 0] * slope
    ties = scan(surveyed)
    transform = registration(ties[:4], surveyed[:4])
    erroneous_targets = surveyed[:4] + [0.28, -0.16, 0.11]
    wrong = registration(ties[:4], erroneous_targets)

    def score(matrix):
        error = np.linalg.norm(apply(ties[4:], matrix) - surveyed[4:], axis=1)
        ok = error.max() <= 0.02
        return {
            "rmseM": float(np.sqrt(np.mean(error**2))),
            "maxM": float(error.max()),
            "scale": 1,
            "mode": "registered" if ok else "mesh-only",
            "thresholdM": 0.02,
            "checkErrorsM": error.tolist(),
            "reason": "Four held-out synthetic controls within 2 cm"
            if ok
            else "Held-out control exceeds 2 cm",
            "transform": matrix.ravel().tolist(),
        }

    reg = {"accepted": score(transform), "rejected": score(wrong)}
    assert reg["accepted"]["mode"] == "registered" and reg["rejected"]["mode"] == "mesh-only"
    points = apply(scan_points, transform)
    above = classes != 2
    # Known locked footprint provides the exclusion, irrespective of synthetic point labels.
    above &= ~(
        (points[:, 0] >= -10.05)
        & (points[:, 0] <= -3.95)
        & (points[:, 1] >= 2.95)
        & (points[:, 1] <= 9.05)
    )
    peaks = canopy_peaks(
        points[above], points[above, 2] - points[above, 0] * slope, site["bounds"], 0.25, 1.25
    )
    refs = np.asarray([[t["east"], t["north"], t["heightM"]] for t in site["vegetation"]])
    rows, cols = linear_sum_assignment(cdist(refs[:, :2], peaks[:, :2]))
    assert len(peaks) == len(refs)
    trees = []
    for i, j in zip(rows, cols, strict=True):
        e, n, h = peaks[j]
        trees.append(
            dict(
                id=site["vegetation"][i]["id"],
                east=e,
                north=n,
                heightM=h,
                species=None,
                review="candidate",
                positionErrorM=float(np.linalg.norm(peaks[j, :2] - refs[i, :2])),
                heightErrorM=float(h - refs[i, 2]),
            )
        )
    # Mesh the observed ground only, skipping every cell touching missing support.
    indices = np.full(shape, -1)
    indices[known] = np.arange(len(ground))
    quad = np.stack(
        [indices[:-1, :-1], indices[:-1, 1:], indices[1:, 1:], indices[1:, :-1]], axis=-1
    )
    quad = quad[np.all(quad >= 0, axis=2)]
    faces = np.vstack([quad[:, [0, 1, 2]], quad[:, [0, 2, 3]]]).astype("uint32")
    model = HERE / "evidence" / f"{name}-cloud-mesh.npz"
    np.savez_compressed(
        model,
        source_enu_m=scan_points.astype("float32"),
        registered_enu_m=points.astype("float32"),
        las_class=classes,
        ground_vertices_m=points[: len(ground)].astype("float32"),
        triangles=faces,
        controls_local_m=ties,
        controls_target_m=surveyed,
        corrupt_fit_targets_m=erroneous_targets,
    )
    # A cell disappears if any of its four support vertices is missing. Each
    # boundary vertex can move by its registration noise, including the outer rim.
    max_shift = np.max(abs(points[: len(ground), :2].astype("<f4") - ground[:, :2]), axis=0)
    pad = np.tile(max_shift + 1e-5, 2) * [1, 1, -1, -1]
    safe = np.asarray(site["bounds"]) + pad
    gap = np.asarray(GAP) - (pad + np.array([STEP, STEP, -STEP, -STEP]))
    dz = points[: len(ground), 2] - points[: len(ground), 0] * slope
    building = points[-len(roof) :]
    return dict(
        siteHash=entry["siteHash"],
        confidence="synthetic",
        trees=trees,
        registration=reg,
        support=dict(
            stepM=STEP,
            bounds=site["bounds"],
            unknownBounds=GAP,
            safeBounds=safe.tolist(),
            unsupportedBounds=gap.tolist(),
            unknownVertices=int((~known).sum()),
            measuredVertices=int(known.sum()),
            gridShape=list(shape),
            triangles=len(faces),
        ),
        groundResidual=stats(dz),
        roofResidual=stats(building[:, 2] - site["house"]["roof_local_m"]),
        roofObservedSpanM=np.ptp(building[:, :2], axis=0).tolist(),
        expectedRoofSpanM=[6, 6],
        asset=dict(
            id=f"{name}-registered-points",
            source="Original simulated noisy scanner observations",
            sourceDate="2026-11-28",
            license="CC0-1.0",
            confidence="synthetic",
            contentHash=sha(model),
            transform=transform.ravel().tolist(),
        ),
        assetFile="evidence/" + model.name,
        registeredPoints=browser_points(model, name),
        transformAppliesTo="source_enu_m only",
    )


if __name__ == "__main__":
    benchmark = json.loads(BENCH.read_bytes())
    sites = {name: controls(entry, name) for name, entry in benchmark["sites"].items()}
    save(HERE / "observations.json", dict(schema=1, benchmarkFileSha256=sha(BENCH), sites=sites))
