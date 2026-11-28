# Recommended architecture

A project should contain an accepted existing site, an authorized change set and any number of visualizations derived from their revisions. A renderer can then be upgraded without changing an accepted dimension. A proposal model can be replaced without inheriting authority over the terrain. This extends the working Python scene compiler and its two renderer adapters. [Current contract](04-canonical-scene-audit.md) · [Working patch experiment](evidence/proposals/result.json)

```mermaid
flowchart TD
    S[Observation with CRS, datum, timestamp and uncertainty] --> B[Accepted site revision: ground, breaklines, objects, boundaries and unknowns]
    B --> R[Constraint registry and authorized change regions]
    U[Brief and confirmed anchors] --> P[Replaceable proposal model or manual editor]
    B --> P
    P --> D[Typed draft operations targeting stable IDs]
    D --> V[Deterministic geometric and physical validation]
    R --> V
    V --> Q[Violations and unknowns returned to user]
    V --> A[Explicit acceptance and immutable design revision]
    A --> C[Portable scene and calibrated cameras]
    C --> T[Deterministic technical and concept renders]
    T --> E[Optional registered appearance adapter]
    E --> G[Raw vs reference, per-object and multi-view review]
    T --> K[Revision-bound deliverable]
    G --> K
```

**Site and change contract.** Elevation samples, scanned points, field check observations and design decisions have different provenance. Every observed feature should have a durable project-scoped ID, evidence and uncertainty in the dimensions actually observed. A roof outline without height retains an unknown vertical envelope. A tree should distinguish surveyed trunk, inferred canopy and protected root zone. Own parcel and design-area polygons separately. A proposed edit names its target IDs, parent revisions, region and allowed effects. A request to remove a known feature must record the user’s explicit authorization.

**Validation order.** Reject stale references and malformed operations. Compute full polygon containment, keep/roof intersections, collisions and terrain clearance across the footprint. For proposed grade, evaluate earthwork, drainage, wall and stair checks with the stated assumptions. Return object IDs, affected areas and reasons. Treat ambiguous locations and missing control as unknown. Only accept within the declared conceptual use. Check the same effective geometry that will be rendered and exported. Rejecting a draft must preserve its parent terrain/design. The observed patio and deck failures are acceptance tests for this boundary. [Boundary and cross-slope regressions](11-root-cause-analysis.md)

**Rendering and image contract.** Store lighting/material intent separately from geometry. A renderer receives geometry, semantic IDs, calibrated camera, output grid and materials. Return hashes, pass encodings, axial depth, validity, normal convention, IDs and RGB. Use physically scaled materials, measured assets and consistent placement across all views. An optional enhancer may propose material parameters or textures on identified surfaces. If selling a still, bind it to the source and compare raw output, unchanged regions and registered overlays before publishing. It cannot update the site, quantities or accepted mesh. Fall back to deterministic imagery whenever a result is stale, rejected, unscored or unaffordable. [Hybrid prototype](evidence/appearance/approaches.jpg)

**Interaction.** Make Today, draft, accepted design, illustrative context and verified measurements visible at point of use. Picking a door, wall or retained tree should show its evidence, dimensions known/unknown and authorization. Edits must persist as structured operations, support revert/duplicate, and survive a renderer/provider change. Keep the existing Studio manual authoring and compare/deliver capabilities in the integration plan. Minimize porting by making both UIs consume the same scene/validation API first.

**Ownership.** SlopePack owns geodesy, import normalization, uncertainties, object identities, constraints, proposal schema, transaction history, deterministic validation, camera semantics, comparative evidence and acceptance. Behind adapters sit source services, Three/Blender, material asset storage, reasoning models and optional image services. Defer server rendering and optimization infrastructure until the small local workflow passes the field and usability gates.
