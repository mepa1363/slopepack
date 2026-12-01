"""Shared Studio fixtures."""

import json
import shutil

import pytest

from slopepack.project import LotPaths
from slopepack.studio.core import Projects


@pytest.fixture
def cli_library(lot, tmp_path):
    """A library holding one lot built only with the command line (no Studio state)."""
    from tests.conftest import make_plane_lot

    from slopepack.steps.derive import derive
    from slopepack.steps.package import package
    from slopepack.studio.engine import VIEWER

    if not VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    cli = LotPaths(tmp_path / "library" / "fixture")
    shutil.copytree(lot.root, cli.root)
    site_path = cli.work / "site.json"
    site = json.loads(site_path.read_text())
    site["dls"] = {"status": "unknown", "reason": "fixture has no Township Canada key"}
    site_path.write_text(json.dumps(site))
    make_plane_lot(cli, a=0.05, b=0)
    derive(cli)
    package(cli, viewer_html=VIEWER, no_pdf=True)
    return Projects(tmp_path / "library"), cli


PAIR_PROJECT = "NRCAN-Pair_utm11_2020-1m"


def _job(lot):
    from slopepack.studio.core import Job, studio_dir

    return Job(studio_dir(lot) / "job.json", {"state": "running", "steps": []})


@pytest.fixture
def lot_at_2(city_lot, monkeypatch):
    """A built Studio project with an option A and no features, at revision 2."""
    from slopepack.sources import hrdem
    from slopepack.steps.derive import derive
    from slopepack.studio import design, engine
    from slopepack.studio.core import studio_dir

    if not engine.VIEWER.is_file():
        pytest.skip("Run npm run build in viewer/ to test Studio.")
    lot, serve = city_lot
    monkeypatch.setitem(hrdem.PROJECT_VERTICAL_ACCURACY_M, PAIR_PROJECT, (0.3, "test record"))
    catalogue = serve(epsg=2955)
    derive(lot)
    monkeypatch.setattr(engine, "HrdemClient", lambda http: catalogue)
    monkeypatch.setattr(engine, "_select", lambda *a, **k: {"dls": None})
    monkeypatch.setattr(engine, "dem", lambda *a, **k: {})
    monkeypatch.setattr(engine, "clip", lambda *a, **k: {})
    monkeypatch.setattr(engine, "derive", lambda *a, **k: {})
    studio_dir(lot).mkdir(exist_ok=True)
    engine.build(lot, _job(lot), 0, None, None)
    snapshot = design.draft_state(lot)
    design.save_draft(
        lot, 1, design.Draft(options={"A": "Deck"}), "edit", snapshot["source_options_sha"]
    )
    return lot
