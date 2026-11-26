"""Typer app: one sub-command per pipeline step."""

from enum import StrEnum
from typing import NoReturn

import typer

app = typer.Typer(help="Calgary address to slope-true site pack.", no_args_is_help=True)


class DemSource(StrEnum):
    hrdem = "hrdem"
    city20 = "city20"


class Step(StrEnum):
    resolve = "resolve"
    dem = "dem"
    clip = "clip"
    fuse = "fuse"
    derive = "derive"
    check = "check"
    package = "package"


def _stub(name: str) -> NoReturn:
    typer.echo(f"slopepack {name}: not implemented yet", err=True)
    raise typer.Exit(code=1)


@app.command()
def init(address: str, name: str = "lot-001") -> None:
    """Create the lot folder."""
    _stub("init")


@app.command()
def resolve() -> None:
    """Address to parcel polygon, building footprint, DLS section."""
    _stub("resolve")


@app.command()
def dem(source: DemSource = DemSource.hrdem, check: bool = False) -> None:
    """Find and download DEM tiles covering parcel + buffer."""
    _stub("dem")


@app.command()
def clip(buffer: float = 5.0) -> None:
    """Mosaic, reproject, enforce one vertical datum, clip to parcel + buffer."""
    _stub("clip")


@app.command()
def fuse() -> None:
    """Fit a phone scan to DEM + footprint and merge."""
    _stub("fuse")


@app.command()
def derive() -> None:
    """Contours, slope, aspect, flow, spot elevations."""
    _stub("derive")


@app.command()
def check() -> None:
    """Run the rule pack on each option."""
    _stub("check")


@app.command()
def package() -> None:
    """Build viewer, PDF, DXF, data folder."""
    _stub("package")


@app.command()
def qa() -> None:
    """Compare a surface with checkpoints or a second DEM."""
    _stub("qa")


@app.command()
def run(until: Step = Step.package) -> None:
    """Run every step, stopping after --until."""
    _stub("run")
