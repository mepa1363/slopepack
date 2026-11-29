"""Prove the synchronous editing envelope is covered by the registered support triangles."""

import json

import numpy as np
import shapely
from controls import HERE, save, sha
from query import terrain
from shapely.geometry import Point, box


def check(site_name, obs):
    support = obs["support"]
    archive = HERE / obs["assetFile"]
    record = obs["registeredPoints"]
    payload = HERE / record["file"]
    assert sha(payload) == record["contentHash"]
    assert sha(archive) == record["sourceHash"] == obs["asset"]["contentHash"]
    count = record["count"]
    binary = payload.read_bytes()
    assert len(binary) == count * 13
    with np.load(archive, allow_pickle=False) as data:
        points = np.frombuffer(binary, "<f4", count=3 * count).reshape(-1, 3)
        classes = np.frombuffer(binary, "u1", offset=12 * count)
        assert np.array_equal(points, data["registered_enu_m"])
        assert np.array_equal(classes, data["las_class"])
        assert np.array_equal(points[classes == 2], data["ground_vertices_m"])
        vertices = data["ground_vertices_m"][data["triangles"]][:, :, :2].astype(float)
    edge_a, edge_b = vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0]
    assert np.all(edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0] > 0)
    observed = shapely.union_all(shapely.polygons(vertices))
    safe, missing = box(*support["safeBounds"]), box(*support["unsupportedBounds"])
    accepted = safe.difference(missing)
    assert observed.is_valid and observed.covers(accepted)
    xmin, ymin, xmax, ymax = support["bounds"]
    cases = {}
    for x, y in [
        (8.75, -7),
        (9.85, -8.4),
        (10, -7),
        (xmin, 0),
        (xmax, 0),
        (0, ymin),
        (0, ymax),
        (0, 0),
    ]:
        allowed = safe.covers(Point(x, y)) and not missing.covers(Point(x, y))
        assert allowed == (x == 0 and y == 0)
        if (x, y) in [(8.75, -7), (9.85, -8.4), (10, -7)]:
            assert terrain(site_name, x, y)["status"] == "unknown"
        cases[f"{x},{y}"] = bool(allowed)
    return dict(
        acceptedRegionM2=accepted.area,
        actualProjectedSupportM2=observed.area,
        falseAcceptedAreaM2=accepted.difference(observed).area,
        containsWholeAcceptedRegion=bool(observed.covers(accepted)),
        count=count,
        groundCount=int((classes == 2).sum()),
        sourceHash=record["sourceHash"],
        registeredHash=record["contentHash"],
        sourceArraysEqual=True,
        acceptedChecks=cases,
    )


if __name__ == "__main__":
    observations = json.loads((HERE / "observations.json").read_bytes())["sites"]
    save(HERE / "evidence/browser-support.json", {k: check(k, v) for k, v in observations.items()})
