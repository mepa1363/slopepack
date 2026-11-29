# Project object identity

An accepted scene should be able to keep the same project object key when a new acquisition changes a provider feature ID. This contract proposes the records and decisions needed to establish that correspondence. The recovered compiler still assigns IDs within the existing scene. Legacy roof outlines can lack source IDs, and a matching legacy scene ID does not establish continuity.

A project object key is allocated once within the lot and never changes or gets reused. The object stores its kind, protection state and accepted geometry revision. A source reference stores the provider, dataset, asset version or snapshot hash, source role, feature ID when present, geometry hash, acquisition interval, units, uncertainty and rights. A record without a provider feature ID carries its immutable asset and feature locator. Each observed attribute points to its source reference and retains its observed value separately.

A candidate link records the object and source references, evidence such as class, dates, outline agreement and independent controls, and competing candidates. Record protected candidates and unresolved disagreement so reviewers can see each claim. An explicit decision carries the reviewer, date, reason and expected parent. Associating a new source reference can update the evidence history while leaving the accepted geometry hash and protection state unchanged.

| Case | Required behavior |
| --- | --- |
| Roof gets a new source ID | Record both dated references. Preserve the project key only after a reviewer confirms that they describe the same object. |
| Provider feature splits or merges | Keep separate candidates until review. Record the resulting keys and lineage explicitly and retain every prior revision. |
| Tree overlaps or moves across a crown boundary | Keep trunk observations and crown polygons as distinct evidence. Require a supported association and retain protection during review. |
| Riley DSM sits above a roof under canopy | Retain both observations. Replay the 69 overlap cells and +18.49 m median residual before proposing an adjustment. Require independent controls before accepting registration changes. |
| Concurrent or stale decision | Compare its expected parent to the accepted head. An exact retry returns its existing decision. A conflicting stale request leaves the head and the evidence unchanged. |

Test with immutable public or synthetic fixtures and compare raw assets and the accepted GLB by hash before and after source association. Reopen the full decision history from each accepted revision. Changes to geometry or protection require separate authority, validated support and revalidation before acceptance. Geometry amendment depends on #100, and the operator review workflow belongs in #78.

## Local building identity review

The first implementation registers building identities against verified geometry
assets in compiled scenes. It records source associations in a lot-local SQLite
ledger. The source asset digest and locator are evidence supplied by the reviewer.
For Calgary roof outlines, use the digest of the retained source snapshot and a
locator within it, such as `/footprints/0`. Populate `provider_feature_id` only
when the source supplies a durable identifier.

Run `slopepack identity --lot LOT` to inspect the ledger and get the current head.
Use `--revision HEAD` to reopen a historical view. For a registration, create a
local JSON document with the following fields.

```json
{
  "accepted_id": "site:footprint:single",
  "accepted_source": {
    "provider": "City of Calgary",
    "dataset": "uc4c-6kbd",
    "asset_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "locator": "/footprints/0",
    "acquired": "2026-11-28",
    "rights": "Recorded in the retained source receipt"
  },
  "reviewer": "Reviewer name",
  "reason": "Describe the evidence that identifies the building",
  "reviewed": "2026-11-28"
}
```

Replace the example values with the retained snapshot and approved review
details. Register it with the accepted scene that contains the building.

```sh
slopepack identity --lot LOT --accepted-scene ACCEPTED/scene.json \
  --review REVIEW.json --parent HEAD
```

To associate a later source, supply `candidate_id` and `candidate_source` in
the review JSON and add `--candidate-scene CANDIDATE/scene.json`. The review
requires the same analytical geometry, local coordinate frame and protection
state. An association creates a new revision. The original snapshot and review
remain available. A conflicting stale review fails and an exact retry returns
the original receipt.

Use `slopepack scene --lot LOT --output OUTPUT --include-identity` to include
the registered building object keys for that compiled snapshot. The sidecar
binds the mapping to the existing-scene baseline and identity head. Rendering
continues to use the scene’s existing geometry and GLB. Default bundles omit the
identity mapping, and the reviewer details and source receipts stay in the lot.

Geometry amendments, split and merge decisions, attribute migration across
baselines and Studio review are open under #99. Review each new source snapshot
explicitly. The compiler does not infer continuity from the legacy building ID.
