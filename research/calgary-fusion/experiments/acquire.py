"""Freeze two public park windows. Invoke separately from the offline reconstruction."""

import argparse
import json
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import httpx
import laspy
import numpy as np
import rasterio
from rasterio.windows import from_bounds, Window
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union
from slopepack.geodesy import get_transformer, reproject_geometry, transform_bounds
from slopepack.project import ProjectConfig, LotPaths
from slopepack.sources.hrdem import HrdemClient, download_window, STAC_URL
from slopepack.steps.clip import clip
from slopepack.steps.dem import dem

ROOT = Path(__file__).resolve().parents[1]
CITY = "https://data.calgary.ca"
CLOUD = "https://maps-cartes.services.geo.ca/server_serveur/rest/services/NRCan/lidar_point_cloud_canelevation_en/MapServer/1/query"
GDB = (
    CITY
    + "/api/views/cchr-krqg/files/33eaa584-0e5f-4c70-a093-b222d3077a2f?download=true&filename=Buildings_3D.gdb.zip"
)
TILES = CITY + "/api/views/eink-tu9p/files/6eacea69-c7bf-487e-8c2d-f16768ffcda4?download=true"
PROJECT = "NRCAN-Calgary_West_utm11_2020-1m"
SITES = {
    "riley": ("RILEY PARK", -114.088818, 51.058980, 32),
    "nose": ("NOSE HILL%", -114.1205, 51.1175, 20),
}


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def check_cloud_crs(crs):
    if crs is None or not crs.is_compound:
        raise ValueError("COPC needs both horizontal and vertical CRS")
    codes = [
        part.to_epsg() or part.to_json_dict().get("id", {}).get("code") for part in crs.sub_crs_list
    ]
    if (
        codes != [2955, 6647]
        or crs.axis_info[-1].direction != "up"
        or crs.axis_info[-1].unit_conversion_factor != 1
    ):
        raise ValueError("COPC must be NAD83(CSRS) UTM 11N + CGVD2013 for this adapter")


def download(http, url, path):
    if path.is_file():
        return
    tmp = path.with_suffix(".partial")
    with http.stream("GET", url) as r, tmp.open("wb") as out:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            out.write(chunk)
    tmp.replace(path)


def query(http, dataset, where):
    r = http.get(f"{CITY}/resource/{dataset}.geojson", params={"$where": where, "$limit": 1000})
    r.raise_for_status()
    features = r.json()["features"]
    if len(features) == 1000:
        raise ValueError("Truncated Socrata response")
    return features


def get_city_grid(archive, bounds, dest):
    # Each ATS file includes its own six-line header. Select by actual coverage.
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            if not name.lower().endswith(".asc"):
                continue
            with z.open(name) as data:
                header = dict(data.readline().decode().lower().split() for _ in range(6))
            cell = float(header["cellsize"])
            x = (
                float(header["xllcorner"])
                if "xllcorner" in header
                else float(header["xllcenter"]) - cell / 2
            )
            y = (
                float(header["yllcorner"])
                if "yllcorner" in header
                else float(header["yllcenter"]) - cell / 2
            )
            tile = box(x, y, x + cell * int(header["ncols"]), y + cell * int(header["nrows"]))
            if not tile.covers(box(*bounds)):
                continue
            with rasterio.open("/vsizip/" + str(archive.resolve()) + "/" + name) as ds:
                w = from_bounds(*bounds, ds.transform)
                c, r = np.floor([w.col_off, w.row_off]).astype(int)
                end = np.ceil([w.col_off + w.width, w.row_off + w.height]).astype(int)
                win = Window(c, r, end[0] - c, end[1] - r)
                profile = dict(
                    driver="GTiff",
                    dtype="float32",
                    count=1,
                    width=int(win.width),
                    height=int(win.height),
                    transform=ds.window_transform(win),
                    crs="EPSG:3776",
                    nodata=ds.nodata,
                )
                with rasterio.open(dest, "w", **profile) as out:
                    out.write(ds.read(1, window=win).astype("float32"), 1)
            return name
    raise ValueError("No single City 2 m tile contains the window")


