"""Pin the facts in docs/adr/0001-data-sources.md to the recorded API responses."""

import json
from pathlib import Path

FIX = Path(__file__).parent / "fixtures" / "sources"


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text())


def test_hrdem_collection_is_lidar_cgvd2013_ogl() -> None:
    c = load("stac_collection_hrdem-lidar.json")
    assert c["id"] == "hrdem-lidar"
    assert c["license"] == "OGL-Canada-2.0"
    assert "CGVD2013" in c["description"]
    assert "EPSG:3979" in c["description"]  # data are reprojected, not native UTM


def test_calgary_item_is_epsg3979_with_dtm_asset() -> None:
    item = load("stac_search_calgary_centre.json")["features"][0]
    assert item["properties"]["proj:epsg"] == 3979
    assert item["assets"]["dtm"]["href"].endswith("-dtm.tif")
    assert item["properties"]["datetime"].startswith("2020")


def test_calgary_datasets_and_roofline_footprints() -> None:
    assert load("socrata_view_9zvu-p8uz.json")["id"] == "9zvu-p8uz"
    bldg = load("socrata_view_uc4c-6kbd.json")
    assert "roof" in bldg["description"].lower()
    assert any(c["dataTypeName"] == "multipolygon" for c in bldg["columns"])
    parcels = load("socrata_view_4bsw-nn7w.json")
    assert any(c["fieldName"] == "multipolygon" for c in parcels["columns"])
    assert (
        "3776"
        in load("socrata_view_cchr-krqg.json")["custom_fields"]["Geospatial Information"][
            "Map Projection"
        ]
    )
