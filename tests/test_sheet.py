"""Print the synthetic terrace pack and inspect the Chromium PDF."""

import re
import shutil
import subprocess

import pytest

from slopepack.packschema import Layers, Pack, PolygonLayer
from slopepack.steps.package import package
from slopepack.steps.sheet import sheet_html, write_sheet
from tests.test_package import _with_options


@pytest.fixture
def sheet_lot(lot):
    _with_options(lot)
    package(lot)
    return lot


def test_sheet_is_one_letter_landscape_page(sheet_lot) -> None:
    pdf = (sheet_lot.pack / "sheet.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    assert re.search(rb"/MediaBox\s*\[0 0 792 612\]", pdf)
    assert len(pdf) < 200_000


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="system PDF text extractor not installed")
def test_sheet_prints_checked_values_and_provenance(sheet_lot) -> None:
    result = subprocess.run(
        ["pdftotext", str(sheet_lot.pack / "sheet.pdf"), "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    text = " ".join(result.stdout.split())
    for item in (
        "1000.0 ± 0.3 m",
        "Option A",
        "12 ± 9 m³ (1 to 37)",
        "30 ± 20 m³ (10 to 80)",
        "A-1",
        "permit review required",
        "the drainage zone, minimum slope or foundation offset is a placeholder",
        "property-line setbacks",
        "2020-10-08",
        "EPSG:2955",
        "CGVD2013",
        "Not a legal survey",
    ):
        assert item in text


def test_no_pdf_invalidates_package_and_removes_existing_sheet(sheet_lot) -> None:
    pdf = sheet_lot.pack / "sheet.pdf"
    assert pdf.exists()
    assert package(sheet_lot)["skipped"]
    assert not package(sheet_lot, no_pdf=True)["skipped"]
    assert not pdf.exists()
    assert package(sheet_lot, no_pdf=True)["skipped"]
    assert not package(sheet_lot)["skipped"]
    assert pdf.exists()


def test_plan_is_grid_north_up_and_scale_bar_uses_the_plan_scale(sheet_lot) -> None:
    pack = Pack.model_validate_json((sheet_lot.pack / "pack.json").read_text())
    # A 30 m × 40 m parcel fits the 270-unit drawing height at 6.75 units per metre.
    ring = [(0.0, 0.0), (30.0, 0.0), (30.0, 40.0), (0.0, 40.0), (0.0, 0.0)]
    layers = Layers(parcel=PolygonLayer(polygons=[[ring]]), footprints=[], spots=[], contours=[])
    html = sheet_html(pack.model_copy(update={"layers": layers}))
    assert 'd="M98.75,282.50 301.25,282.50 301.25,12.50 98.75,12.50 98.75,282.50Z"' in html
    assert 'd="M18,299 v-6 h67.50 v6"' in html
    assert "Grid N" in html and ">10 m</text>" in html


def test_sheet_fits_three_options_with_several_walls(sheet_lot, tmp_path) -> None:
    pack = Pack.model_validate_json((sheet_lot.pack / "pack.json").read_text())
    assert pack.checks is not None
    baseline = pack.checks.options[0]
    options = [
        baseline.model_copy(
            update={
                "option": option,
                "walls": [
                    baseline.walls[0].model_copy(update={"id": f"{option}-{number}"})
                    for number in range(1, 5)
                ],
            }
        )
        for option in ("A", "B", "C")
    ]
    checks = pack.checks.model_copy(update={"options": options})
    path = tmp_path / "three-options.pdf"
    write_sheet(pack.model_copy(update={"checks": checks}), path)
    assert len(re.findall(rb"/Type\s*/Page\b", path.read_bytes())) == 1


def test_definite_permit_shows_partially_sampled_wall_coverage(sheet_lot) -> None:
    pack = Pack.model_validate_json((sheet_lot.pack / "pack.json").read_text())
    option = pack.options[0]
    wall = option.walls[0]
    missing = [(chainage, None, None) for chainage, _, _ in wall.samples[:3]]
    wall = wall.model_copy(update={"samples": missing + wall.samples[3:]})
    option = option.model_copy(update={"walls": [wall]})
    html = sheet_html(pack.model_copy(update={"options": [option]}))
    assert "highest known 1.30 m" in html
    assert "permit review required" in html
    assert "3 wall samples have no data" in html
