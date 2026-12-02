"""The design op log on disk (ADR 0030): `.studio/design/oplog.jsonl`, one JSON op per line.

The file is a record, not the truth. `state.json` holds the draft, `oplog_count` (the number of
ops) and `oplog_sha` (the hash of the committed file). The file is always replaced whole. A file
whose hash is not `oplog_sha` (a crash between the file write and the state write, or a reader that
met a write half-way) is not trusted: the log restarts from the stored draft.
"""

import hashlib
import json
from pathlib import Path

from slopepack.project import LotPaths, atomic_write
from slopepack.studio.core import studio_dir


def log_path(lot: LotPaths) -> Path:
    return studio_dir(lot) / "design" / "oplog.jsonl"


def dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, allow_nan=False, ensure_ascii=False)


def digest(doc: dict) -> str:
    """A hash of a draft, to notice that another writer replaced it."""
    return hashlib.sha256(dumps(doc).encode()).hexdigest()


def _text(ops: list[dict]) -> str:
    return "".join(dumps(op) + "\n" for op in ops)


def log_sha(ops: list[dict]) -> str:
    return hashlib.sha256(_text(ops).encode()).hexdigest()


def read_log(lot: LotPaths, count: int, sha: str | None) -> list[dict] | None:
    """The committed ops, or None when the file is not the committed one."""
    path = log_path(lot)
    if path.is_symlink() or not path.is_file():
        return [] if count == 0 and sha == log_sha([]) else None
    text = path.read_text()
    if hashlib.sha256(text.encode()).hexdigest() != sha:
        return None
    try:
        ops = [json.loads(line) for line in text.splitlines()]
    except ValueError:
        return None
    return ops if len(ops) == count else None


def write_log(lot: LotPaths, ops: list[dict]) -> str:
    """Replace the file with `ops`; returns the hash to commit in state."""
    path = log_path(lot)
    path.parent.mkdir(exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("the op log folder must not be a link")
    atomic_write(path, _text(ops))
    return log_sha(ops)
