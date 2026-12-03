"""The TypeScript catalogue lists exactly the kinds the Python side accepts (M2-02)."""

import json
import subprocess
import typing
from pathlib import Path

from slopepack import objects
from slopepack.studio import design

VIEWER = Path(__file__).resolve().parents[2] / "viewer"


def _catalogue() -> dict:
    out = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import('./src/yard/catalog/kinds.ts').then(m=>console.log(JSON.stringify(m)))",
        ],
        cwd=VIEWER,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.loads(out)


def test_object_kinds_match_objects_py() -> None:
    assert _catalogue()["OBJECT_KINDS"] == list(objects.KINDS)


def test_paint_classes_match_design_py() -> None:
    assert _catalogue()["PAINT_CLASSES"] == list(typing.get_args(design.PaintClass))


def test_stamp_kinds_match_design_py() -> None:
    stamp_kind = design.Stamp.model_fields["kind"].annotation
    assert _catalogue()["STAMP_KINDS"] == list(typing.get_args(stamp_kind))


def test_feature_materials_match_design_py() -> None:
    material = design.Feature.model_fields["material"].annotation
    assert _catalogue()["FEATURE_MATERIALS"] == list(typing.get_args(material))


def test_object_defaults_match_objects_py() -> None:
    out = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import('./src/yard/catalog/defaults.ts').then(m=>console.log(JSON.stringify(m.OBJECT_DEFAULTS)))",
        ],
        cwd=VIEWER,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert json.loads(out) == objects._PARAMS  # noqa: SLF001


def test_object_geometry_constants_match_objects_py() -> None:
    out = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import('./src/yard/catalog/defaults.ts').then(m=>console.log(JSON.stringify([m.FENCE_DEFAULT_LENGTH_M,m.CIRCLE_SEGMENTS])))",
        ],
        cwd=VIEWER,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert json.loads(out) == [objects.FENCE_DEFAULT_LENGTH_M, objects.CIRCLE_SEGMENTS]
