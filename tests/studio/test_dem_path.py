"""Rebuild refuses a DEM file outside the Studio library, and says which file and how to fix it."""

import shlex
from pathlib import Path

import pytest

from slopepack.project import ProjectConfig
from slopepack.studio import engine
from slopepack.studio.core import StudioError


def test_the_refusal_names_the_file_the_project_and_the_exact_fix(lot, tmp_path: Path) -> None:
    outside = tmp_path / "Downloads (old)" / "Digital Elevation Model (DEM) 20CM - 2324025.asc"
    outside.parent.mkdir()
    outside.write_text("x")
    cfg = ProjectConfig.load(lot.project_yaml)
    cfg.dem.source = "city20"
    cfg.dem.file = str(outside)
    cfg.save(lot.project_yaml)
    before = lot.project_yaml.read_text()

    with pytest.raises(StudioError) as err:
        engine._select(lot, None, None, None, None, None, None)  # type: ignore[arg-type]

    message = str(err.value)
    assert err.value.code == "dem_path"
    assert str(outside) in message  # names the file
    assert str(lot.root) in message  # and where it must be
    target = lot.root / "raw" / "dem" / outside.name
    assert f"cp {shlex.quote(str(outside))} {shlex.quote(str(target))}" in message  # pasteable
    assert shlex.quote(str(outside.with_suffix(".prj"))) in message  # the projection goes with it
    assert f"dem.file: {target}" in message
    assert lot.project_yaml.read_text() == before  # nothing was changed for the user
