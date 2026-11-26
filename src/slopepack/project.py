"""project.yaml model, lot-folder paths and project.lock input hashing."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

WORKING_CRS = "EPSG:2955"
VERTICAL_DATUM = "CGVD2013"


class DemConfig(BaseModel):
    source: Literal["hrdem", "city20"] = "hrdem"
    buffer_m: float = 5.0


class ProjectConfig(BaseModel):
    name: str
    address: str
    crs: Literal["EPSG:2955"] = WORKING_CRS
    vdatum: Literal["CGVD2013"] = VERTICAL_DATUM
    dem: DemConfig = DemConfig()
    rules: str = "rules/calgary.yaml"

    @classmethod
    def load(cls, path: Path) -> "ProjectConfig":
        return cls.model_validate(yaml.safe_load(path.read_text()))

    def save(self, path: Path) -> None:
        path.write_text(yaml.safe_dump(self.model_dump(), sort_keys=False))


class LotPaths:
    """Standard files and folders of one lot."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.project_yaml = root / "project.yaml"
        self.lock = root / "project.lock"
        self.raw = root / "raw"
        self.work = root / "work"
        self.pack = root / "pack"

    def ensure(self) -> None:
        for d in (self.raw, self.work, self.pack):
            d.mkdir(parents=True, exist_ok=True)


def hash_files(paths: Iterable[Path]) -> str:
    """SHA-256 over file contents, independent of argument order."""
    digests = sorted(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths)
    return hashlib.sha256("\n".join(digests).encode()).hexdigest()


class Lock:
    """project.lock: step name -> hash of the inputs it last ran on."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.steps: dict[str, str] = {}
        if path.exists():
            try:
                self.steps = json.loads(path.read_text())
            except json.JSONDecodeError as e:
                raise ValueError(f"corrupt project.lock at {path}: {e}") from e

    def record(self, step: str, inputs: Iterable[Path]) -> None:
        self.steps[step] = hash_files(inputs)

    def is_stale(self, step: str, inputs: Iterable[Path], outputs: Iterable[Path]) -> bool:
        if not all(o.exists() for o in outputs):
            return True
        return self.steps.get(step) != hash_files(inputs)

    def save(self) -> None:
        self.path.write_text(json.dumps(self.steps, indent=2, sort_keys=True))
