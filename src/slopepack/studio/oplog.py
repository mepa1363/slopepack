"""The design op log on disk (ADR 0030): `.studio/design/oplog.jsonl`, one JSON op per line.

The file is a record, not the truth. `state.json` holds the draft, `oplog_count` (the number of
ops) and `oplog_sha` (the hash of the committed file). The file is always replaced whole. A file
whose hash is not `oplog_sha` (a crash between the file write and the state write, or a reader that
saw a write half-way) is not used: the log restarts from the stored draft.
"""

import hashlib
import json
from pathlib import Path

from slopepack.canonical import CanonicalError, canonical_json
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


ISSUED_KEEP = 50


def issued_path(lot: LotPaths) -> Path:
    return studio_dir(lot) / "design" / "issued.json"


def op_digest(op: dict) -> str:
    """The hash of an op in canonical form, so the client's JSON round trip (4.0 becomes 4) cannot
    change it."""
    try:
        text = canonical_json(op)
    except CanonicalError:
        text = dumps(op)
    return hashlib.sha256(text.encode()).hexdigest()


def issued(lot: LotPaths) -> dict[str, str]:
    """The non-hand ops this server proposed (a chat batch), each with the digest of the draft it
    was proposed for. Only these may be posted with a `chat` origin, and only on that exact draft:
    the client cannot invent an op the model never emitted (ADR 0025), and a stale proposal
    cannot be applied to a design that has changed since."""
    try:
        data = json.loads(issued_path(lot).read_text())
        return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def issue(lot: LotPaths, op: dict, draft: dict) -> str:
    """Record that the server proposed `op` against `draft`; keeps the last ISSUED_KEEP."""
    key = op_digest(op)
    path = issued_path(lot)
    old = issued(lot)
    old.pop(key, None)
    kept = dict(list({**old, key: digest(draft)}.items())[-ISSUED_KEEP:])
    path.parent.mkdir(exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("the op log folder must not be a link")
    atomic_write(path, json.dumps(kept, sort_keys=True))
    return key
