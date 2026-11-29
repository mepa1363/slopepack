import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from typer.testing import CliRunner

from slopepack.cli import app
from slopepack.object_identity import (
    FILENAME,
    ROOT,
    IdentityReview,
    SourceReference,
    identity_snapshot,
    record_review,
)
from slopepack.scene_contract import SceneManifest
from slopepack.steps.clip import clip
from tests.conftest import make_plane_lot


def _source(digest, locator, feature_id=None):
    return SourceReference(
        provider="Synthetic survey",
        dataset="Roof outlines",
        asset_sha256=digest * 64,
        locator=locator,
        provider_feature_id=feature_id,
        acquired="2026-11-28",
        rights="Synthetic test data",
    )


def _building(path):
    scene = SceneManifest.model_validate_json(path.read_bytes())
    return next(obj for obj in scene.objects if obj.kind == "building")


def test_compiler_and_cli_retain_reviewed_identity_without_amending_the_scene(lot, tmp_path):
    runner = CliRunner()

    def command(*args):
        result = runner.invoke(app, [*args, "--lot", str(lot.root)])
        assert result.exit_code == 0, result.output or repr(result.exception)
        return result.output.strip()

    def compile_named(name, *flags):
        output = tmp_path / name
        command("scene", "--output", str(output), *flags)
        return output / "scene.json"

    def mapping(path):
        scene = json.loads(path.read_bytes())
        return json.loads((path.parent / scene["object_identities"]["path"]).read_bytes())

    make_plane_lot(lot, a=0, b=0.1)
    baseline = compile_named("accepted")
    baseline_before = baseline.read_bytes()
    old_id = _building(baseline).id
    site_path = lot.work / "site.json"
    site = json.loads(site_path.read_bytes())
    site["footprints"][0]["id"] = "provider-modern"
    site_path.write_text(json.dumps(site))
    clip(lot)
    candidate = compile_named("candidate")
    candidate_id = _building(candidate).id
    assert candidate_id != old_id
    assert _building(candidate).geometry.sha256 == _building(baseline).geometry.sha256

    doc = IdentityReview(
        accepted_id=old_id,
        accepted_source=_source("a", "/footprints/0"),
        reviewer="Synthetic reviewer",
        reason="Both snapshots contain the same verified building",
        reviewed="2026-11-28",
    )
    store = lot.root / FILENAME
    file = tmp_path / "identity-review.json"
    file.write_text(doc.model_dump_json())
    registration = command(
        "identity", "--accepted-scene", str(baseline), "--review", str(file), "--parent", ROOT
    )
    doc = doc.model_copy(
        update={"candidate_id": candidate_id, "candidate_source": _source("b", "/footprints/0")}
    )

    def competing(note):
        proposed = doc.model_copy(update={"reason": note})
        try:
            return proposed, record_review(store, baseline, candidate, proposed, registration)
        except ValueError as error:
            assert "stale identity parent" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(competing, ["first reviewer note", "second reviewer note"]))
    (outcome,) = [item for item in outcomes if item is not None]
    winner, accepted = outcome
    file.write_text(winner.model_dump_json())
    args = (
        "identity",
        "--accepted-scene",
        str(baseline),
        "--candidate-scene",
        str(candidate),
        "--review",
        str(file),
        "--parent",
        registration,
    )
    assert command(*args) == accepted
    assert json.loads(command("identity", "--revision", registration))["head"] == registration

    public = compile_named("public")
    private = compile_named("private", "--include-identity")
    assert public.read_bytes() == candidate.read_bytes()
    assert "object_identities" not in json.loads(public.read_bytes())
    old = identity_snapshot(store, scene=SceneManifest.model_validate_json(baseline_before))
    assert mapping(private)["objects"] == {candidate_id: old["objects"][old_id]}
    assert (private.parent / "scene.glb").read_bytes() == (
        candidate.parent / "scene.glb"
    ).read_bytes()
    assert _building(private).protected == _building(baseline).protected
    assert baseline.read_bytes() == baseline_before
    assert len(identity_snapshot(store, revision=registration)["decisions"]) == 1
    assert len(identity_snapshot(store)["decisions"]) == 2

    duplicate = site["footprints"][0] | {"id": "coincident"}
    site["footprints"].append(duplicate)
    site_path.write_text(json.dumps(site))
    clip(lot)
    conflict_scene = compile_named("conflict")
    manifest = SceneManifest.model_validate_json(conflict_scene.read_bytes())
    other = next(
        obj.id for obj in manifest.objects if obj.kind == "building" and obj.id != candidate_id
    )
    conflict = doc.model_copy(
        update={
            "accepted_id": candidate_id,
            "accepted_source": _source("c", "/footprints/0"),
            "candidate_id": other,
            "candidate_source": _source("c", "/footprints/1"),
        }
    )
    with pytest.raises(ValueError, match="multiple objects in one scene"):
        record_review(store, conflict_scene, conflict_scene, conflict, accepted)
    assert identity_snapshot(store)["head"] == accepted

    qualified = doc.model_copy(
        update={
            "accepted_id": candidate_id,
            "accepted_source": _source("c", "/footprints/0", "duplicated-provider-id"),
            "candidate_id": None,
            "candidate_source": None,
        }
    )
    qualified_head = record_review(store, conflict_scene, None, qualified, accepted)
    reused = qualified.model_copy(
        update={
            "accepted_id": other,
            "accepted_source": _source("c", "/footprints/1", "duplicated-provider-id"),
        }
    )
    with pytest.raises(ValueError, match="source feature already belongs"):
        record_review(store, conflict_scene, None, reused, qualified_head)
    assert identity_snapshot(store)["head"] == qualified_head

    geometry = private.parent / _building(private).geometry.path
    geometry.write_text("{}")
    with pytest.raises(ValueError, match="asset digest mismatch"):
        record_review(store, private, None, qualified, qualified_head)
