"""Revisioned local attribute observations attached to existing scene objects."""

import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from slopepack.scene_contract import SceneManifest


class FieldObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    object_id: str = Field(min_length=1)
    attribute: str = Field(min_length=1)
    state: Literal[
        "measured", "confirmed", "inferred", "unknown", "occluded", "stale", "conflicting"
    ]
    source: str = Field(min_length=1)
    observed: date
    method: str = Field(min_length=1)
    value: str | float | None = None
    unit: str | None = None
    uncertainty: float | None = Field(None, ge=0)
    confidence: Literal["unassessed", "low", "medium", "high"] = "unassessed"

    @model_validator(mode="after")
    def check_value(self):
        if self.state in {"unknown", "occluded"} and self.value is not None:
            raise ValueError("unobserved attributes must have an empty value")
        if self.state in {"measured", "confirmed", "inferred"} and self.value is None:
            raise ValueError("provide the observed value")
        if isinstance(self.value, float) and not self.unit:
            raise ValueError("numeric attributes need a unit")
        if self.uncertainty is not None and not isinstance(self.value, float):
            raise ValueError("numeric uncertainty needs a numeric value")
        return self


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def existing_identity(scene: SceneManifest) -> str:
    objects = [obj for obj in scene.objects if obj.role == "existing"]
    return _digest(
        {
            "ground": scene.accepted_surface_sha256,
            "origin": scene.origin.model_dump(mode="json"),
            "objects": [
                obj.model_dump(mode="json", exclude={"visible_geometry"})
                for obj in sorted(objects, key=lambda o: o.id)
            ],
            "provenance": {
                key: scene.provenance[key].model_dump(mode="json")
                for obj in objects
                for key in obj.provenance
            },
        }
    )


def append_observation(
    store: Path, scene: SceneManifest, observation: FieldObservation, parent: str
) -> str:
    """Compare-and-append in a single transaction. Each site history is immutable."""
    baseline = existing_identity(scene)
    if observation.object_id not in {obj.id for obj in scene.objects if obj.role == "existing"}:
        raise ValueError("attribute must refer to an existing scene object")
    data = observation.model_dump(mode="json")
    revision = _digest([baseline, parent, data])
    with closing(sqlite3.connect(store, timeout=10)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS observations (sequence INTEGER PRIMARY KEY, "
            "baseline TEXT NOT NULL, parent TEXT NOT NULL UNIQUE, revision TEXT NOT NULL UNIQUE, "
            "payload TEXT NOT NULL)"
        )
        db.execute("BEGIN IMMEDIATE")
        last = db.execute(
            "SELECT baseline,revision FROM observations WHERE baseline=? "
            "ORDER BY sequence DESC LIMIT 1",
            (baseline,),
        ).fetchone()
        if parent != (last[1] if last else baseline):
            # Retrying an identical request returns the original receipt.
            if db.execute("SELECT 1 FROM observations WHERE revision=?", (revision,)).fetchone():
                return revision
            raise ValueError("stale field observation parent; inspect the current revision")
        db.execute(
            "INSERT INTO observations (baseline,parent,revision,payload) VALUES (?,?,?,?)",
            (baseline, parent, revision, json.dumps(data, sort_keys=True)),
        )
    return revision


def _attribute_reviews(observations: list[dict]) -> list[dict]:
    """Flag disagreements for review. Historical observations and their units stay intact."""
    groups = defaultdict(list)
    for obs in observations:
        groups[(obs["object_id"], obs["attribute"])].append(obs)
    reviews = []
    for (object_id, attribute), rows in groups.items():
        for a, b in combinations(rows, 2):
            if a["value"] is None or b["value"] is None:
                continue
            av, bv = a["value"], b["value"]
            if a["unit"] != b["unit"]:
                reason = "units require reconciliation"
            elif av == bv:
                continue
            elif a["observed"] != b["observed"]:
                reason = "possible temporal change"
            elif isinstance(av, float) and isinstance(bv, float):
                if a["uncertainty"] is None or b["uncertainty"] is None:
                    reason = "numeric disagreement with unknown uncertainty"
                elif abs(av - bv) > a["uncertainty"] + b["uncertainty"]:
                    reason = "reported uncertainty intervals do not overlap"
                else:
                    continue
            else:
                reason = "different values for the same observation date"
            reviews.append(
                {
                    "object_id": object_id,
                    "attribute": attribute,
                    "reason": reason,
                    "observations": [a["revision"], b["revision"]],
                }
            )
    return reviews


def field_snapshot(store: Path, scene: SceneManifest) -> dict:
    baseline = existing_identity(scene)
    head = baseline
    observations = []
    ids = {obj.id for obj in scene.objects if obj.role == "existing"}
    if store.exists():
        with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for key, parent, revision, payload in db.execute(
                "SELECT baseline,parent,revision,payload FROM observations "
                "WHERE baseline=? ORDER BY sequence",
                (baseline,),
            ):
                data = FieldObservation.model_validate_json(payload)
                values = data.model_dump(mode="json")
                if (
                    key != baseline
                    or parent != head
                    or revision != _digest([key, parent, values])
                    or data.object_id not in ids
                ):
                    raise ValueError("field history does not match this existing scene")
                observations.append({"revision": revision, "parent": parent, **values})
                head = revision
    return {
        "baseline": baseline,
        "head": head,
        "observations": observations,
        "review": _attribute_reviews(observations),
    }
