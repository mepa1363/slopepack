"""Exercise acquisition, publication and invalidation without contacting providers."""

import json
import shutil

import numpy as np
import pytest
import rasterio

from slopepack.sources.hrdem import HrdemItem
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.scene import compile_scene
from slopepack.steps.surfaces import FILES, acquire_surfaces, read_surfaces
from tests.conftest import make_plane_lot


def test_signed_surfaces_remain_separate_from_grade(lot, tmp_path, monkeypatch):
    make_plane_lot(lot, a=0, b=-0.1)
    source = lot.work / "dem_sources.json"
    doc = json.loads(source.read_bytes())
    doc.update(kind="hrdem", licence="OGL-Canada-2.0", collection="hrdem-lidar")
    selected = doc["selected"]
    selected["source_href"] = "https://example.org/ground.tif"
    source.write_text(json.dumps(doc))
    clip(lot)
    raw = lot.root / selected["raw_file"]
    top = tmp_path / "upper.tif"
    shutil.copyfile(raw, top)
    with rasterio.open(top, "r+") as ds:
        ds.write(ds.read(1) - 2, 1)
    item = HrdemItem(
        selected["id"],
        selected["acquired"],
        1,
        2955,
        selected["source_href"],
        "https://example.org/top.tif",
    )

    class RecordedClient:
        def item(self, project):
            assert project == selected["id"]
            return item

    def recorded_download(href, bounds, dest, *, epsg):
        assert href == item.dsm_href and epsg == 2955
        shutil.copyfile(top, dest)

    monkeypatch.setattr("slopepack.steps.surfaces.download_window", recorded_download)
    output = tmp_path / "pair"
    result = acquire_surfaces(lot, RecordedClient(), output)
    assert result.paired_cells == result.negative_cells > 0
    assert acquire_surfaces(lot, None, output) == result
    with rasterio.open(output / "height.tif") as src:
        assert np.allclose(src.read(1, masked=True).compressed(), -2)
    scene_file = compile_scene(lot, tmp_path / "scene", observations=output)
    manifest = json.loads(scene_file.read_bytes())
    exported = scene_file.parent / manifest["surface_observations"]["path"]
    assert read_surfaces(exported.parent, manifest["accepted_surface_sha256"]) == result
    derive(lot)
    package(lot, no_pdf=True, observations=output)
    pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert pack["observations"]["hashes"] == result.hashes
    assert {"observed_dtm", "observed_dsm", "observed_height"} <= {
        buffer["name"] for buffer in pack["heightfield"]["buffers"]
    }
    with pytest.raises(ValueError, match="different accepted ground"):
        read_surfaces(output, "0" * 64)
    (output / FILES[0]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="receipt"):
        acquire_surfaces(lot, None, output)
