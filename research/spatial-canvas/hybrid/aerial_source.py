"""Recover a fixed public park crop from the USDA NAIP 2024 aerial mosaic."""

import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parent
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/collections/naip/items/ca_m_3712213_sw_10_060_20240529"
item = json.load(urlopen(STAC))
href = item["assets"]["image"]["href"]
signed = json.load(
    urlopen("https://planetarycomputer.microsoft.com/api/sas/v1/sign?" + urlencode({"href": href}))
)["href"]
with (
    rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="45"),
    rasterio.open(signed) as ds,
):
    # Golden Gate Park Conservatory of Flowers. Preserve native sampling.
    x, y = Transformer.from_crs(4326, ds.crs, always_xy=True).transform(-122.4604, 37.7726)
    row, col = ds.index(x, y)
    window = Window(col - 128, row - 128, 256, 256)
    rgb = np.moveaxis(ds.read([1, 2, 3], window=window), 0, -1)
    Image.fromarray(rgb).save(ROOT / "public/aerial.png")
    manifest = dict(
        item=STAC,
        url=href,
        date=item["properties"]["datetime"],
        crs=ds.crs.to_string(),
        transform=list(ds.window_transform(window))[:6],
        pixel_size_m=0.6,
        window=[window.col_off, window.row_off, 256, 256],
        attribution="USDA Farm Service Agency, NAIP 2024",
        rights="https://catalog.data.gov/dataset/national-agriculture-imagery-program-naip-imagery",
    )
    (ROOT / "public/aerial-source.json").write_text(json.dumps(manifest, indent=2) + "\n")
