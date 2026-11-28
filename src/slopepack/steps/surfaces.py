"""Acquire and preserve paired federal observations alongside the accepted ground."""

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio

from slopepack.geodesy import WORKING_VDATUM
from slopepack.observation_schema import FILES, SurfaceObservations
from slopepack.project import LotPaths, hash_files
from slopepack.qa_calibration import content_sha256
from slopepack.raster import NODATA, write_raster
from slopepack.sources.hrdem import COLLECTION, LICENCE, HrdemClient, download_window
from slopepack.steps.clip import bilinear_resample, require_accepted_clip
from slopepack.steps.fuse import surface_inputs


def read_surfaces(directory: Path, accepted_ground: str) -> SurfaceObservations:
    receipt = SurfaceObservations.model_validate_json(
        (directory / "observations.json").read_bytes()
    )
    if receipt.accepted_ground != accepted_ground:
        raise ValueError("surface observations belong to a different accepted ground revision")
    if any(content_sha256(directory / name) != receipt.hashes[name] for name in FILES):
        raise ValueError("surface observation files do not match the receipt")
    return receipt


def acquire_surfaces(lot: LotPaths, client: HrdemClient, output: Path) -> SurfaceObservations:
    accepted = surface_inputs(lot, False)
    require_accepted_clip(lot, accepted)
    ground_revision = hash_files(accepted, lot.root)
    sources = json.loads((lot.work / "dem_sources.json").read_bytes())
    if (
        sources.get("kind"),
        sources.get("licence"),
        sources.get("collection"),
        sources.get("vertical_datum"),
    ) != ("hrdem", LICENCE, COLLECTION, WORKING_VDATUM.value):
        raise ValueError("paired surface acquisition needs an accepted federal HRDEM ground source")
    selected = sources["selected"]
    native = (lot.root / selected["raw_file"]).resolve()
    if not native.is_relative_to(lot.raw.resolve()):
        raise ValueError("selected ground asset must be within the lot raw directory")
    if output.exists():
        cached = read_surfaces(output, ground_revision)
        if (
            cached.project,
            str(cached.acquisition),
            str(cached.dtm_source),
            cached.source_epsg,
        ) != (
            selected["id"],
            selected["acquired"],
            selected["source_href"],
            selected["epsg"],
        ) or cached.hashes["dtm-native.tif"] != content_sha256(native):
            raise ValueError("cached surface observations belong to another source project")
        return cached
    item = client.item(selected["id"])
    if (item.id, item.acquired, item.epsg, item.dtm_href) != (
        selected["id"],
        selected["acquired"],
        selected["epsg"],
        selected["source_href"],
    ) or not item.dsm_href:
        raise ValueError("catalogue source no longer matches the selected DTM or has no paired DSM")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "observations"
        stage.mkdir()
        shutil.copyfile(native, stage / FILES[0])
        with rasterio.open(stage / FILES[0]) as src:
            bounds = tuple(src.bounds)
        download_window(item.dsm_href, bounds, stage / FILES[1], epsg=item.epsg)
        with rasterio.open(accepted[0]) as dst, rasterio.open(accepted[1]) as status:
            transform, size = dst.transform, dst.shape
            excluded = status.read(1) == 0
        grids = []
        for filename in FILES[:2]:
            with rasterio.open(stage / filename) as src:
                if src.crs.to_epsg() != item.epsg or src.nodata is None:
                    raise ValueError("paired source CRS or nodata metadata mismatch")
                values = bilinear_resample(
                    src.read(1), src.transform, src.nodata, f"EPSG:{item.epsg}", transform, size
                )
            values[excluded | ~np.isfinite(values)] = NODATA
            grids.append(values)
        dtm, dsm = grids
        paired = (dtm != NODATA) & (dsm != NODATA)
        height = np.where(paired, dsm - dtm, NODATA)
        for filename, values in zip(FILES[2:], [dtm, dsm, height], strict=True):
            write_raster(stage / filename, values, transform, "float32", NODATA)
        receipt = SurfaceObservations(
            project=item.id,
            acquisition=item.acquired,
            source_epsg=item.epsg,
            dtm_source=item.dtm_href,
            dsm_source=item.dsm_href,
            accepted_ground=ground_revision,
            paired_cells=int(paired.sum()),
            missing_cells=int((~excluded & ~paired).sum()),
            negative_cells=int((paired & (height < 0)).sum()),
            hashes={name: content_sha256(stage / name) for name in FILES},
        )
        (stage / "observations.json").write_text(receipt.model_dump_json(indent=2))
        require_accepted_clip(lot, accepted)
        if ground_revision != hash_files(accepted, lot.root):
            raise ValueError("accepted ground changed during acquisition")
        try:
            stage.rename(output)
        except OSError:
            if not output.exists():
                raise
            return read_surfaces(output, ground_revision)
    return receipt
