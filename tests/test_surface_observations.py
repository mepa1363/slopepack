"""Exercise acquisition, publication and invalidation without contacting providers."""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine

from slopepack.qa_calibration import content_sha256
from slopepack.sources.hrdem import HrdemItem
from slopepack.steps.clip import clip
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.scene import compile_scene
from slopepack.steps.surfaces import FILES, acquire_surfaces, read_surfaces
from tests.conftest import make_plane_lot


@pytest.fixture
def recorded_pair(lot, tmp_path, monkeypatch):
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
    return RecordedClient(), item, top, tmp_path / "pair"


def test_signed_surfaces_remain_separate_from_grade(lot, tmp_path, recorded_pair):
    client, _, _, output = recorded_pair
    result = acquire_surfaces(lot, client, output)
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


@pytest.mark.parametrize(
    ("fault", "error"),
    [
        ("same_url", "distinct"),
        ("same_resource", "distinct"),
        ("metadata_2m", "resolution"),
        ("native_2m", "resolution"),
        ("native_non_square", "resolution"),
        ("outside_only", "common coverage"),
    ],
)
def test_incompatible_pairs_do_not_publish(lot, recorded_pair, monkeypatch, fault, error):
    client, item, top, output = recorded_pair
    if fault == "same_url":
        monkeypatch.setattr(client, "item", lambda _: replace(item, dsm_href=item.dtm_href))
    if fault == "same_resource":
        monkeypatch.setattr(
            client,
            "item",
            lambda _: replace(item, dsm_href="https://EXAMPLE.ORG:443/ground.tif#surface"),
        )
    if fault == "metadata_2m":
        monkeypatch.setattr(client, "item", lambda _: replace(item, resolution_m=2))
    if fault in ("native_2m", "native_non_square"):
        with rasterio.open(top, "r+") as src:
            scale_y = 1 if fault == "native_non_square" else 2
            src.transform = src.transform @ Affine.scale(2, scale_y)
    if fault == "outside_only":
        with rasterio.open(top, "r+") as src:
            data = np.full(src.shape, src.nodata, dtype="float32")
            data[0, 0] = 1000
            src.write(data, 1)
    with pytest.raises(ValueError, match=error):
        acquire_surfaces(lot, client, output)
    assert not output.exists()


def test_partial_pair_preserves_missing_and_negative_cells(lot, recorded_pair):
    client, _, top, output = recorded_pair
    with rasterio.open(top, "r+") as src:
        data = src.read(1)
        row, col = src.index(705005.5, 5659025.5)
        data[row, col] = src.nodata
        src.write(data, 1)
    receipt = acquire_surfaces(lot, client, output)
    assert receipt.paired_cells == receipt.negative_cells > 0
    # Resampling requires all four source neighbours, even at a cell centre.
    assert receipt.missing_cells == 4
    assert acquire_surfaces(lot, None, output) == receipt


def test_legacy_bundle_with_mismatched_native_grids_is_refused_by_publishers(
    lot, tmp_path, recorded_pair
):
    client, _, _, output = recorded_pair
    receipt = acquire_surfaces(lot, client, output)
    dsm = output / "dsm-native.tif"
    with rasterio.open(dsm, "r+") as src:
        src.transform = src.transform @ Affine.scale(2)
    receipt.hashes[dsm.name] = content_sha256(dsm)
    (output / "observations.json").write_text(receipt.model_dump_json())

    with pytest.raises(ValueError, match="resolution"):
        read_surfaces(output, receipt.accepted_ground)
    with pytest.raises(ValueError, match="resolution"):
        compile_scene(lot, tmp_path / "scene", observations=output)
    derive(lot)
    with pytest.raises(ValueError, match="resolution"):
        package(lot, no_pdf=True, observations=output)


@pytest.mark.parametrize("same_bundle", [True, False])
def test_concurrent_publication_checks_the_winning_bundle(
    lot, tmp_path, recorded_pair, monkeypatch, same_bundle
):
    client, _, _, output = recorded_pair
    other = tmp_path / "other"
    receipt = acquire_surfaces(lot, client, other)
    if not same_bundle:
        path = other / "observations.json"
        doc = json.loads(path.read_text())
        doc["dsm_source"] = "https://example.org/another.tif"
        path.write_text(json.dumps(doc))

    rename = Path.rename

    def publish_other_first(path, target):
        if path.name == "observations" and target == output:
            shutil.copytree(other, target)
            raise FileExistsError(target)
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", publish_other_first)
    if same_bundle:
        assert acquire_surfaces(lot, client, output) == receipt
    else:
        with pytest.raises(ValueError, match="published concurrently"):
            acquire_surfaces(lot, client, output)


def test_hrdem_ground_receipt_has_no_accuracy_unless_one_is_recorded(
    lot, recorded_pair, monkeypatch, tmp_path
):
    client, item, _, output = recorded_pair
    receipt = acquire_surfaces(lot, client, output)
    assert receipt.mode == "hrdem-ground"
    assert (receipt.vertical_accuracy_m, receipt.vertical_accuracy_source) == (None, None)
    monkeypatch.setitem(
        __import__("slopepack.sources.hrdem", fromlist=["x"]).PROJECT_VERTICAL_ACCURACY_M,
        item.id,
        (0.25, "project metadata (test record)"),
    )
    recorded = acquire_surfaces(lot, client, tmp_path / "second")
    assert (recorded.vertical_accuracy_m, recorded.vertical_accuracy_source) == (
        0.25,
        "project metadata (test record)",
    )


def test_hrdem_ground_cached_bundle_is_refused_when_the_accuracy_differs(
    lot, recorded_pair, monkeypatch
):
    from slopepack.steps.surfaces import VerticalAccuracy

    client, item, _, output = recorded_pair
    receipt = acquire_surfaces(lot, client, output)
    assert acquire_surfaces(lot, None, output) == receipt
    with pytest.raises(ValueError, match="different vertical accuracy"):
        acquire_surfaces(lot, None, output, vertical_accuracy=VerticalAccuracy(0.3, "RMSE note"))
    monkeypatch.setitem(
        __import__("slopepack.sources.hrdem", fromlist=["x"]).PROJECT_VERTICAL_ACCURACY_M,
        item.id,
        (0.25, "project metadata RMSE"),
    )
    with pytest.raises(ValueError, match="different vertical accuracy"):
        acquire_surfaces(lot, None, output)


def test_hrdem_ground_pair_on_different_grids_does_not_publish(lot, recorded_pair):
    client, _, top, output = recorded_pair
    with rasterio.open(top, "r+") as src:  # same 1 m cells, shifted by a whole cell
        src.transform = src.transform @ Affine.translation(1, 0)
    with pytest.raises(ValueError, match="same grid"):
        acquire_surfaces(lot, client, output)
    assert not output.exists()


def test_hrdem_ground_pack_keeps_the_paired_surface_layers(lot, recorded_pair):
    # The viewer's paired-surface layers need the federal DTM to be the ground (unchanged).
    client, _, _, output = recorded_pair
    acquire_surfaces(lot, client, output)
    derive(lot)
    package(lot, no_pdf=True, observations=output)
    pack = json.loads((lot.pack / "pack.json").read_bytes())
    assert "observations" in pack and pack["structures"]["status"] == "unknown"
    assert pack["structures"]["buildings"] == []
