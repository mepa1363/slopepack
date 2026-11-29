# Spatial canvas architecture

A homeowner's design should survive replacing the basemap, a GPU renderer, an image model or the reconstructed mesh. Keep the SlopePack pack, surface support masks, checks and source digests as the accepted baseline. Place the editable design in a separate versioned revision. The R&D package exercises this boundary on synthetic sites. A separate interactive study loads one digest-verified public park DTM and tests full-footprint support. Connecting the editable revision engine to arbitrary production packs is a separate integration gate. [Park study](../../research/spatial-canvas/editor/evidence/park.json) [Existing scene contract](../../src/slopepack/scene_contract.py) · [Prototype command engine](../../research/spatial-canvas/editor/engine.js)

```mermaid
flowchart LR
    Capture[DTM, DSM, returns and observations] --> Base[Accepted site and support masks]
    Segment[SamGeo and GeoAI] --> Review[Reviewable candidate features]
    Review --> Proposal[Proposed revisions]
    Base --> Commands[Validated metric commands]
    Proposal --> Commands
    Map[MapLibre footprint and Unmap context] --> Commands
    Ink[Three surface ink] --> Commands
    Board[Board card] --> Revision[Revision and camera]
    Commands --> Revision
    Base --> View[Focused metric view]
    Revision --> View
    Splat[Registered appearance asset] --> View
    Revision --> Controls[Deterministic render controls]
    Base --> Controls
    Controls --> Blender[Optional Blender worker]
    Controls --> Image[Optional image edit]
```

## Frames and attachments

The production pack stores EPSG:2955 projected grid coordinates and CGVD2013 orthometric height, plus its transformation and support metadata. Preserve grid north, projection scale, vertical datum and observation epoch in interchange. An imported WGS84 ellipsoidal Z requires a valid vertical transformation. An absent tie remains unknown. Exact tangent ENU, projected grid metres and Web Mercator tile units are distinct. For the synthetic 24 × 20 m site the map adapter uses a local transverse Mercator, with central meridian and latitude of origin at the fixture centre and scale 1. It keeps local synthetic height separate. The Cesium probe independently exercises ECEF ↔ tangent ENU. Neither test certifies a Calgary datum transformation. The rendering convention is Three/glTF (E,U,−N), Blender (E,N,U). Use double precision until constructing local GPU buffers. [Map frame](../../research/spatial-canvas/map/frame.js) · [Production geodesy](../../src/slopepack/geodesy.py) · [GLB transport](../../src/slopepack/scene_glb.py)

Store input samples before interpretation. A semantic attachment needs an eligible surface ID, surface version, unit frame, source and world fallback. Preserve gaps, normal and face evidence. When support changes, invalidate the attachment and show both the old mark and the reattachment preview. A map XY coordinate cannot identify ground, a roof or a vertical wall. On pitched maps, inspect nearest visible intersections and allow explicit plan intent with separate ground confirmation. A deck uses one absolute local top elevation. A path carries width and ground samples. An annotation may remain in screen space. [Pitched map evidence](../../research/spatial-canvas/map/evidence/results.json) · [Homeowner interaction](interaction-spec.md)

## Revisions, boards and renderers

The editor replays validated command batches against a baseline ID. Branches share a baseline. Undo, redo and restore use the same command engine. The board owns card layout, viewport and selection. World edits require focus in one site viewport. Store thumbnails for inactive cards. Cross-view messages carry origin, revision and source identity. Validate commands again at the production service boundary and use a compare-and-swap revision on persistence. Browser storage and same-origin messages are local prototype mechanisms. [Browser journey](../../research/spatial-canvas/editor/evidence/journey.json) · [Map transaction replay](../../research/spatial-canvas/editor/evidence/bridge.json)

A source point overlay can explain a gap or residual. A segmenter mask is a candidate until review, and reviewing its class does not verify its location or height. Bind splats to capture, rights, frame transform, control residuals and a validity envelope. Exclude splats from raycast candidates, collision, dimensions, canonical exports and inference about occluded structures. On a failed fit or removal that reveals an unseen surface, show mesh and explain the missing evidence. [Reconstruction experiment](hybrid-reconstruction.md) · [Source accuracy](source-accuracy-report.md)

Derive render bundles from camera, revision and labelled sources. Store RGB, clay, axial depth in metres, clipping range, normals with validity, object and semantic IDs, edges, explicit edit mask and pixel grid. The local render trial computes ENU normals from neighbouring depth samples of the same visible surface. Discontinuities without a usable derivative get NaN. Cache IDs include input digests, revision, camera and provider settings where rights permit. Keep generated stills attached to their input revision and visibly stale after a change. [Render replay](../../research/spatial-canvas/field/render_trials.py) · [Existing provider capabilities](../spatial-managed-image-adapters.md)

## Integration boundaries

Use a versioned adapter to compile accepted production pack entities into the editor. Preserve unknown-height or lower-confidence geometry as such. Check the full proposed footprint and grade against measured support, parcel, protected objects, collisions and uncertainty before publication. Reconcile IDs and source versions before reusing any historic anchor. Keep the Blender executable and GPU/model environments outside the browser package. The review-only agent adapter accepts a fixed tool vocabulary and validates extents and objects before proposing a batch. [Production spatial checks](../../src/slopepack/spatial_integrity.py) · [Scoped planning replay](../../research/spatial-canvas/field/planner_trial.py)
