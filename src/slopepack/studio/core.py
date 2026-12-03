"""Local lot discovery, engine transactions and cancellable jobs."""

import json
import re
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from slopepack.project import LotPaths, ProjectConfig, atomic_write
from slopepack.stamps import DEFAULT_BATTER_RATIO, DEFAULT_EDGE
from slopepack.writer import lot_writer

ENGINE_FILES = (
    "raw",
    "work",
    "pack",
    "project.lock",
    "project.yaml",
    "project.json",
    "options.gpkg",
    "observations",
    "eave.json",
    "trees.json",
)
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


def now() -> str:
    return datetime.now(UTC).isoformat()


def studio_dir(lot: LotPaths) -> Path:
    return lot.root / ".studio"


def preview_path(lot: LotPaths, identifier: str | None, *, private: bool = False) -> Path:
    if not identifier or not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise KeyError("preview")
    root = studio_dir(lot) / ("alignment-previews" if private else "previews")
    directory = root / identifier
    if directory.resolve().parent != root or directory.is_symlink():
        raise KeyError("preview")
    return directory


def write_json(path: Path, value: Any) -> None:
    atomic_write(path, json.dumps(value, allow_nan=False, ensure_ascii=False))


def migrate_draft_dict(raw: dict) -> dict:
    """A stored draft as the current version (ADR 0023, ADR 0029): version 1 gains `objects: []`,
    then version 2 gains `stamps`, `plants`, `paint` and `tombstones`, all empty. A version 3 draft
    stored before M3-11a gains `brushes: []`, and each terrace stamp gains the `edges` (all walls)
    and `batter_ratio` (3.0) it did not have, written once and labelled `default`. Nothing else
    changes. Any other version is returned as it is, for the caller to refuse."""
    if raw.get("version") == 1:
        raw = {**raw, "version": 2, "objects": []}
    if raw.get("version") == 2:
        raw = {**raw, "version": 3, "stamps": [], "plants": [], "paint": None, "tombstones": []}
    if raw.get("version") == 3:
        raw = {
            **raw,
            "brushes": raw.get("brushes", []),
            "stamps": [_fill(s) for s in raw.get("stamps", [])],
        }
    return raw


def _fill(stamp: Any) -> Any:
    """A terrace stamp with the params it was stored without, labelled `default`. Anything that
    is not a stamp with a ring is returned as it is, for the model to refuse."""
    params = stamp.get("params") if isinstance(stamp, dict) else None
    rings = (stamp.get("geometry_projected") or {}).get("coordinates") if params else None
    if not isinstance(params, dict) or "edges" in params:
        return stamp
    if not (isinstance(rings, list) and rings and isinstance(rings[0], list)):
        return stamp
    edges = {"value": DEFAULT_EDGE * (len(rings[0]) - 1), "source": "default"}
    batter = {"value": DEFAULT_BATTER_RATIO, "source": "default"}
    return {
        **stamp,
        "params": {**params, "edges": edges, "batter_ratio": params.get("batter_ratio", batter)},
    }


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CreateProject(Request):
    name: Label | None = None
    address: Label | None = None
    parcel_id: Label | None = None

    @model_validator(mode="after")
    def require_lookup(self) -> "CreateProject":
        if not (self.address or self.parcel_id):
            raise ValueError("Enter a Calgary street address or parcel ID.")
        return self


class ProjectRecord(Request):
    id: Identifier
    created: str
    lookup_parcel: str | None = None


class StudioError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 422,
        retryable: bool = False,
        issues: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code, self.status, self.retryable = code, status, retryable
        self.issues = issues or []
        self.extra = extra or {}  # more fields for the error body, such as `current`


def trusted(lot: LotPaths) -> None:
    # Engine file names can reach GDAL and SQLite. Refuse links anywhere in its local lot tree.
    if any(path.is_symlink() for path in lot.root.rglob("*")):
        raise StudioError("unsafe_lot", "Remove symbolic links from the lot before opening it.")


