"""Acquire and preserve paired federal observations alongside the accepted ground."""

import json
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from pydantic import HttpUrl
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from slopepack.geodesy import (
    NAD83_CSRS_GEOGRAPHIC,
    WORKING_CRS,
    WORKING_VDATUM,
    reproject_geometry,
    transform_bounds,
)
from slopepack.observation_schema import FILES, HEIGHT_METHOD, SurfaceObservations
from slopepack.project import LotPaths, ProjectConfig, hash_files
from slopepack.qa_calibration import content_sha256
from slopepack.raster import NODATA, write_raster
from slopepack.sources.hrdem import (
    COLLECTION,
    LICENCE,
    PROJECT_VERTICAL_ACCURACY_M,
    HrdemClient,
    HrdemItem,
    coverage_fraction,
    download_window,
)
from slopepack.steps.clip import bilinear_resample, require_accepted_clip
from slopepack.steps.dem import MARGIN_M, MIN_COVERAGE, DemSelectionError
from slopepack.steps.fuse import surface_inputs


@dataclass(frozen=True)
class VerticalAccuracy:
    """A vertical accuracy figure (1 sigma, metres) and the document it was read from."""

    value_m: float
    source: str

    def __post_init__(self) -> None:
        if not math.isfinite(self.value_m) or self.value_m <= 0:
            raise ValueError("vertical accuracy must be positive and finite")
        if not self.source.strip():
            raise ValueError("a vertical accuracy needs its source")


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


def acquire_surfaces(
    lot: LotPaths,
    client: HrdemClient | None,
    output: Path,
    *,
    vertical_accuracy: VerticalAccuracy | None = None,
) -> SurfaceObservations:
    """Publish the federal DTM and DSM pair as an independent observation bundle.

    HRDEM ground: the pair is the accepted ground's own project (strict, unchanged). City 20 cm
    ground: the pair is selected by search and only its height is used (ADR 0022).
    """
    accepted = surface_inputs(lot, False)
    require_accepted_clip(lot, accepted)
    ground_revision = hash_files(accepted, lot.root)
    sources = json.loads((lot.work / "dem_sources.json").read_bytes())
    if sources.get("kind") == "city20":
        return _acquire_height(
            lot, client, output, accepted, ground_revision, sources, vertical_accuracy
        )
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
        _require_same_accuracy(cached, vertical_accuracy)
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
        native_grids = []
        for filename in FILES[:2]:
            with rasterio.open(stage / filename) as src:
                _check_grid(src, item.epsg, resolution)
                native_grids.append((src.transform, src.shape))
                values = bilinear_resample(
                    src.read(1), src.transform, src.nodata, f"EPSG:{item.epsg}", transform, size
                )
            values[excluded | ~np.isfinite(values)] = NODATA
            grids.append(values)
        if native_grids[0] != native_grids[1]:
            # Heights are differenced on one grid (structures.read_height_raster needs it too).
            raise ValueError("paired native DTM and DSM are not on the same grid")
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
            **_accuracy_fields(_accuracy(item.id, vertical_accuracy)),
        )
        return _publish(lot, accepted, ground_revision, stage, output, receipt, resolution)


def _accuracy(project: str, supplied: VerticalAccuracy | None) -> VerticalAccuracy | None:
    """The figure the caller supplied, else the recorded one for this project, else None."""
    if supplied is not None:
        return supplied
    if project in PROJECT_VERTICAL_ACCURACY_M:
        return VerticalAccuracy(*PROJECT_VERTICAL_ACCURACY_M[project])
    return None


def _require_same_accuracy(cached: SurfaceObservations, supplied: VerticalAccuracy | None) -> None:
    """Refuse a cached bundle whose recorded accuracy differs from the figure now in force."""
    figure = _accuracy(cached.project, supplied)
    if figure is not None and (cached.vertical_accuracy_m, cached.vertical_accuracy_source) != (
        figure.value_m,
        figure.source,
    ):
        raise ValueError(
            "the cached surface observations record a different vertical accuracy "
            f"({cached.vertical_accuracy_m} m, {cached.vertical_accuracy_source}) from the one now "
            f"given ({figure.value_m} m, {figure.source}); remove the bundle to take it again"
        )


def _accuracy_fields(figure: VerticalAccuracy | None) -> dict:
    if figure is None:
        return {}
    return {"vertical_accuracy_m": figure.value_m, "vertical_accuracy_source": figure.source}


def _publish(
    lot: LotPaths,
    accepted: tuple[Path, Path, Path],
    ground_revision: str,
    stage: Path,
    output: Path,
    receipt: SurfaceObservations,
    resolution: float,
) -> SurfaceObservations:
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


