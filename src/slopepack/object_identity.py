"""Lot-local review history for building identity across source snapshots."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from slopepack.field_evidence import existing_identity
from slopepack.render_controls import read_asset
from slopepack.scene_contract import Description, Digest, Geometry, SceneManifest, StableID

FILENAME = "object-identities.sqlite3"


class SourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    provider: Description
    dataset: Description
    asset_sha256: Digest
    locator: Description
    acquired: date
    rights: Description
    provider_feature_id: Description | None = None


class IdentityReview(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    accepted_id: StableID
    accepted_source: SourceReference
    candidate_id: StableID | None = None
    candidate_source: SourceReference | None = None
    reviewer: Description
    reason: Description
    reviewed: date


class Binding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    baseline: Digest
    object_id: StableID
    geometry_sha256: Digest
    protected: bool
    source: SourceReference

    @property
    def scene_key(self) -> tuple[str, str]:
        return self.baseline, self.object_id

    @property
    def source_keys(self) -> list[tuple[str, str, str, str, str]]:
        source = self.source
        dataset = (source.provider, source.dataset, source.asset_sha256)
        keys = [(*dataset, "locator", source.locator)]
        if source.provider_feature_id is not None:
            keys.append((*dataset, "provider ID", source.provider_feature_id))
        return keys


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    parent: Digest
    object_key: StableID
    accepted: Binding
    candidate: Binding | None = None
    reviewer: Description
    reason: Description
    reviewed: date


def _digest(data: object) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


ROOT = _digest("slopepack:object-identity:v1")


def _binding(path: Path, identity: str, source: SourceReference) -> tuple[SceneManifest, Binding]:
    scene = SceneManifest.model_validate_json(path.read_bytes())
    obj = next((obj for obj in scene.objects if obj.id == identity), None)
    if obj is None or obj.role != "existing" or obj.kind != "building" or obj.geometry is None:
        raise ValueError("identity review requires an existing building with analytical geometry")
    Geometry.model_validate_json(read_asset(path.resolve().parent, obj.geometry))
    return scene, Binding(
        baseline=existing_identity(scene),
        object_id=obj.id,
        geometry_sha256=obj.geometry.sha256,
        protected=obj.protected,
        source=source,
    )


class _History:
    def __init__(self) -> None:
        self.head = ROOT
        self.rows: list[dict] = []
        self.bindings: dict[tuple[str, str], tuple[str, Binding]] = {}
        self.sources: dict[tuple[str, str, str, str, str], str] = {}
        self.active: dict[tuple[str, str], str] = {}

    def apply(self, decision: Decision, revision: str) -> None:
        for binding in (decision.accepted, decision.candidate):
            if binding is None:
                continue
            prior = self.bindings.get(binding.scene_key)
            if prior is not None and prior != (decision.object_key, binding):
                raise ValueError("scene object already has a different identity or source record")
            for key in binding.source_keys:
                owner = self.sources.get(key)
                if owner is not None and owner != decision.object_key:
                    raise ValueError("source feature already belongs to another project object")
                self.sources[key] = decision.object_key
            active_key = (binding.baseline, decision.object_key)
            active = self.active.get(active_key)
            if active is not None and active != binding.object_id:
                raise ValueError("multiple objects in one scene cannot share a project identity")
            self.active[active_key] = binding.object_id
            self.bindings[binding.scene_key] = (decision.object_key, binding)
        self.head = revision
        self.rows.append({"revision": revision, **decision.model_dump(mode="json")})


def _read(db: sqlite3.Connection, through: str | None = None) -> _History:
    history = _History()
    if through == ROOT:
        return history
    for revision, payload in db.execute("SELECT revision,payload FROM decisions ORDER BY seq"):
        decision = Decision.model_validate_json(payload)
        if decision.parent != history.head or revision != _digest(decision.model_dump(mode="json")):
            raise ValueError("object identity history failed revision verification")
        history.apply(decision, revision)
        if through == revision:
            return history
    if through is not None:
        raise ValueError("unknown identity revision")
    return history


def record_review(
    store: Path,
    accepted_path: Path,
    candidate_path: Path | None,
    review: IdentityReview,
    parent: str,
) -> str:
    accepted_scene, accepted = _binding(accepted_path, review.accepted_id, review.accepted_source)
    candidate = None
    if candidate_path is not None:
        if review.candidate_id is None or review.candidate_source is None:
            raise ValueError("a candidate scene requires a candidate ID and source reference")
        scene, candidate = _binding(candidate_path, review.candidate_id, review.candidate_source)
        if candidate.scene_key == accepted.scene_key:
            raise ValueError("a candidate must identify a distinct scene object or snapshot")
        if (
            candidate.geometry_sha256 != accepted.geometry_sha256
            or scene.origin != accepted_scene.origin
            or candidate.protected != accepted.protected
        ):
            raise ValueError("identity review cannot amend accepted geometry, origin or protection")
    elif review.candidate_id is not None or review.candidate_source is not None:
        raise ValueError("candidate review requires a candidate scene")

    with closing(sqlite3.connect(store, timeout=10)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS decisions (seq INTEGER PRIMARY KEY, "
            "revision TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)"
        )
        db.execute("BEGIN IMMEDIATE")
        history = _read(db)
        prior = history.bindings.get(accepted.scene_key)
        object_key = prior[0] if prior is not None else f"object:{_digest(accepted.scene_key)}"
        decision = Decision(
            parent=parent,
            object_key=object_key,
            accepted=accepted,
            candidate=candidate,
            reviewer=review.reviewer,
            reason=review.reason,
            reviewed=review.reviewed,
        )
        data = decision.model_dump(mode="json")
        revision = _digest(data)
        if any(r["revision"] == revision for r in history.rows):
            return revision
        if parent != history.head:
            raise ValueError("stale identity parent; inspect the current revision")
        if candidate is not None and candidate.scene_key in history.bindings:
            raise ValueError("candidate is already registered with an identity")
        if candidate is None and prior is not None:
            raise ValueError("scene object already has a project identity")
        history.apply(decision, revision)
        db.execute(
            "INSERT INTO decisions (revision,payload) VALUES (?,?)",
            (revision, json.dumps(data, sort_keys=True)),
        )
    return revision


def identity_snapshot(
    store: Path, *, scene: SceneManifest | None = None, revision: str | None = None
) -> dict:
    history = _History()
    if store.exists():
        try:
            with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                history = _read(db, revision)
        except sqlite3.Error as err:
            raise ValueError("cannot read object identity ledger") from err
    elif revision not in (None, ROOT):
        raise ValueError("unknown identity revision")

    if scene is None:
        return {"head": history.head, "decisions": history.rows}

    baseline = existing_identity(scene)
    mapping = {}
    for obj in scene.objects:
        row = history.bindings.get((baseline, obj.id))
        if row is not None and obj.role == "existing":
            mapping[obj.id] = row[0]
    return {"head": history.head, "baseline": baseline, "objects": mapping}
