"""The HUD renders no string that is not in `copy.ts` (UI guide §7, M2-12).

A static scan of the view files (`viewer/src/yard/hud/**/*.tsx`): JSX text nodes and the quoted
`aria-label`, `title`, `placeholder` and `alt` attributes may not hold words. Words come from
`copy.*` or a formatter, written as `{...}` expressions. The runtime half (every text node of the
mounted shell is a copy string or a formatter pattern) is in the layout test of M2-10.
"""

import re
from pathlib import Path

HUD = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "hud"
TEXT_NODE = re.compile(r">\s*([^<>{}\n]*[A-Za-z][^<>{}\n]*?)\s*<")
ATTRIBUTE = re.compile(
    r"""\b(?:aria-label|title|placeholder|alt)\s*=\s*"([^"{}]*[A-Za-z][^"{}]*)\""""
)


def offending_strings(source: str) -> list[str]:
    # drop comments and arrow/generic syntax that look like tags to the text-node pattern
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
    return [m.group(1) for m in TEXT_NODE.finditer(code)] + [
        m.group(1) for m in ATTRIBUTE.finditer(code)
    ]


def test_the_scan_catches_literal_words_and_passes_copy_expressions() -> None:
    assert offending_strings("<button>Place pergola</button>") == ["Place pergola"]
    assert offending_strings('<div aria-label="Undo"></div>') == ["Undo"]
    assert offending_strings('<input placeholder="Name" />') == ["Name"]
    assert offending_strings("<button>{copy.makeItReal}</button>") == []
    assert offending_strings('<div aria-label={copy.changeWord}><i class="x"></i></div>') == []
    assert offending_strings("<span>{height1(h)} </span>") == []


def test_hud_views_hold_no_literal_words() -> None:
    offenders = {
        p.name: found
        for p in sorted(HUD.rglob("*.tsx"))
        if (found := offending_strings(p.read_text()))
    }
    assert offenders == {}
