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
