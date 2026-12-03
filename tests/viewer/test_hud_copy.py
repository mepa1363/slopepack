"""The HUD renders no string that is not in `copy.ts` (UI guide §7, M2-12).

A static scan of the HUD views under `viewer/src/yard/hud/` (`*.tsx`, and `labels.ts` style DOM
code): JSX text (also next to `{...}` and across lines), the string value of the text props
(`aria-label`, `title`, `placeholder`, `alt`, `label`, in any quote style or as `{"..."}`), and
string literals assigned to `textContent`/`innerText`/`innerHTML` may not hold words. Words come
from `copy.*` or a formatter. Engine-written sentences (rule reasons) must pass through a
component wrapper, never a literal. The runtime half (every text node of the mounted shell is a
copy string, a formatter pattern or engine text) belongs to the M2-10 layout test.
"""

import re
from pathlib import Path

HUD = Path(__file__).resolve().parents[2] / "viewer" / "src" / "yard" / "hud"
# `>` that closes a tag, not `=>` or a generic; text up to the next tag or `{`, across lines
TEXT_NODE = re.compile(r"(?<![=\-])>\s*([^<>{}]*?[A-Za-z][^<>{}]*?)\s*(?=<|\{)", re.S)
# words after a `{...}` expression, up to a closing tag: `<span>{n} changes</span>`
TRAILING_TEXT = re.compile(r"\}([^<>{};=()]*[A-Za-z][^<>{};=()]*?)(?=</)", re.S)
PROP = re.compile(
    r"""\b(?:aria-label|aria-description|title|placeholder|alt|label)\s*=\s*"""
    r"""(?:"([^"]*[A-Za-z][^"]*)"|'([^']*[A-Za-z][^']*)'|\{\s*["'`]([^"'`]*[A-Za-z][^"'`]*)["'`]\s*\})"""
)
DOM_TEXT = re.compile(
    r"""\b(?:textContent|innerText|innerHTML)\s*=\s*["'`]([^"'`]*[A-Za-z][^"'`]*)["'`]"""
)


def offending_strings(source: str) -> list[str]:
    code = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", source, flags=re.S)
    found = [m.group(1).strip() for m in TEXT_NODE.finditer(code)]
    found = [t for t in found if not re.search(r"[;=()]", t)]  # code, not prose
    found += [m.group(1).strip() for m in TRAILING_TEXT.finditer(code)]
    for m in PROP.finditer(code):
        found.append(next(g for g in m.groups() if g))
    found += [m.group(1) for m in DOM_TEXT.finditer(code)]
    return found


def test_the_scan_catches_literal_words() -> None:
    assert offending_strings("<button>Place pergola</button>") == ["Place pergola"]
    assert offending_strings("<p>Sun at {time24(h, m)}</p>") == ["Sun at"]
    assert offending_strings("<span>{n} changes, undo any time</span>") == [
        "changes, undo any time"
    ]
    assert offending_strings("<p>\n  Place the\n  pergola\n</p>") == ["Place the\n  pergola"]
    assert offending_strings('<div aria-label="Undo"></div>') == ["Undo"]
    assert offending_strings("<div aria-label='Undo'></div>") == ["Undo"]
    assert offending_strings('<div aria-label={"Undo"}></div>') == ["Undo"]
    assert offending_strings('<Button label="Undo" />') == ["Undo"]
    assert offending_strings('<input placeholder="Name" />') == ["Name"]
    assert offending_strings('node.textContent = "Not known"') == ["Not known"]


def test_the_scan_passes_copy_expressions_and_plain_typescript() -> None:
    assert offending_strings("<button>{copy.makeItReal}</button>") == []
    assert offending_strings("<div aria-label={copy.changeWord}><i></i></div>") == []
    assert offending_strings("<span>{height1(h)} </span>") == []
    assert offending_strings("const f = (a) => a.length < 3; if (x < y) { z() }") == []
    assert offending_strings("const s = createSignal<number>(0); if (x < y) { go(); }") == []
    assert offending_strings('<div class="chip" data-kind="x"></div>') == []
    assert offending_strings("// <p>Place pergola</p>\nconst x = 1;") == []


def test_hud_views_hold_no_literal_words() -> None:
    views = (
        sorted(HUD.rglob("*.tsx"))
        + sorted(HUD.rglob("labels*.ts"))
        + sorted(HUD.parent.joinpath("app").rglob("*.tsx"))  # APP-01: the app's panels too
    )
    offenders = {p.name: found for p in views if (found := offending_strings(p.read_text()))}
    assert offenders == {}
