"""No surface calls a default or placeholder rule compliant, verified, approved or met.

The bundled pack has no confirmed rule (docs/RULES_CONFIRMATION.md), so every threshold shown to
a contractor is a preliminary screening default or a placeholder. The wording of the PDF sheet,
the Studio screens, pack.json, checks.json, the data exports and the DXF must never claim more.
"""

import json
import re
from pathlib import Path

import pytest
from shapely.geometry import LineString, box

from slopepack.checkschema import ChecksDoc
from slopepack.packschema import Pack
from slopepack.rules_model import BUNDLED, load_rules
from slopepack.steps.check import check
from slopepack.steps.derive import derive
from slopepack.steps.package import package
from slopepack.steps.sheet import sheet_html
from tests.conftest import make_plane_lot
from tests.synthetic import feature, write_options

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(
    r"\b(compliant|compliance|verified|approved|meets|met|meet|complies|comply|conform\w*"
    r"|not required)\b",
    re.IGNORECASE,
)
# Exact lines that match for a reason unrelated to a rule. Add a line here only with a comment.
ALLOWED_LINES: set[str] = set()


def offending(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if FORBIDDEN.search(line) and line.strip() not in ALLOWED_LINES
    ]


def _strings(node: object):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


def _terrace(x0, x1, level):
    return feature(box(x0, 5_659_022, x1, 5_659_030), option="A", level_m=level, surface="lawn")


def _wall(x):
    return feature(LineString([(x, 5_659_022), (x, 5_659_030)]), option="A", type="block")


# name -> (terraces, walls). Together they give permit true, false and null, and a combined group.
SCENARIOS = {
    "tall": (
        [_terrace(705_002, 705_012, 1000.7), _terrace(705_012, 705_022, 1002.0)],
        [_wall(705_012)],
    ),
    "low": (
        [_terrace(705_002, 705_012, 1000.7), _terrace(705_012, 705_022, 1001.0)],
        [_wall(705_012)],
    ),
    # two stacked 0.6 m walls 0.8 m apart: only their sum reaches the threshold
    "combined": (
        [
            _terrace(705_002, 705_012, 1000.7),
            _terrace(705_012, 705_012.8, 1001.3),
            _terrace(705_012.8, 705_022, 1001.9),
        ],
        [_wall(705_012), _wall(705_012.8)],
    ),
    # a 1.2 m step against existing ground (1001.2 m on the wall line): within 2 sigma of 1.2 m
    "unknown": ([_terrace(705_012, 705_022, 1002.4)], [_wall(705_012)]),
}


@pytest.fixture(params=sorted(SCENARIOS))
def packed(lot, request):
    terraces, walls = SCENARIOS[request.param]
    make_plane_lot(lot, a=0.1, b=0.0)
    write_options(lot.root / "options.gpkg", terraces=terraces, walls=walls)
    derive(lot)
    check(lot)
    package(lot)
    return request.param, lot


def test_every_permit_label_is_exercised(packed) -> None:
    name, lot = packed
    doc = ChecksDoc.model_validate_json((lot.work / "checks.json").read_text())
    walls = doc.options[0].walls
    expected = {"tall": True, "low": False, "unknown": None}
    if name in expected:
        assert [w.permit for w in walls] == [expected[name]]
    else:
        assert all(w.combined_with for w in walls)


def test_the_rule_pack_text_never_claims_compliance() -> None:
    text = (ROOT / "src/slopepack/rules/calgary.yaml").read_text()
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not offending(body)
    assert load_rules(BUNDLED).flat()


def test_the_sheet_text_never_claims_compliance(packed) -> None:
    _, lot = packed
    pack = Pack.model_validate_json((lot.pack / "pack.json").read_text())
    text = re.sub(r"<[^>]+>", " ", sheet_html(pack))
    assert not offending(text)
    assert "Preliminary feasibility" in " ".join(text.split())
    assert "(placeholder)" in text


def test_pack_and_checks_json_never_claim_compliance(packed) -> None:
    _, lot = packed
    for path in (lot.pack / "pack.json", lot.work / "checks.json"):
        doc = json.loads(path.read_text())
        bad = [s for s in _strings(doc) if FORBIDDEN.search(s) and s not in ALLOWED_LINES]
        assert not bad, (path.name, bad)


def test_every_text_export_and_the_dxf_never_claim_compliance(packed) -> None:
    _, lot = packed
    data = lot.pack / "data"
    files = [p for p in data.iterdir() if p.suffix in (".csv", ".json", ".geojson")]
    files.append(lot.pack / "site.dxf")
    assert {p.name for p in files} >= {"checks.csv", "spots.csv", "site.geojson", "site.dxf"}
    for path in files:
        assert not offending(path.read_text(errors="replace")), path.name


def test_the_csv_uses_the_screening_wording(packed) -> None:
    name, lot = packed
    csv = (lot.pack / "data" / "checks.csv").read_text()
    label = {"tall": "permit review required", "low": "below permit screen"}.get(name)
    if label:
        assert label in csv


def test_placeholder_lot_grading_checks_stay_unknown_and_labelled(packed) -> None:
    _, lot = packed
    doc = json.loads((lot.work / "checks.json").read_text())
    assert doc["rules"]["foundation_drainage.zone_m"]["status"] == "placeholder"
    assert doc["rules"]["foundation_drainage.min_slope_pct"]["status"] == "placeholder"
    allowed = json.loads((ROOT / "tests/fixtures/confirmed_rules.json").read_text())
    want = "confirmed" if "retaining_wall.permit_height_m" in allowed else "default"
    assert doc["rules"]["retaining_wall.permit_height_m"]["status"] == want
    for d in [doc["existing_drainage"], *(o["drainage"] for o in doc["options"])]:
        assert d["status"] == "unknown"
        assert "placeholder" in d["reason"]


SOURCES = [
    *sorted((ROOT / "viewer/src").rglob("*.ts")),
    *sorted((ROOT / "viewer/src").rglob("*.tsx")),
    *sorted((ROOT / "src/slopepack/studio").glob("*.py")),
]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_viewer_and_studio_sources_never_claim_compliance(path) -> None:
    assert not offending(path.read_text())


def test_studio_labels_stay_preliminary() -> None:
    # The wall permit label lives in the shared status chip (ui.ts); the rest is in evaluate.ts.
    text = "".join(
        (ROOT / f"viewer/src/studio/{name}.ts").read_text() for name in ("evaluate", "ui")
    )
    for phrase in ("Review required", "Below screening threshold", "Preliminary"):
        assert phrase in text
