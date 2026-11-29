"""No surface calls a default or placeholder rule compliant, verified, approved or met.

The bundled pack has no confirmed rule (docs/RULES_CONFIRMATION.md), so every threshold shown to
a contractor is a preliminary screening default or a placeholder. The wording of the PDF sheet,
the Studio compare screens, pack.json and checks.json must never claim more.
"""

import re
from pathlib import Path

import pytest

from slopepack.packschema import Pack
from slopepack.rules_model import BUNDLED, load_rules
from slopepack.steps.package import package
from slopepack.steps.sheet import sheet_html
from tests.test_package import _with_options

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(r"\b(compliant|compliance|verified|approved|meets)\b", re.IGNORECASE)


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


@pytest.fixture
def packed(lot):
    _with_options(lot)
    package(lot)
    return lot


def test_the_rule_pack_text_never_claims_compliance() -> None:
    text = (ROOT / "src/slopepack/rules/calgary.yaml").read_text()
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not FORBIDDEN.findall(body)
    assert load_rules(BUNDLED).flat()


def test_the_sheet_text_never_claims_compliance(packed) -> None:
    pack = Pack.model_validate_json((packed.pack / "pack.json").read_text())
    html = sheet_html(pack)
    text = " ".join(re.sub(r"<[^>]+>", " ", html).split())
    assert not FORBIDDEN.findall(text)
    assert "Preliminary feasibility" in text
    assert "(default)" in text and "(placeholder)" in text


def test_pack_and_checks_json_never_claim_compliance(packed) -> None:
    import json

    for path in (packed.pack / "pack.json", packed.work / "checks.json"):
        doc = json.loads(path.read_text())
        bad = [s for s in _strings(doc) if FORBIDDEN.search(s)]
        assert not bad, (path.name, bad)


def test_placeholder_lot_grading_checks_stay_unknown_and_labelled(packed) -> None:
    import json

    doc = json.loads((packed.work / "checks.json").read_text())
    assert doc["rules"]["foundation_drainage.zone_m"]["status"] == "placeholder"
    assert doc["rules"]["foundation_drainage.min_slope_pct"]["status"] == "placeholder"
    assert doc["rules"]["retaining_wall.permit_height_m"]["status"] == "default"
    assert all(r["status"] != "confirmed" for r in doc["rules"].values())
    drainages = [doc["existing_drainage"], *(o["drainage"] for o in doc["options"])]
    for d in drainages:
        assert d["status"] == "unknown"
        assert "placeholder" in d["reason"]
    for o in doc["options"]:
        for w in o["walls"]:
            assert w["permit"] is not False or "threshold" in (w["reason"] or "")


@pytest.mark.parametrize("name", ["evaluate.ts", "workspaces.ts"])
def test_studio_compare_strings_never_claim_compliance(name) -> None:
    text = (ROOT / "viewer/src/studio" / name).read_text()
    assert not FORBIDDEN.findall(text)


def test_studio_labels_stay_preliminary() -> None:
    text = (ROOT / "viewer/src/studio/evaluate.ts").read_text()
    for phrase in ("Review required", "Below screening threshold", "Preliminary"):
        assert phrase in text
