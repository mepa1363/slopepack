"""Offline end-to-end pack with analytic, committed engineering answers."""

import base64
import csv
import gzip
import json
import re
from pathlib import Path
from time import monotonic

import ezdxf
import pytest
import rasterio
from shapely.geometry import LineString, MultiPolygon, Point, box, mapping
from typer.testing import CliRunner

from slopepack import cli, gdalcli
from slopepack.geodesy import reproject_geometry
from tests.conftest import make_ramp_cog
from tests.synthetic import feature, write_options
from tests.test_dem_step import _client as dem_client
from tests.test_dem_step import _payload
from tests.test_package import _with_options
from tests.test_resolve import ADDRESS
from tests.test_resolve import _client as city_client

GOLDEN = Path(__file__).parent / "fixtures" / "golden_pack_numbers.json"


def _numeric_fields(node, path=""):
    # Ignore tool-specific metadata and sub-micrometre projection noise.
    if isinstance(node, (int, float)):
        yield path, round(node, 7) if isinstance(node, float) else node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _numeric_fields(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _numeric_fields(value, f"{path}[{i}]")


def _city_geometry(geometry):
    return mapping(reproject_geometry(geometry, "EPSG:2955", "EPSG:4617"))


@pytest.fixture
def offline_run(lot, tmp_path: Path, monkeypatch):
    # Keep the projected parcel away from raster cell edges, and the roof segments
    # away from exact sampling-step multiples, when PROJ round-trips the source.
    building = {
        "multipolygon": _city_geometry(MultiPolygon([box(705010, 5659010, 705020.1, 5659020.1)]))
    }
    parcel = {
        "multipolygon": _city_geometry(
            MultiPolygon([box(705000.25, 5659000.25, 705030.25, 5659040.25)])
        ),
        "roll_number": "000000001",
        "address": ADDRESS,
        "cpid": "100000001",
    }
    point = _city_geometry(Point(705015, 5659020))
    lon, lat = point["coordinates"]
    address = {"address": ADDRESS, "longitude": str(lon), "latitude": str(lat), "point": point}
    city = city_client(parcels=[parcel], addresses=[address], buildings=[building])
    tile = tmp_path / "synthetic-hrdem.tif"
    make_ramp_cog(tile)
    with rasterio.open(tile, "r+") as dataset:
        dataset.write(dataset.read(1) * 0 + 1000, 1)
    hrdem = dem_client(_payload(str(tile)))
    monkeypatch.setattr(cli, "get_secret", lambda _name: None)
    monkeypatch.setattr(cli, "CalgaryClient", lambda _http: city)
    monkeypatch.setattr(cli, "HrdemClient", lambda _http: hrdem)
    if not cli.VIEWER_HTML.exists():
        template = tmp_path / "index.html"
        template.write_text(
            '<script type="application/json" id="pack"></script>'
            '<script type="application/octet-stream" id="terrain"></script>'
        )
        monkeypatch.setattr(cli, "VIEWER_HTML", template)
    return lot


def _run(lot) -> None:
    start = monotonic()
    result = CliRunner().invoke(cli.app, ["run", "--lot", str(lot.root)])
    assert result.exit_code == 0, result.output or repr(result.exception)
    assert monotonic() - start < 120
    for name in ("index.html", "sheet.pdf", "site.dxf", "pack.json"):
        assert (lot.pack / name).is_file()
    assert sum(p.stat().st_size for p in lot.pack.rglob("*") if p.is_file()) < 2_000_000


def test_golden_pack(offline_run) -> None:
    lot = offline_run
    # An 80 m² terrace fifty centimetres below the plane cuts 40 m³. The adjacent
    # 80 m² terrace a metre above it fills 80 m³. Their shared edge retains 1.5 m.
    # Both footprints sit beyond the building’s inferred-ground margin.
    low = feature(box(705002, 5659024, 705012, 5659032), option="A", level_m=999.5, surface="lawn")
    high = feature(box(705012, 5659024, 705022, 5659032), option="A", level_m=1001, surface="patio")
    wall = feature(LineString([(705012, 5659024), (705012, 5659032)]), option="A", type="block")
    write_options(lot.root / "options.gpkg", terraces=[low, high], walls=[wall], keep=[])
    _run(lot)

    pack = json.loads((lot.pack / "pack.json").read_text())
    origin = pack["origin"]
    assert (origin["e"], origin["n"], origin["h"]) == (705015, 5659020, 1000)
    assert (origin["crs"], origin["vdatum"]) == ("EPSG:2955", "CGVD2013")
    assert {spot["h"] for spot in pack["layers"]["spots"]} == {1000}
    if pack["heightfield"]["encoding"] == "gzip":
        html = (lot.pack / "index.html").read_text()
        for slot, path in (("pack", "pack.json"), ("terrain", "terrain.bin.gz")):
            data = re.search(rf'<script[^>]*id="{slot}"[^>]*>(.*?)</script>', html)
            assert data
            embedded = gzip.decompress(base64.b64decode(data[1]))
            on_disk = (lot.pack / path).read_bytes()
            assert embedded == (gzip.decompress(on_disk) if slot == "terrain" else on_disk)
    checks = json.loads((lot.work / "checks.json").read_text())
    assert checks == pack["checks"]
    assert dict(_numeric_fields(pack)) == json.loads(GOLDEN.read_text())
    (option,) = checks["options"]
    assert option["option"] == "A"
    assert (option["cut_m3"]["value"], option["fill_m3"]["value"]) == pytest.approx((40, 80))
    assert option["cut_m3"]["low"] == pytest.approx(14.70177872, abs=1e-6)
    assert option["cut_m3"]["high"] == pytest.approx(65.29822128, abs=1e-6)
    (wall_check,) = option["walls"]
    assert wall_check["max_height_m"]["value"] == 1.5
    assert wall_check["permit"] is True and option["drainage"]["status"] == "unknown"

    msp = ezdxf.readfile(lot.pack / "site.dxf").modelspace()
    (dxf_wall,) = msp.query('LWPOLYLINE[layer=="OPT_A_WALL"]')
    assert list(map(tuple, dxf_wall.get_points("xy"))) == [(705012, 5659024), (705012, 5659032)]
    assert sorted(e.dxf.elevation for e in msp.query('LWPOLYLINE[layer=="OPT_A_TERRACE"]')) == [
        999.5,
        1001.0,
    ]

    data = lot.pack / "data"
    vectors = json.loads((data / "site.geojson").read_text())
    spot = next(f for f in vectors["features"] if f["properties"]["layer"] == "spots")
    assert spot["geometry"]["coordinates"] == pytest.approx((-114.07493811, 51.04590296), abs=1e-8)
    assert spot["properties"]["vertical_datum"] == "CGVD2013"
    assert spot["properties"]["z"] == 1000
    assert gdalcli.layer_srs_epsg(data / "site.gpkg", "spots") == 2955
    with (data / "spots.csv").open(newline="") as file:
        first = next(csv.DictReader(file))
    assert float(first["z"]) == 1000 and first["status"] == "measured"
    with (data / "checks.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    cut = next(row for row in rows if row["check"] == "cut_m3")
    assert float(cut["value"]) == pytest.approx(40) and cut["status"] == "designed"
    assert float(cut["sigma"]) > 0 and cut["provenance"]


def test_run_without_options_still_builds_the_complete_pack(offline_run) -> None:
    lot = offline_run
    _run(lot)
    assert json.loads((lot.pack / "pack.json").read_text())["checks"] is None
    assert (lot.pack / "data" / "checks.csv").read_text().startswith("option,check,")
    assert not (lot.work / "checks.json").exists()


def test_conflict_csv_preserves_fail_and_provenance(lot) -> None:
    from slopepack.steps.package import package

    _with_options(lot)
    package(lot, no_pdf=True)
    with (lot.pack / "data" / "checks.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    verdict = next(row for row in rows if row["check"] == "conflicts[1]")
    assert verdict["option"] == "A" and verdict["status"] == "fail"
    assert "terrace_overlaps_keep" in verdict["reason"]
    assert verdict["provenance"] == "checks.options"
