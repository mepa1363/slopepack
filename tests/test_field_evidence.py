import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from slopepack.field_evidence import (
    FieldObservation,
    append_observation,
    existing_identity,
    field_snapshot,
)
from slopepack.scene_contract import SceneManifest
from slopepack.steps.scene import compile_scene
from tests.conftest import make_plane_lot


def test_local_corrections_are_revisioned_and_opt_in(lot, tmp_path):
    make_plane_lot(lot, a=0, b=0.1)
    path = compile_scene(lot, tmp_path / "base")
    scene = SceneManifest.model_validate_json(path.read_bytes())
    db = lot.root / "field-evidence.sqlite3"
    point = FieldObservation(
        object_id="site:parcel",
        attribute="fence height",
        state="measured",
        source="Synthetic tape record",
        method="tape",
        observed="2026-11-28",
        value=1.4,
        unit="m",
        uncertainty=0.01,
    )
    base = existing_identity(scene)
    with pytest.raises(ValueError, match="stale"):
        append_observation(db, scene, point, "incorrect")
    assert field_snapshot(db, scene)["head"] == base
    head = append_observation(db, scene, point, base)
    assert append_observation(db, scene, point, base) == head

    def concurrent(value):
        try:
            return append_observation(db, scene, point.model_copy(update={"value": value}), head)
        except ValueError as e:
            assert "stale" in str(e)
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        changes = list(workers.map(concurrent, [1.5, 1.6]))
    assert sum(v is not None for v in changes) == 1
    snapshot = field_snapshot(db, scene)
    assert len(snapshot["observations"]) == 2
    assert snapshot["observations"][0]["value"] == 1.4
    assert snapshot["review"][0]["reason"] == "reported uncertainty intervals do not overlap"
    public = json.loads(compile_scene(lot, tmp_path / "public").read_bytes())
    private = json.loads(compile_scene(lot, tmp_path / "private", include_field=True).read_bytes())
    assert "field_observations" not in public
    assert public["objects"] == private["objects"]
    assert (
        json.loads((tmp_path / "private" / private["field_observations"]["path"]).read_bytes())
        == snapshot
    )
    next_scene = scene.model_copy(update={"accepted_surface_sha256": "0" * 64})
    with pytest.raises(ValueError, match="stale"):
        append_observation(db, next_scene, point, head)
    next_head = append_observation(db, next_scene, point, existing_identity(next_scene))
    assert field_snapshot(db, next_scene)["head"] == next_head
    assert field_snapshot(db, scene) == snapshot