def _acquire_height(
    lot: LotPaths,
    client: HrdemClient | None,
    output: Path,
    accepted: tuple[Path, Path, Path],
    ground_revision: str,
    sources: dict,
    vertical_accuracy: VerticalAccuracy | None,
) -> SurfaceObservations:
    """Height (DSM minus DTM of one federal pair) over a ground that is not HRDEM.

    The difference is taken on the pair's native grid, where both rasters share one vertical
    reference, so no datum is mixed and a shared bias cancels. Only the height is then aligned to
    the lot grid. The DTM and DSM elevations are aligned too and kept as observations.
    """
    if output.exists():
        cached = read_surfaces(output, ground_revision)
        if cached.mode != "height-over-ground":
            raise ValueError("the cached surface observations were not acquired as a height")
        _require_same_accuracy(cached, vertical_accuracy)
        return cached
    if client is None:
        raise ValueError("an HRDEM client is required to acquire building heights")
    cfg = ProjectConfig.load(lot.project_yaml)
    parcel = shape(json.loads((lot.work / "site.json").read_bytes())["parcel"]["geometry"])
    area = parcel.buffer(cfg.dem.buffer_m)
    items = client.search(
        transform_bounds(area.buffer(MARGIN_M).bounds, WORKING_CRS, NAD83_CSRS_GEOGRAPHIC)
    )
    if not items:
        raise DemSelectionError("no HRDEM coverage: STAC search returned no items for this lot")
    with rasterio.open(accepted[0]) as dst:
        left, bottom, right, top = dst.bounds
    window = (left - MARGIN_M, bottom - MARGIN_M, right + MARGIN_M, top + MARGIN_M)
    paired = [item for item in items if item.dsm_href]
    if not paired:
        raise DemSelectionError("HRDEM projects were found near this lot but none publishes a DSM")
    chosen = _latest_covering(paired, area, window)
    if _source_url(chosen.dsm_href or "") == _source_url(chosen.dtm_href):
        raise ValueError("paired observations require distinct DTM and DSM sources")
    figure = _accuracy(chosen.id, vertical_accuracy)
    resolution = chosen.resolution_m
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "observations"
        stage.mkdir()
        native = transform_bounds(window, WORKING_CRS, f"EPSG:{chosen.epsg}")
        download_window(chosen.dtm_href, native, stage / FILES[0], epsg=chosen.epsg)
        download_window(chosen.dsm_href or "", native, stage / FILES[1], epsg=chosen.epsg)
        with rasterio.open(stage / FILES[0]) as lower, rasterio.open(stage / FILES[1]) as upper:
            for src in (lower, upper):
                _check_grid(src, chosen.epsg, resolution)
            if (lower.transform, lower.shape) != (upper.transform, upper.shape):
                raise ValueError("paired native DTM and DSM are not on the same grid")
            native_transform, native_crs = lower.transform, f"EPSG:{chosen.epsg}"
            native_dtm, native_dsm = lower.read(1), upper.read(1)
            lower_nodata, upper_nodata = lower.nodata, upper.nodata
        both = (
            np.isfinite(native_dtm)
            & np.isfinite(native_dsm)
            & (native_dtm != lower_nodata)
            & (native_dsm != upper_nodata)
        )
        native_height = np.where(
            both, native_dsm.astype("float64") - native_dtm.astype("float64"), NODATA
        )
        with rasterio.open(accepted[0]) as dst, rasterio.open(accepted[1]) as status:
            transform, size = dst.transform, dst.shape
            excluded = status.read(1) == 0
        aligned = []
        for values, nodata in (
            (native_dtm, lower_nodata),
            (native_dsm, upper_nodata),
            (native_height, NODATA),
        ):
            grid = bilinear_resample(values, native_transform, nodata, native_crs, transform, size)
            grid[excluded | ~np.isfinite(grid)] = NODATA
            aligned.append(grid)
        dtm, dsm, height = aligned
        paired_cells = (dtm != NODATA) & (dsm != NODATA) & (height != NODATA)
        if not paired_cells.any():
            raise ValueError("paired source rasters have no common coverage in the accepted window")
        for grid in (dtm, dsm, height):
            grid[~paired_cells] = NODATA
        for filename, values in zip(FILES[2:], [dtm, dsm, height], strict=True):
            write_raster(stage / filename, values, transform, "float32", NODATA)
        receipt = SurfaceObservations(
            project=chosen.id,
            acquisition=chosen.acquired,
            source_epsg=chosen.epsg,
            dtm_source=chosen.dtm_href,
            dsm_source=chosen.dsm_href,
            accepted_ground=ground_revision,
            paired_cells=int(paired_cells.sum()),
            missing_cells=int((~excluded & ~paired_cells).sum()),
            negative_cells=int((paired_cells & (height < 0)).sum()),
            hashes={name: content_sha256(stage / name) for name in FILES},
            mode="height-over-ground",
            ground_source=f"{sources['collection']} ({sources['selected']['id']})",
            method=HEIGHT_METHOD,
            **_accuracy_fields(figure),
        )
        return _publish(lot, accepted, ground_revision, stage, output, receipt, resolution)


def _latest_covering(
    items: list[HrdemItem], area: BaseGeometry, window: tuple[float, float, float, float]
) -> HrdemItem:
    """The most recent project whose DTM and DSM both cover the whole parcel plus buffer.

    Projects are not edge-matched (ADR 0001), so a project that covers only part of the lot is
    never chosen. Order: newest acquisition, then finer resolution, then item id. The first
    covering project in that order wins, so coverage is read only until it is found.
    """
    for item in sorted(items, key=lambda i: (_descending(i.acquired), i.resolution_m, i.id)):
        crs = f"EPSG:{item.epsg}"
        native_area = reproject_geometry(area, WORKING_CRS, crs)
        native_window = transform_bounds(window, WORKING_CRS, crs)
        coverage = min(
            coverage_fraction(href, native_window, area=native_area, epsg=item.epsg)
            for href in (item.dtm_href, item.dsm_href or "")
        )
        if coverage >= MIN_COVERAGE:
            return item
    raise DemSelectionError(
        "no HRDEM project with both a DTM and a DSM covers all of parcel + buffer"
    )


def _descending(date: str) -> tuple[int, ...]:
    """Sort key that puts the later YYYY-MM-DD first."""
    return tuple(-ord(c) for c in date)
