"""The design op log on disk (ADR 0030): `.studio/design/oplog.jsonl`, one JSON op per line.

The file is a record, not the truth. `state.json` holds the draft and `oplog_count`, the number
of lines that count. Lines past `oplog_count` are an uncommitted append and are ignored; the next
write replaces them. A file with fewer lines than `oplog_count` (a crash in the middle of an undo)
is not trusted: the log restarts from the stored draft.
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


def read_log(lot: LotPaths, count: int) -> list[dict] | None:
    """The first `count` ops, or None when the file cannot supply them."""
    if count == 0:
        return []
    path = log_path(lot)
    if path.is_symlink() or not path.is_file():
        return None
    lines = path.read_text().splitlines()
    if len(lines) < count:
        return None
    try:
        return [json.loads(line) for line in lines[:count]]
    except ValueError:
        return None


def write_log(lot: LotPaths, ops: list[dict]) -> None:
    path = log_path(lot)
    path.parent.mkdir(exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("the op log folder must not be a link")
    atomic_write(path, "".join(dumps(op) + "\n" for op in ops))
