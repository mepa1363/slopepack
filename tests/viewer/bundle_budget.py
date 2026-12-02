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

    @classmethod
    def load(cls, path: Path) -> Budget:
        data = json.loads(path.read_text())
        return cls(data["initial_gzip_bytes"], data["lazy_gzip_bytes"])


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


def initial_files(manifest: dict[str, Any]) -> set[str]:
    """Files of every entry chunk and its transitive static imports."""
    seen: set[str] = set()
    stack = [k for k, c in manifest.items() if c.get("isEntry")]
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
    initial = initial_files(manifest)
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
