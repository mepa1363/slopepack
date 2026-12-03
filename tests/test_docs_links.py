"""Every relative link in the Yard Designer docs resolves (plan task M0-01, ADR 0029)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[1] / "docs"
YARD_DOCS = [
    DOCS / "YARD_DESIGNER_SPEC.md",
    DOCS / "YARD_DESIGNER_UI.md",
    DOCS / "YARD_DESIGNER_PLAN.md",
    DOCS / "YARD_DESIGNER_STATUS.md",
    DOCS / "adr" / "0029-yard-designer-stack-and-budgets.md",
]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|^\[[^\]]+\]:\s*(\S+)", re.M)
FENCE = re.compile(r"^```.*?^```", re.S | re.M)


def _headings(path: Path) -> set[str]:
    out: set[str] = set()
    for line in FENCE.sub("", path.read_text()).splitlines():
        m = re.match(r"#{1,6}\s+(.*)", line)
        if m:
            text = re.sub(r"[`*]", "", m.group(1)).strip().lower()
            text = re.sub(r"[^\w\s-]", "", text)
            out.add(re.sub(r"\s", "-", text))
    return out


def _broken(doc: Path) -> list[str]:
    bad: list[str] = []
    for inline, ref in LINK.findall(FENCE.sub("", doc.read_text())):
        target = inline or ref
        if re.match(r"[a-z]+:", target):
            continue
        rel, _, anchor = target.partition("#")
        dest = doc if not rel else (doc.parent / rel).resolve()
        if not dest.exists():
            bad.append(f"{target}: no such path")
        elif anchor and dest.suffix == ".md" and anchor not in _headings(dest):
            bad.append(f"{target}: no such heading")
    return bad


@pytest.mark.parametrize("doc", YARD_DOCS, ids=lambda p: p.name)
def test_relative_links_resolve(doc: Path) -> None:
    assert _broken(doc) == []


def test_homeowner_plan_points_at_the_yard_designer_plan() -> None:
    text = (DOCS / "HOMEOWNER_PLAN.md").read_text()
    assert "(YARD_DESIGNER_PLAN.md)" in text
    assert _broken(DOCS / "HOMEOWNER_PLAN.md") == []


def test_homeowner_open_decision_3_is_resolved_by_adr_0029() -> None:
    text = (DOCS / "HOMEOWNER_PLAN.md").read_text()
    item = next(line for line in text.splitlines() if line.startswith("3. **Phone performance"))
    assert "Resolved" in item and "adr/0029-yard-designer-stack-and-budgets.md" in item
