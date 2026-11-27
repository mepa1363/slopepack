"""project.yaml model, lot-folder paths and project.lock input hashing."""

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from slopepack.geodesy import WORKING_CRS, WORKING_VDATUM


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


class DemConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    source: Literal["hrdem", "city20"] = "hrdem"
    buffer_m: float = Field(5.0, gt=0, allow_inf_nan=False)
    project: str | None = None  # chosen HRDEM project when several overlap
    file: str | None = None  # city20: path of the delivered ASCII grid
    vertical_datum: str | None = None  # city20: stated by the user, never defaulted


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    name: str
    address: str
    crs: Literal["EPSG:2955"] = WORKING_CRS
    vdatum: Literal["CGVD2013"] = WORKING_VDATUM.value
    dem: DemConfig = DemConfig()
    rules: str = "rules/calgary.yaml"
    parcel_id: str | None = None

    @classmethod
    def load(cls, path: Path) -> "ProjectConfig":
        return cls.model_validate(yaml.safe_load(path.read_text()))

    def save(self, path: Path) -> None:
        atomic_write(path, yaml.safe_dump(self.model_dump(), sort_keys=False))


class LotPaths:
    """Standard files and folders of one lot."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.project_yaml = self.root / "project.yaml"
        self.lock = self.root / "project.lock"
        self.raw = self.root / "raw"
        self.work = self.root / "work"
        self.pack = self.root / "pack"

    def ensure(self) -> None:
        for d in (self.raw, self.work, self.pack):
            d.mkdir(parents=True, exist_ok=True)


def _file_digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def hash_files(paths: Sequence[Path], root: Path | None = None) -> str:
    """SHA-256 over (path, content digest) pairs, independent of argument order.

    Paths are made relative to ``root`` when given, so renaming or swapping
    files changes the hash.
    """

    def label(p: Path) -> str:
        if root is not None and p.is_relative_to(root):
            return str(p.relative_to(root))
        return str(p)  # outside the lot (e.g. the built viewer): the absolute path identifies it

    pairs = sorted((label(p), _file_digest(p)) for p in paths)
    return hashlib.sha256(json.dumps(pairs).encode()).hexdigest()


def fingerprint(
    inputs: Sequence[Path],
    params: Mapping[str, Any] | None = None,
    root: Path | None = None,
) -> str:
    """Hash of input files plus the step's settings (canonical JSON)."""
    canon = json.dumps(params or {}, sort_keys=True, default=str)
    return hashlib.sha256(f"{hash_files(inputs, root)}|{canon}".encode()).hexdigest()


_LOCK_SCHEMA = TypeAdapter(dict[str, dict[str, str]])


class Lock:
    """project.lock: step -> {inputs: fingerprint, outputs: hash of output files}.

    Usage: ``fp = fingerprint(...)``; if ``is_stale(step, fp, outs)``:
    ``invalidate(step)``, run the step, then ``record(step, fp, outs)``.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.steps: dict[str, dict[str, str]] = {}
        if path.exists():
            try:
                self.steps = _LOCK_SCHEMA.validate_json(path.read_text())
            except ValidationError as e:
                raise ValueError(f"corrupt project.lock at {path}: {e}") from e

    def is_stale(self, step: str, fp: str, outputs: Sequence[Path]) -> bool:
        if not outputs:
            raise ValueError(f"step {step!r} declares no outputs")
        entry = self.steps.get(step)
        if entry is None or entry["inputs"] != fp:
            return True
        if not all(o.exists() for o in outputs):
            return True
        return entry["outputs"] != hash_files(outputs)

    def invalidate(self, step: str) -> None:
        """Forget a step before it runs, so a crash mid-run cannot look fresh."""
        self.steps.pop(step, None)
        self.save()

    def record(self, step: str, fp: str, outputs: Sequence[Path]) -> None:
        self.steps[step] = {"inputs": fp, "outputs": hash_files(outputs)}
        self.save()

    def save(self) -> None:
        atomic_write(self.path, json.dumps(self.steps, indent=2, sort_keys=True))