def collect(site, cache, http):
    start = time.monotonic()
    out = ROOT / "inputs" / site
    out.mkdir(parents=True, exist_ok=True)
    park_name, lon, lat, radius = SITES[site]
    x, y = get_transformer("EPSG:4326", "EPSG:2955").transform(lon, lat)
    x, y = round(x), round(y)
    aoi = box(x - radius, y - radius, x + radius, y + radius)
    parks = query(http, "g9tt-m7s3", f"upper(official_park_name) like '{park_name}'")
    park = unary_union(
        [reproject_geometry(shape(f["geometry"]), "EPSG:4326", "EPSG:2955") for f in parks]
    )
    assert park.covers(aoi.buffer(7)), "Window must be within the public park"
    ll = reproject_geometry(aoi, "EPSG:2955", "EPSG:4326")
    receipt = {
        "site": site,
        "public_park": park_name,
        "bbox_2955": list(aoi.bounds),
        "park_margin_m": aoi.distance(park.boundary),
        "source_gdb": GDB,
        "source_city2m": TILES,
    }
    fields = {
        "canopy": ("mn2n-4z98", "multipolygon", ["objectid"]),
        "trees": (
            "tfs4-3wwa",
            "point",
            ["wam_id", "modified_dt", "tree_asset_cd", "species", "common_name", "dbh_cm"],
        ),
        "roofs": ("uc4c-6kbd", "multipolygon", ["obscured", "mod_dt_utc"]),
    }
    for name, (dataset, geom, keys) in fields.items():
        if name == "trees":
            meta = http.get(f"{CITY}/api/views/{dataset}").json()
            geom = next(c["fieldName"] for c in meta["columns"] if c["dataTypeName"] == "point")
        rows = query(http, dataset, f"intersects({geom},'{ll.wkt}')")
        result = []
        for f in rows:
            local = reproject_geometry(shape(f["geometry"]), "EPSG:4326", "EPSG:2955").intersection(
                aoi
            )
            if not local.is_empty:
                result.append(
                    {
                        "properties": {k: f["properties"].get(k) for k in keys},
                        "geometry": mapping(local),
                    }
                )
        save(out / (name + ".json"), result)
    site_data = {
        "name": site,
        "crs": "EPSG:2955",
        "parcel": {"geometry": mapping(aoi)},
        "footprints": [
            {"geometry": r["geometry"]} for r in json.loads((out / "roofs.json").read_text())
        ],
    }
    lot = LotPaths(cache / ("engine-" + site))
    lot.ensure()
    cfg = ProjectConfig(name=site, address="Public park research window")
    cfg.dem.project = PROJECT
    cfg.save(lot.project_yaml)
    save(lot.work / "site.json", site_data)
    dem(lot, HrdemClient(http))
    clip(lot)
    for fname in ["dem.tif", "dem_mask.tif", "dem_sources.json", "dem.tif.provenance.json"]:
        shutil.copyfile(lot.work / fname, out / fname)
    item = http.get(f"{STAC_URL}/collections/hrdem-lidar/items/{PROJECT}")
    item.raise_for_status()
    item = item.json()
    receipt["stac"] = {
        "id": PROJECT,
        "properties": item["properties"],
        "assets": {k: v["href"] for k, v in item["assets"].items() if k in ["dsm", "dtm"]},
    }
    selected = json.loads((out / "dem_sources.json").read_text())["selected"]
    raw = lot.root / selected["raw_file"]
    with rasterio.open(raw) as src:
        bounds = tuple(src.bounds)
    download_window(item["assets"]["dsm"]["href"], bounds, out / "dsm-native.tif", epsg=3979)
    # Also preserve the input DTM before the production grid transform.
    shutil.copyfile(raw, out / "dtm-native.tif")
    city_bounds = transform_bounds(aoi.buffer(5).bounds, "EPSG:2955", "EPSG:3776")
    gdb = cache / "gdb" / "Buildings_3D.gdb"
    temp = cache / (site + "-gdb.json")
    subprocess.run(
        [
            "ogr2ogr",
            "-overwrite",
            "-f",
            "GeoJSON",
            str(temp),
            str(gdb),
            "-spat",
            *map(str, city_bounds),
            "-nlt",
            "MULTIPOLYGONZ",
            "-dim",
            "XYZ",
        ],
        check=True,
    )
    features = []
    for f in json.loads(temp.read_text())["features"]:
        polys = f["geometry"]["coordinates"]
        points = np.array([p for poly in polys for ring in poly for p in ring])
        assert points.shape[1] == 3 and np.ptp(points[:, 2]) > 0
        ex, ny = get_transformer("EPSG:3776", "EPSG:2955").transform(points[:, 0], points[:, 1])
        if np.all(
            (ex >= aoi.bounds[0])
            & (ex <= aoi.bounds[2])
            & (ny >= aoi.bounds[1])
            & (ny <= aoi.bounds[3])
        ):
            features.append(
                {
                    "id": f["properties"]["STRUCT_ID"],
                    "date_field": f["properties"]["DATE_"],
                    "polygons": polys,
                }
            )
    save(out / "building-faces.json", features)
    r = http.get(
        CLOUD,
        params={
            "geometry": ",".join(map(str, ll.bounds)),
            "geometryType": "esriGeometryEnvelope",
            "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects",
            "f": "json",
            "outFields": "*",
            "returnGeometry": "false",
        },
    )
    r.raise_for_status()
    body = r.json()
    assert not body.get("exceededTransferLimit")
    urls = [
        f["attributes"]["url"]
        for f in body["features"]
        if f["attributes"]["project"] == "Calgary_West_utm11_2020"
    ]
    chunks = []
    for url in urls:
        tile = cache / url.split("/")[-1]
        download(http, url, tile)
        with laspy.CopcReader.open(tile) as cr:
            crs = cr.header.parse_crs()
            check_cloud_crs(crs)
            receipt.setdefault("tile_headers", {})[url] = {
                "horizontal_epsg": 2955,
                "vertical_epsg": 6647,
                "point_format": cr.header.point_format.id,
            }
            from laspy.copc import Bounds

            pts = cr.query(Bounds(np.array(aoi.bounds[:2]), np.array(aoi.bounds[2:])))
            chunks.append(np.column_stack((pts.x, pts.y, pts.z, pts.classification)))
            receipt["copc_crs"] = crs.to_wkt()
    assert chunks
    np.savez_compressed(out / "returns.npz", xyz_class=np.concatenate(chunks))
    receipt["copc_tiles"] = urls
    receipt["city_tile"] = get_city_grid(
        cache / "sections.zip", city_bounds, out / "city2m-native.tif"
    )
    receipt["elapsed_s_including_cached_reads"] = time.monotonic() - start
    save(out / "receipt.json", receipt)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    p.add_argument("sites", nargs="*", default=list(SITES))
    args = p.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=120) as http:
        download(http, GDB, args.cache / "buildings.zip")
        download(http, TILES, args.cache / "sections.zip")
        if not (args.cache / "gdb" / "Buildings_3D.gdb").exists():
            with zipfile.ZipFile(args.cache / "buildings.zip") as z:
                z.extractall(args.cache / "gdb")
        for site in args.sites:
            collect(site, args.cache, http)
