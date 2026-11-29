"""Compare above-ground peak detections with a different-epoch public inventory and terrain."""

import json

import numpy as np
import rasterio
from controls import HERE, canopy_peaks, save, sha, stats
from PIL import Image, ImageDraw, ImageFont
from pyproj import CRS
from scipy.ndimage import map_coordinates
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from shapely import contains_xy
from shapely.geometry import shape
from shapely.ops import unary_union

FUSION = HERE.parents[1] / "calgary-fusion"


def assignment(refs, peaks, radius=3):
    if not len(refs) or not len(peaks):
        return []
    cost = cdist(refs, peaks[:, :2])
    # Lexicographic: maximize valid associations, then minimize their total distance.
    prohibitive = radius * (min(len(refs), len(peaks)) + 1)
    rows, cols = linear_sum_assignment(np.where(cost <= radius, cost, prohibitive))
    return [
        (int(i), int(j), float(cost[i, j]))
        for i, j in zip(rows, cols, strict=True)
        if cost[i, j] <= radius
    ]


def roof_dimensions(folder):
    federal = json.loads((folder / "federal-roofs.json").read_bytes())
    city = [shape(row["geometry"]) for row in json.loads((folder / "roofs.json").read_bytes())]
    pairs = []

    def dimensions(polygon):
        coords = np.asarray(polygon.minimum_rotated_rectangle.exterior.coords)
        edges = np.linalg.norm(np.diff(coords, axis=0), axis=1)
        return [float(edges.max()), float(edges.min())]

    for item in federal:
        roof = shape(item["geometry"])
        overlaps = [roof.intersection(outline).area / roof.union(outline).area for outline in city]
        if not overlaps or max(overlaps) <= 0:
            continue
        index = int(np.argmax(overlaps))
        pairs.append(
            dict(
                federalId=item["properties"]["feature_id"],
                cityIndex=index,
                federalPlanSpanM=dimensions(roof),
                cityPlanSpanM=dimensions(city[index]),
                centreDifferenceM=roof.centroid.distance(city[index].centroid),
                footprintIoU=overlaps[index],
                federalQuality=item["properties"].get("qltylvl_en"),
            )
        )
    return dict(cityCount=len(city), federalCount=len(federal), positiveOverlapPairs=pairs)


def analyze(site):
    folder = FUSION / "inputs" / site
    metadata = json.loads((folder / "receipt.json").read_bytes())
    assert [
        item.to_json_dict()["id"]["code"]
        for item in CRS.from_wkt(metadata["copc_crs"]).sub_crs_list
    ] == [2955, 6647]
    bounds = np.array(metadata["bbox_2955"])
    points = np.load(folder / "returns.npz")["xyz_class"]
    attrs = np.load(folder / "return-attributes.npz")
    with rasterio.open(folder / "dem.tif") as ds:
        assert ds.crs.to_epsg() == 2955
        x, y = ~ds.transform * (points[:, 0], points[:, 1])
        ground = map_coordinates(
            ds.read(1, masked=True).astype(float).filled(np.nan),
            [y - 0.5, x - 0.5],
            order=1,
            mode="constant",
            cval=np.nan,
        )
    height = points[:, 2] - ground
    eligible = ~attrs["withheld"] & ~attrs["overlap"] & np.isfinite(ground)
    canopy = json.loads((folder / "canopy.json").read_bytes())
    canopy_mask = unary_union([shape(f["geometry"]) for f in canopy])
    roofs = unary_union(
        [shape(f["geometry"]) for f in json.loads((folder / "roofs.json").read_bytes())]
    ).buffer(1)
    first = (
        eligible
        & (attrs["return_number"] == 1)
        & np.isin(points[:, 3], [1, 3, 4, 5])
        & ~contains_xy(roofs, points[:, 0], points[:, 1])
    )
    inventory = json.loads((folder / "trees.json").read_bytes())
    refs = np.asarray([f["geometry"]["coordinates"][:2] for f in inventory]).reshape(-1, 2)
    # Fixed local grid in metres; vary peak suppression independently of the reference inventory.
    rows = []
    for minimum_distance in [1.5, 2.5, 4]:
        peaks = canopy_peaks(points[first], height[first], bounds, 1, minimum_distance)
        matches = assignment(refs, peaks)
        rows.append(
            dict(
                minimumDistanceM=minimum_distance,
                candidateCount=len(peaks),
                candidatesInside2022Canopy=int(
                    contains_xy(canopy_mask, peaks[:, 0], peaks[:, 1]).sum()
                ),
                referenceCount=len(refs),
                associationsAt3m=len(matches),
                candidateAssociationFraction=len(matches) / len(peaks) if len(peaks) else None,
                referenceAssociationFraction=len(matches) / len(refs) if len(refs) else None,
                associationDistancesM=[e for _, _, e in matches],
                candidates=[
                    dict(
                        east=float(p[0]),
                        north=float(p[1]),
                        heightM=float(p[2]),
                        species=None,
                        review="candidate",
                    )
                    for p in peaks
                ],
                matches=matches,
            )
        )
    ground_delta = height[eligible & (points[:, 3] == 2)]
    source_files = [
        "returns.npz",
        "return-attributes.npz",
        "receipt.json",
        "canopy.json",
        "roofs.json",
        "federal-roofs.json",
        "trees.json",
        "dem.tif",
    ]
    result = dict(
        bbox2955=bounds.tolist(),
        survey="October 2020",
        units="m",
        datum="CGVD2013",
        inventoryStatus="Public tree inventory; mixed update dates and unknown completeness",
        cloudCount=len(points),
        groundResidual=stats(ground_delta),
        roofExclusionBufferM=1,
        canopyPolygons=len(canopy),
        roofComparison=roof_dimensions(folder),
        heightValidation="No independently measured crown heights available",
        sweeps=rows,
        sources={f: sha(folder / f) for f in source_files},
    )
    return result, refs, points[first], height[first]


