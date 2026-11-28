"""Freeze independent catalogue comparisons and the public Canadian coverage probes."""

import argparse
import json
import shutil
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import httpx
from shapely.geometry import box, mapping, shape
from acquire import (
    ROOT,
    CITY,
    CLOUD,
    STAC_URL,
    SITES,
    download,
    save,
    query,
    reproject_geometry,
    get_transformer,
)

FED = "https://ftp.maps.canada.ca/pub/nrcan_rncan/extraction/auto_building/shp/Autobuilding_AB_Calgary_West_utm11_2020_shp.zip"
CATALOGUES = [
    "eink-tu9p",
    "cchr-krqg",
    "mn2n-4z98",
    "tfs4-3wwa",
    "uc4c-6kbd",
    "4bsw-nn7w",
    "g9tt-m7s3",
    "gkdx-amfn",
    "798f-7jh6",
]
PROBES = {
    "Riley Park": (-114.088818, 51.058980),
    "Nose Hill Park": (-114.1205, 51.1175),
    "Stanley Park Vancouver": (-123.145, 49.302),
    "Mount Royal Montreal": (-73.588, 45.505),
    "Iqaluit public centre": (-68.517, 63.747),
}


def fetch_meta(i):
    r = httpx.get(f"{CITY}/api/views/{i}", timeout=60)
    r.raise_for_status()
    a = r.json()
    return dict(
        id=i,
        name=a["name"],
        dataset_updated_unix=a.get("rowsUpdatedAt"),
        metadata=a.get("metadata", {}).get("custom_fields", {}),
        attachments=[
            (b.get("name"), b.get("assetId")) for b in a.get("metadata", {}).get("attachments", [])
        ],
    )


def coverage(kv):
    name, (x, y) = kv
    bbox = ",".join(map(str, [x - 0.0001, y - 0.0001, x + 0.0001, y + 0.0001]))
    result = {"area": name, "bbox": bbox}
    for typ, url, params in [
        (
            "hrdem_lidar",
            STAC_URL + "/search",
            {"collections": "hrdem-lidar", "bbox": bbox, "limit": 50},
        ),
        (
            "federal_cloud",
            CLOUD,
            {
                "geometry": bbox,
                "geometryType": "esriGeometryEnvelope",
                "inSR": 4326,
                "spatialRel": "esriSpatialRelIntersects",
                "f": "json",
                "outFields": "project,tile_name",
                "returnGeometry": "false",
            },
        ),
    ]:
        r = httpx.get(url, params=params, timeout=60, follow_redirects=True)
        r.raise_for_status()
        j = r.json()
        assert "features" in j and not j.get("exceededTransferLimit") and len(j["features"]) < 50
        result[typ] = [
            {"id": f["id"], "roles": sorted(f["assets"])}
            if typ == "hrdem_lidar"
            else f["attributes"]
            for f in j["features"]
        ]
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    a = ap.parse_args()
    with httpx.Client(timeout=100, follow_redirects=True) as h:
        src = a.cache / "federal-buildings.zip"
        download(h, FED, src)
        with zipfile.ZipFile(src) as z:
            z.extractall(a.cache / "fed")
        shp = next((a.cache / "fed").rglob("*.shp"))
        for site, (_, lon, lat, radius) in SITES.items():
            out = ROOT / "inputs" / site
            ex, ny = get_transformer("EPSG:4326", "EPSG:2955").transform(lon, lat)
            ex, ny = round(ex), round(ny)
            area = box(ex - radius, ny - radius, ex + radius, ny + radius)
            ll = reproject_geometry(area, "EPSG:2955", "EPSG:4326")
            geom = next(
                c["fieldName"]
                for c in h.get(f"{CITY}/api/views/tfs4-3wwa").json()["columns"]
                if c["dataTypeName"] == "point"
            )
            records = query(h, "tfs4-3wwa", f"intersects({geom},'{ll.wkt}')")
            trees = [
                {
                    "geometry": mapping(
                        reproject_geometry(shape(f["geometry"]), "EPSG:4326", "EPSG:2955")
                    ),
                    "properties": {
                        k: f["properties"].get(k)
                        for k in (
                            "wam_id",
                            "tree_asset_cd",
                            "species",
                            "common_name",
                            "dbh_cm",
                            "modified_dt",
                        )
                    },
                }
                for f in records
            ]
            save(out / "trees.json", trees)
            shutil.copyfile(
                a.cache / ("engine-" + site) / "work" / "dem.tif.provenance.json",
                out / "dem.tif.provenance.json",
            )
            cmd = [
                "ogr2ogr",
                "-f",
                "GeoJSON",
                "/vsistdout/",
                str(shp),
                "-spat",
                *map(str, ll.bounds),
                "-spat_srs",
                "EPSG:4326",
                "-t_srs",
                "EPSG:2955",
            ]
            rows = json.loads(subprocess.check_output(cmd))["features"]
            features = []
            for f in rows:
                clip = shape(f["geometry"]).intersection(area)
                if not clip.is_empty:
                    features.append({"properties": f["properties"], "geometry": mapping(clip)})
            save(out / "federal-roofs.json", features)
    with ThreadPoolExecutor(4) as pool:
        save(ROOT / "evidence/city-catalogue.json", list(pool.map(fetch_meta, CATALOGUES)))
        save(
            ROOT / "evidence/coverage.json",
            {"queried": str(date.today()), "results": list(pool.map(coverage, PROBES.items()))},
        )