class Projects:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()

    def _entries(self):
        for directory in sorted(self.root.iterdir()):
            config = directory / "project.yaml"
            if directory.name.startswith(".") or directory.is_symlink() or config.is_symlink():
                continue
            if directory.is_dir() and config.is_file():
                yield LotPaths(directory)

    def record(self, lot: LotPaths) -> ProjectRecord:
        folder = studio_dir(lot)
        path = folder / "project.json"
        with self.lock:
            if folder.is_symlink() or path.is_symlink():
                raise StudioError("unsafe_lot", "Remove symbolic links from the lot.")
            if path.exists():
                return ProjectRecord.model_validate_json(path.read_text())
            folder.mkdir(exist_ok=True)
            record = ProjectRecord(id=uuid4().hex, created=now())
            write_json(path, record.model_dump())
            return record

    def list(self) -> list[dict]:
        entries = []
        for lot in self._entries():
            try:
                entries.append(self.describe(lot))
            except (StudioError, ValueError, OSError):
                # An unreadable directory does not hide the rest of the library.
                continue
        return sorted(entries, key=lambda item: item["created"], reverse=True)

    def get(self, project_id: str) -> LotPaths:
        for lot in self._entries():
            try:
                record = self.record(lot)
            except (StudioError, ValueError, OSError):
                continue
            if record.id == project_id:
                return lot
        raise KeyError(project_id)

    def create(self, data: CreateProject) -> LotPaths:
        with self.lock:
            lot = LotPaths(self.root / uuid4().hex)
            lot.root.mkdir(mode=0o700)
            lot.ensure()
            cfg = ProjectConfig(
                name=data.name or data.address or data.parcel_id or "Project",
                address=data.address or "",
            )
            cfg.save(lot.project_yaml)
            record = self.record(lot).model_copy(update={"lookup_parcel": data.parcel_id})
            write_json(studio_dir(lot) / "project.json", record.model_dump())
        return lot

    def describe(self, lot: LotPaths) -> dict:
        config = ProjectConfig.load(lot.project_yaml)
        record = self.record(lot)
        folder = studio_dir(lot)
        state_file = folder / "state.json"
        if state_file.is_symlink():
            raise StudioError("unsafe_lot", "Remove symbolic links from the lot.")
        state = json.loads(state_file.read_text()) if state_file.exists() else {}
        return {
            "id": record.id,
            "created": record.created,
            "name": config.name,
            "address": config.address,
            "option_count": len((state.get("draft") or {}).get("options", {})),
            "parcel_id": record.lookup_parcel,
            "revision": 0,
            "surface": "base",
            **{
                k: v
                for k, v in state.items()
                if k not in {"draft", "undo", "redo"} and not k.startswith("oplog_")
            },
            "ready": bool(state.get("preview_id") or (lot.pack / "index.html").is_file()),
            # A lot built with the command line has a pack but no Studio preview yet.
            "needs_adopt": not state.get("preview_id") and (lot.pack / "index.html").is_file(),
        }


class Transaction:
    """Rollback the engine's multi-file writes after failure, cancel or process exit."""

    def __init__(self, lot: LotPaths):
        self.lot = lot
        self.folder = studio_dir(lot)
        self.backup = self.folder / "rollback"
        self.discarded = self.folder / "discarded"
        self.next_state: dict | None = None

    @staticmethod
    def _copy(source: Path, target: Path) -> None:
        if source.is_dir():
            shutil.copytree(source, target)
        elif source.is_file():
            shutil.copy2(source, target)

    @staticmethod
    def _remove(path: Path) -> None:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()

    def _finish_commit(self) -> None:
        if not self.discarded.exists():
            return
        next_state = self.discarded / "next-state.json"
        if next_state.is_file():
            next_state.replace(self.folder / "state.json")
        self._remove(self.discarded)

    def recover(self) -> None:
        self._finish_commit()
        if not self.backup.exists():
            return
        (self.backup / "next-state.json").unlink(missing_ok=True)
        for name in ENGINE_FILES:
            dest = self.lot.root / name
            self._remove(dest)
            self._copy(self.backup / name, dest)
        self.commit()

    def publish(self, job: "Job", value: dict) -> None:
        job.begin_publication()
        self.next_state = value

    def commit(self) -> None:
        if self.next_state is not None:
            write_json(self.backup / "next-state.json", self.next_state)
        self.backup.rename(self.discarded)
        self._finish_commit()

    def __enter__(self):
        self.folder.mkdir(exist_ok=True)
        self.recover()
        scratch = self.folder / "backup-in-progress"
        self._remove(scratch)
        scratch.mkdir()
        for name in ENGINE_FILES:
            self._copy(self.lot.root / name, scratch / name)
        scratch.rename(self.backup)
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.commit()
        else:
            self.recover()