def map_panel(site, result, refs, points, height):
    size = 435
    panel = Image.new("RGB", (size, 494), "#f7f5ee")
    d = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=16)
    bounds = np.array(result["bbox2955"])

    def pixel(x, y):
        return (
            int(18 + (x - bounds[0]) / (bounds[2] - bounds[0]) * (size - 36)),
            int(423 - (y - bounds[1]) / (bounds[3] - bounds[1]) * 386),
        )

    d.rectangle([18, 37, size - 18, 423], fill="#ebe7d8", outline="#777777")
    selected = height >= 2
    for (x, y, *_), h in zip(points[selected], height[selected], strict=True):
        tone = int(140 - min(h, 25) * 3)
        d.point(pixel(x, y), fill=(tone, 145, tone))
    for x, y in refs:
        u, v = pixel(x, y)
        d.ellipse([u - 3, v - 3, u + 3, v + 3], outline="#a44123", width=2)
    trial = result["sweeps"][1]
    for p in trial["candidates"]:
        u, v = pixel(p["east"], p["north"])
        d.line([u - 4, v, u + 4, v], fill="#003a76", width=2)
        d.line([u, v - 4, u, v + 4], fill="#003a76", width=2)
    d.text((18, 10), site + "  |  North up", font=font, fill="#163a34")
    d.text(
        (18, 436),
        f"{trial['candidateCount']} peaks (+)   {len(refs)} inventory stems (O)",
        font=font,
        fill="#163a34",
    )
    d.text(
        (18, 461), "Green marks first returns 2 m or more above ground", font=font, fill="#163a34"
    )
    return panel


if __name__ == "__main__":
    results = {}
    panels = []
    for name in ["riley", "nose"]:
        data, refs, points, height = analyze(name)
        results[name] = data
        panels.append(
            map_panel(
                name.title() + " Park" if name == "riley" else "Nose Hill Park",
                data,
                refs,
                points,
                height,
            )
        )
    combined = Image.new("RGB", (870, 534), "#f7f5ee")
    for i, panel in enumerate(panels):
        combined.paste(panel, (435 * i, 0))
    footer = ImageDraw.Draw(combined)
    footer.text(
        (18, 495),
        "Derived from NRCan Calgary West 2020 LiDAR (© Airborne Imaging Inc.) "
        "and City of Calgary open data.",
        font=ImageFont.load_default(size=13),
        fill="#163a34",
    )
    footer.text(
        (18, 514),
        "Contains information licensed under the Open Government Licences "
        "of Canada and the City of Calgary.",
        font=ImageFont.load_default(size=13),
        fill="#163a34",
    )
    combined.save(HERE / "evidence/park-canopy.png")
    save(HERE / "evidence/parks.json", results)
