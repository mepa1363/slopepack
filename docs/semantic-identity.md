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
