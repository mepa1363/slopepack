"""Gzip bundle budgets over a Vite manifest (ADR 0029 decision 3).

`initial_files` is the entry chunk plus everything it imports statically. Every other chunk is
lazy. The initial set has one total budget; each lazy chunk has its own ceiling.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal


@dataclass(frozen=True)
class Budget:
    initial_gzip_bytes: int
    lazy_gzip_bytes: int
    # A dynamic entry whose chunk (and static imports) the first 3D frame needs. Counted with the
    # initial set, because spec §9.1 budgets what is downloaded before the first terrain frame.
    first_frame_entry: str | None = None
    # Gzip ceiling for the lazy manifold WASM (wall and step solids, M3-06).
    wasm_gzip_bytes: int | None = None

    @classmethod
    def load(cls, path: Path) -> Budget:
        data = json.loads(path.read_text())
        return cls(
            data["initial_gzip_bytes"],
            data["lazy_gzip_bytes"],
            data.get("first_frame_entry"),
            data.get("wasm_gzip_bytes"),
        )


@dataclass(frozen=True)
class Failure:
    kind: Literal["initial", "lazy"]
    file: str
    bytes: int
    limit: int

    def __str__(self) -> str:
        what = "initial set" if self.kind == "initial" else self.file
        return f"{what}: {self.bytes} B gzip over the {self.kind} budget of {self.limit} B"


@dataclass(frozen=True)
class Result:
    failures: list[Failure]
    initial_bytes: int
    lazy_bytes: dict[str, int]


def initial_files(manifest: dict[str, Any], first_frame_entry: str | None = None) -> set[str]:
    """Files of each entry and its transitive static imports, plus the first-frame entry's."""
    seen: set[str] = set()
    stack = [k for k, c in manifest.items() if c.get("isEntry")]
    if first_frame_entry is not None:
        if first_frame_entry not in manifest:
            raise KeyError(f"first_frame_entry {first_frame_entry!r} is not in the manifest")
        stack.append(first_frame_entry)
    while stack:
        key = stack.pop()
        if key in seen:
            continue
        seen.add(key)
        stack.extend(manifest[key].get("imports", []))
    return {manifest[k]["file"] for k in seen}


def evaluate(manifest: dict[str, Any], gzip_sizes: dict[str, int], budget: Budget) -> Result:
    """Check gzip sizes (file -> bytes). A file missing from `gzip_sizes` raises KeyError."""
    # Lazy budgets cover JS chunks only; assets such as wasm get their own budget when they land.
    files = {c["file"] for c in manifest.values() if c["file"].endswith(".js")}
    initial = initial_files(manifest, budget.first_frame_entry)
    failures: list[Failure] = []
    initial_total = sum(gzip_sizes[f] for f in sorted(initial))
    lazy_sizes = {f: gzip_sizes[f] for f in sorted(files - initial)}
    if initial_total > budget.initial_gzip_bytes:
        failures.append(
            Failure("initial", ",".join(sorted(initial)), initial_total, budget.initial_gzip_bytes)
        )
    for file, size in lazy_sizes.items():
        if size > budget.lazy_gzip_bytes:
            failures.append(Failure("lazy", file, size, budget.lazy_gzip_bytes))
    return Result(failures, initial_total, lazy_sizes)
