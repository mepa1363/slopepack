"""Acquire and preserve paired federal observations alongside the accepted ground."""

import json
import math
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from pydantic import HttpUrl

from slopepack.geodesy import WORKING_VDATUM
from slopepack.observation_schema import FILES, SurfaceObservations
from slopepack.project import LotPaths, hash_files
from slopepack.qa_calibration import content_sha256
from slopepack.raster import NODATA, write_raster
from slopepack.sources.hrdem import COLLECTION, LICENCE, HrdemClient, download_window
from slopepack.steps.clip import bilinear_resample, require_accepted_clip
from slopepack.steps.fuse import surface_inputs


def _source_url(value: str) -> str:
    return str(HttpUrl(value)).partition("#")[0]


def read_surfaces(
    directory: Path, accepted_ground: str, *, resolution: float | None = None
) -> SurfaceObservations:
    receipt = SurfaceObservations.model_validate_json(
        (directory / "observations.json").read_bytes()
    )
    if receipt.accepted_ground != accepted_ground:
        raise ValueError("surface observations belong to a different accepted ground revision")
    if _source_url(str(receipt.dtm_source)) == _source_url(str(receipt.dsm_source)):
        raise ValueError("paired surface observations require distinct DTM and DSM sources")
    if not receipt.paired_cells:
        raise ValueError("paired surface observations have no common coverage")
    if any(content_sha256(directory / name) != receipt.hashes[name] for name in FILES):
        raise ValueError("surface observation files do not match the receipt")
    for filename in FILES[:2]:
        with rasterio.open(directory / filename) as src:
            if resolution is None:
                resolution = src.res[0]
            _check_grid(src, receipt.source_epsg, resolution)
    return receipt


def _check_grid(src: rasterio.io.DatasetReader, epsg: int, resolution: float) -> None:
    if src.crs is None or src.crs.to_epsg() != epsg or src.nodata is None:
        raise ValueError("paired source CRS or nodata metadata mismatch")
    if not all(math.isclose(size, resolution, rel_tol=1e-6) for size in src.res):
        raise ValueError("paired native pixel resolution differs from the selected DTM resolution")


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
    resolution = float(selected["resolution_m"])
    if not math.isfinite(resolution) or resolution <= 0:
        raise ValueError("selected DTM resolution must be positive and finite")
    if output.exists():
        cached = read_surfaces(output, ground_revision, resolution=resolution)
        if (
            cached.project,
            str(cached.acquisition),
            _source_url(str(cached.dtm_source)),
            cached.source_epsg,
        ) != (
            selected["id"],
            selected["acquired"],
            _source_url(selected["source_href"]),
            selected["epsg"],
        ) or cached.hashes["dtm-native.tif"] != content_sha256(native):
            raise ValueError("cached surface observations belong to another source project")
        return cached
    item = client.item(selected["id"])
    if (item.id, item.acquired, item.epsg, _source_url(item.dtm_href)) != (
        selected["id"],
        selected["acquired"],
        selected["epsg"],
        _source_url(selected["source_href"]),
    ) or not item.dsm_href:
        raise ValueError("catalogue source no longer matches the selected DTM or has no paired DSM")
    if _source_url(item.dsm_href) == _source_url(item.dtm_href):
        raise ValueError("paired observations require distinct DTM and DSM sources")
    if not math.isclose(item.resolution_m, resolution, rel_tol=1e-6):
        raise ValueError("catalogue DTM resolution differs from the selected DTM resolution")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "observations"
        stage.mkdir()
        shutil.copyfile(native, stage / FILES[0])
        with rasterio.open(stage / FILES[0]) as src:
            _check_grid(src, item.epsg, resolution)
            bounds = tuple(src.bounds)
        download_window(item.dsm_href, bounds, stage / FILES[1], epsg=item.epsg)
        with rasterio.open(accepted[0]) as dst, rasterio.open(accepted[1]) as status:
            transform, size = dst.transform, dst.shape
            excluded = status.read(1) == 0
        grids = []
        for filename in FILES[:2]:
            with rasterio.open(stage / filename) as src:
                _check_grid(src, item.epsg, resolution)
                values = bilinear_resample(
                    src.read(1), src.transform, src.nodata, f"EPSG:{item.epsg}", transform, size
                )
            values[excluded | ~np.isfinite(values)] = NODATA
            grids.append(values)
        dtm, dsm = grids
        paired = (dtm != NODATA) & (dsm != NODATA)
        if not paired.any():
            raise ValueError("paired source rasters have no common coverage in the accepted window")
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
        except OSError as error:
            if not output.exists():
                raise
            cached = read_surfaces(output, ground_revision, resolution=resolution)
            if cached != receipt:
                raise ValueError(
                    "a different surface observation bundle was published concurrently"
                ) from error
            return cached
    return receipt
