"""Inspect the archived public source pairs through Studio's normal Site workspace."""

import json
import threading
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from playwright.sync_api import expect, sync_playwright

from slopepack.project import LotPaths, hash_files
from slopepack.sources.hrdem import HrdemClient, HrdemItem
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.surfaces import acquire_surfaces, read_surfaces
from slopepack.studio.engine import VIEWER, preview_pack
from slopepack.studio.server import DIST, make_server

pytestmark = pytest.mark.viewer
ROADMAP = Path(__file__).resolve().parents[2] / "docs" / "SlopePack-Digital-Twin-Roadmap.docx"


@pytest.mark.parametrize(
    ("park", "paired", "highest"),
    [("riley", 5456, "25.23"), ("nose", 2480, "0.35")],
)
def test_site_observation_layers_preserve_plan_and_grade(
    tmp_path, monkeypatch, park, paired, highest
):
    if not (DIST / "studio.html").exists():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    with ZipFile(ROADMAP) as doc:
        archive = doc.read("word/embeddings/Public-parks.zip")
    with ZipFile(BytesIO(archive)) as public:
        public.extractall(tmp_path, [name for name in public.namelist() if name.startswith(park)])
    fixture = tmp_path / park
    lot = LotPaths(fixture / "lot-inputs")
    clip(lot)
    derive(lot)
    # Clipping produces a fresh ground revision on this GDAL build. Replay the
    # verified native source pair so its receipt binds to that actual revision.
    scene = fixture / "scene"
    original = scene / "observations"
    manifest = json.loads((scene / "scene.json").read_bytes())
    receipt = read_surfaces(original, manifest["accepted_surface_sha256"])
    selected = json.loads((lot.work / "dem_sources.json").read_bytes())["selected"]
    client = Mock(spec=HrdemClient)
    client.item.return_value = HrdemItem(
        receipt.project,
        str(receipt.acquisition),
        selected["resolution_m"],
        receipt.source_epsg,
        str(receipt.dtm_source),
        str(receipt.dsm_source),
    )

    def replay_dsm(href, bounds, dest, *, epsg):
        assert href == str(receipt.dsm_source) and epsg == receipt.source_epsg
        copyfile(original / "dsm-native.tif", dest)

    monkeypatch.setattr("slopepack.steps.surfaces.download_window", replay_dsm)
    observed = acquire_surfaces(lot, client, lot.root / "observations")
    assert observed.hashes["dtm-native.tif"] == receipt.hashes["dtm-native.tif"]
    preview_pack(lot)
    staged = lot.root / ".studio" / "preview-work"
    lot.pack.mkdir(exist_ok=True)
    for name in ("pack.json", "index.html", "terrain.bin.gz"):
        (lot.pack / name).write_bytes((staged / name).read_bytes())
    terrain = lot.work / "dem.tif"
    before = hash_files([terrain], lot.root)
    with make_server(fixture) as server, sync_playwright() as runtime:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            with runtime.chromium.launch() as browser:
                page = browser.new_page()
                page.goto(f"{server.origin}/#session={server.session}")
                page.get_by_role("button", name="Open", exact=True).click()
                expect(page.get_by_text("Analysis window", exact=False)).to_be_visible()
                expect(
                    page.get_by_text("Public park demonstration window", exact=False)
                ).to_be_visible()
                page.get_by_role("button", name="Plan", exact=True).click()
                plan = page.locator(".plan-map")
                plan.click()
                probe = plan.locator("circle.probe")
                expect(probe).to_have_count(1)
                viewbox = plan.get_attribute("viewBox")
                position = (probe.get_attribute("cx"), probe.get_attribute("cy"))
                page.get_by_text("Where these numbers come from", exact=False).click()
                page.get_by_text("Federal surface observations", exact=True).click()
                observation = page.get_by_role("combobox", name="Observation layer")
                expect(page.get_by_text(f"{paired} paired cells", exact=False)).to_be_visible()
                observation.select_option("1")
                expect(page.get_by_role("img", name="Upper surface.", exact=False)).to_be_visible()
                observation.select_option("2")
                expect(
                    page.get_by_role("img", name=f"to light {highest} m.", exact=False)
                ).to_be_visible()
                assert plan.get_attribute("viewBox") == viewbox
                assert (probe.get_attribute("cx"), probe.get_attribute("cy")) == position
                expect(page.get_by_role("heading", name="Point inspector")).to_be_visible()
                if park == "nose":
                    package(lot, viewer_html=VIEWER, no_pdf=True)
                    page.reload()
                    page.get_by_text("Where these numbers come from", exact=False).click()
                    page.get_by_text("Federal surface observations", exact=True).click()
                    expect(
                        page.get_by_text("No paired federal observations included in this preview.")
                    ).to_be_visible()
                    expect(observation).to_have_count(0)
        finally:
            server.shutdown()
            thread.join()
    assert hash_files([terrain], lot.root) == before
