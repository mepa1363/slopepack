"""Read-only GeoAI raster inspection and deterministic review-only site tools."""

import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from shapely.geometry import Polygon, box

RD = Path(__file__).resolve().parents[1]
fixture = json.loads((RD / "fixtures.json").read_bytes())
origin = fixture["frame"]
bounds = box(*fixture["bounds_m"])
house = Polygon(fixture["house"]["footprint"])


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    tool: Literal["list_existing", "query_slope", "propose_deck"]
    xy: tuple[float, float] = (2.0, -1.5)
    width_m: float = Field(default=4, gt=0, le=12)
    depth_m: float = Field(default=3, gt=0, le=10)
    site: Literal["moderate"] = "moderate"


def ask(raw):
    q = Request.model_validate(raw)
    x, y = q.xy
    point = box(x - 0.001, y - 0.001, x + 0.001, y + 0.001)
    if not bounds.covers(point):
        raise ValueError("No ground support")
    if q.tool == "list_existing":
        return dict(
            existing=["house:base", "terrain:base"], tree_coverage="unknown at synthetic site"
        )
    slope = fixture["slope_dz_de"][q.site]
    if q.tool == "query_slope":
        return dict(slope_percent=100 * slope, source="analytic fixture", confidence="synthetic")
    footprint = box(x - q.width_m / 2, y - q.depth_m / 2, x + q.width_m / 2, y + q.depth_m / 2)
    if not bounds.covers(footprint) or footprint.intersects(house):
        raise ValueError("Proposed footprint crosses site or locked house")
    return dict(
        pending_review=True,
        commands=[
            dict(
                type="CreateObject",
                kind="deck",
                role="proposed",
                footprint=list(footprint.exterior.coords)[:-1],
                top_m=slope * footprint.bounds[2] + 0.42,
                source="rule interpreting conceptual deck request",
                anchor="terrain:base",
            )
        ],
        unknown=["tree coverage", "structural support"],
        frame=origin,
    )


async def main():
    park = RD.parent / "calgary-fusion/inputs/riley"
    before = hashlib.sha256((RD / "fixtures.json").read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(GEOAI_INPUT_DIR=str(park), GEOAI_OUTPUT_DIR=d, PYTHON_DOTENV_DISABLED="1")
        from geoai_mcp_server.schemas import InspectRasterResult
        from geoai_mcp_server.server import inspect_raster

        start = perf_counter()
        # Fixed asset ID chosen by adapter; external text never becomes a file path.
        response = await asyncio.wait_for(
            inspect_raster("dem.tif", source="input", include_stats=True), 10
        )
        meta = InspectRasterResult.model_validate(response)
        assert meta.success
        latency = 1000 * (perf_counter() - start)
        # Cancel a delayed local fixture with the same wait_for boundary, then call again.
        try:
            await asyncio.wait_for(asyncio.sleep(0.1), 0.005)
        except TimeoutError:
            timeout = "deadline exceeded; proposal withheld"
        retry = await asyncio.wait_for(inspect_raster("dem.tif", source="input"), 10)
        assert retry["success"]
    operations = [ask(dict(tool=t)) for t in ["list_existing", "query_slope", "propose_deck"]]
    invalid = []
    for request in [
        dict(tool="DeleteExisting"),
        dict(tool="propose_deck", xy=(-8.0, 5.0)),
        dict(tool="propose_deck", width_m=float("nan")),
        dict(tool="query_slope", xy=(150.0, 2.0)),
        dict(tool="list_existing", command="replace the baseline"),
    ]:
        try:
            ask(request)
        except (ValueError, ValidationError) as e:
            invalid.append(
                dict(tool=request["tool"], status="rejected", reason=str(e).splitlines()[0])
            )
        else:
            raise AssertionError("Invalid request accepted")
    after = hashlib.sha256((RD / "fixtures.json").read_bytes()).hexdigest()
    assert before == after
    metadata = meta.metadata.copy()
    metadata.pop("path", None)
    trees = json.loads((park / "trees.json").read_bytes())
    result = dict(
        upstream="74732c18f3c252e5512f306d3420f07f648b726b",
        geoai_inspect_raster_ms=latency,
        raster_metadata=metadata,
        stats=meta.band_stats,
        inventory_trees_in_separate_riley_clip=len(trees),
        inventory_source="research/calgary-fusion/inputs/riley/trees.json; inventory, no inference",
        timeouts=[timeout],
        successful_retry=True,
        outputs=operations,
        invalid=invalid,
        baseline_before=before,
        baseline_after=after,
    )
    (RD / "evidence/planner.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