class Cancelled(Exception):
    pass


JobType = Literal[
    "resolve",
    "build",
    "adopt",
    "check",
    "package",
    "fuse",
    "qa",
    "activate",
    "validate",
    "align",
    "eave",
    "trees",
    "objects",
    "options",
    "chat",
    "make_real",
]
JobTask = Callable[["Job"], dict]


class Job:
    def __init__(self, path: Path, data: dict):
        self.path, self.data = path, data
        self.lock = RLock()

    def update(self, **changes: Any) -> None:
        with self.lock:
            self.data.update(changes)
            write_json(self.path, self.data)

    def read(self) -> dict:
        with self.lock:
            return self.data.copy()

    def checkpoint(self) -> None:
        if self.read()["state"] == "cancel_requested":
            raise Cancelled

    def step(self, name: str, action: Callable[[], Any]) -> Any:
        self.checkpoint()
        self.update(step=name)
        result = action()
        skipped = isinstance(result, dict) and result.get("skipped")
        self.update(
            steps=[
                *self.read()["steps"],
                {"name": name, "state": "cached" if skipped else "complete"},
            ]
        )
        self.checkpoint()
        return result

    def begin_publication(self) -> None:
        with self.lock:
            self.checkpoint()
            self.update(publishing=True)

    def cancel(self) -> None:
        with self.lock:
            if self.data["state"] in {"queued", "running"} and not self.data.get("publishing"):
                self.update(state="cancel_requested")


class Jobs:
    def __init__(self, projects: Projects):
        self.projects = projects
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="studio")
        self.all: dict[str, Job] = {}
        self.active: set[str] = set()
        self.lock = RLock()
        for project in projects.list():
            lot = projects.get(project["id"])
            try:
                trusted(lot)
                with lot_writer(lot.root):
                    Transaction(lot).recover()
                    folder = studio_dir(lot) / "jobs"
                    for path in folder.glob("*.json"):
                        job = Job(path, json.loads(path.read_text()))
                        if job.data["state"] in {"queued", "running", "cancel_requested"}:
                            job.update(state="interrupted", finished=now())
                        self.all[path.stem] = job
            except (OSError, StudioError, ValueError):
                continue

    def for_project(self, project: str) -> list[dict]:
        with self.lock:
            jobs = [job.read() for job in self.all.values() if job.data["project_id"] == project]
        return sorted(jobs, key=lambda job: job["created"], reverse=True)[:20]

    def start(self, lot: LotPaths, kind: JobType, task: JobTask) -> Job:
        trusted(lot)
        project = self.projects.record(lot).id
        with self.lock:
            if project in self.active:
                raise StudioError("busy", "A job is already running for this project.", status=409)
            folder = studio_dir(lot) / "jobs"
            folder.mkdir(exist_ok=True)
            identifier = uuid4().hex
            job = Job(folder / f"{identifier}.json", {})
            job.update(
                id=identifier,
                project_id=project,
                kind=kind,
                state="queued",
                created=now(),
                step=None,
                steps=[],
            )
            self.active.add(project)
            self.all[identifier] = job
            self.pool.submit(self._run, lot, project, job, task)
        return job

    def _run(self, lot: LotPaths, project: str, job: Job, task: JobTask) -> None:
        try:
            with job.lock:
                job.checkpoint()
                job.update(state="running", started=now())
            with lot_writer(lot.root):
                trusted(lot)
                Transaction(lot).recover()
                result = task(job)
            job.update(state="succeeded", result=result, finished=now())
        except Cancelled:
            job.update(state="cancelled", finished=now())
        except (StudioError, BlockingIOError) as err:
            error = {
                "code": "busy",
                "message": "Another application is writing this lot.",
                "retryable": True,
            }
            if isinstance(err, StudioError):
                error = {
                    "code": err.code,
                    "message": str(err),
                    "retryable": err.retryable,
                    "issues": err.issues,
                }
            job.update(state="failed", error=error, finished=now())
        except Exception as err:  # noqa: BLE001 -- convert unexpected failures at the job boundary
            job.update(
                state="failed",
                error={
                    "code": "engine_error",
                    "retryable": True,
                    "message": f"The {job.data['step'] or 'engine'} step stopped "
                    f"({type(err).__name__}). "
                    "Check the selected inputs and retry.",
                },
                finished=now(),
            )
        finally:
            with self.lock:
                self.active.remove(project)
