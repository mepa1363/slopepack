# SlopePack — R&D Master Plan v3
**Agent execution specification | 28 November 2026 | Supersedes v2**

## Executive mandate and workstream ownership
Build and compare working prototypes for a homeowner-friendly creative canvas grounded in the actual physical world. Real-time, near-realistic visualization is now a first-class deliverable; AI image generation is optional, never the source of geometry. This document retains the complete v2 experimental specification (Part B) and adds a governing execution plan and rendering track (Part A). Where sequencing or priorities conflict, Part A governs; all original accuracy, licensing and safety gates remain mandatory.

| Workstream | Owner role | Primary outcome | Experiments |
|---|---|---|---|
| WS1 — Spatial Canvas & Creative Interaction | Interaction engineer | Freehand, direct manipulation, infinite board, semantic objects | E1–E4 interaction portions, OG-01/05, AI command UX |
| WS2 — Physical-World Reconstruction & Spatial Intelligence | Geospatial engineer | Registered terrain, objects, confidence and source verification | OG-02/03/06/07/08, Unmap integration, SC-03/04/05 data portions |
| WS3 — Real-Time Visualization & Rendering | Rendering engineer | Attractive deterministic scene, walkthrough and optional high-quality output | SC-01–11, OG-04 appearance, E5 conditioning |

E0 baseline and E6 integrated workflow are shared. Assign roles to agents or execute serially if only one agent is available. WS2 owns registration for OG-04; WS3 owns splat rendering. WS1 owns all design mutations; WS2 provides read-only analysis and validation. Do not let parallel branches redefine shared schemas independently.

## Part A — New governing execution plan

### A1. Shared architecture and interfaces
```mermaid
flowchart TD
 U[Unmap and licensed site inputs] --> R[WS2 Reconstruction and validation]
 R --> S[Immutable SiteModel]
 S --> D[Canonical DesignRevision and commands]
 C[WS1 Freehand canvas and AI proposals] <--> D
 D --> V[WS3 Appearance and rendering adapters]
 S --> V
 V --> I[Interactive preview and walkthrough]
 V --> H[High quality deterministic render]
 H --> A[Optional AI enhancement]
```

Freeze a versioned contract before parallel work: SiteModel, DesignRevision, SceneCommand, CameraBookmark, MaterialSpec, AssetManifest, RenderRequest and RenderResult. Use metric local coordinates, explicit CRS and vertical datum, stable object IDs, revision hash, units and provenance. Appearance assets must carry registration transform, license, source date, confidence and content hash. RenderRequest carries site/revision hash, camera intrinsics/extrinsics, viewport, lighting date/time/timezone, quality tier and renderer version. RenderResult records those inputs, output passes, timing, warnings and artifact hashes. Never derive dimensions from an AI image or splat. Keep visual displacement separate from collision and measurement geometry. Use adapter contracts and golden fixtures; changes require cross-workstream review.

### A2. WS1 — Spatial Canvas & Creative Interaction
Execute original editor hypotheses A–F, including Three.js native, infinite board, MapLibre/Geo Editor, Blender and time-boxed alternatives. Compare direct 3D ink, top-down drawing and board-embedded scene. Test drag/drop, freeform objects, sketch interpretation, touch navigation, snapping, undo/redo and AI-proposed commands. Include novice tasks: draw a deck, change elevation, move furniture, mark a tree for preservation, branch a design and return to it. Measure task completion, time, errors, assistance and perceived ease; use at least five consenting novice testers if feasible, otherwise label internal proxy testing. Deliver working prototypes, recorded tasks and interaction ADR. WS1 must consume the same scene and appearance adapter as WS3, not build a second editor state.

### A3. WS2 — Physical-World Reconstruction & Spatial Intelligence
Execute OpenGeos OG-02/03/06/07/08 and registration portion of OG-04; compare existing pipeline against DTM/DSM, LiDAR, building footprints, licensed imagery and optional user capture. Quantify source alignment, terrain residuals, building dimensions, segmentation precision/recall and unknown areas using independent control measurements where available. Keep inferred vegetation and structures explicitly marked. Investigate Slop Calgary data preparation, Glens Falls vegetation extraction and Helsinki local-coordinate terrain integration. Deliver source manifest, uncertainty map, registered mesh/point-cloud fixtures, semantic object candidates and read-only terrain query API. Never claim surveyed accuracy from raster resolution alone. If reference measurements or rights are missing, keep real-world validation pending.

### A4. WS3 — Real-Time Visualization & Rendering
Target four quality levels: L1 geometry/debug; L2 attractive stylized realism; L3 realistic interactive PBR; L4 optional high-quality deterministic render or separately labeled AI enhancement. L2 is the minimum candidate MVP experience; L3 is the stretch target. L1–3 must use identical canonical geometry and support editing. L4 must retain a deterministic reference. Evaluate WebGPU with WebGL fallback; test actual browser/device support, shader compatibility and graceful downgrade. Do not assume a path tracer supports the same backend or materials.

#### Repository investigation register
| Candidate | URL | Investigate |
|---|---|---|
| Slop Cities index | https://github.com/zz85/slop-cities | Discover and pin relevant forks |
| Slop New York | https://github.com/mrdoob/slop-newyork | WebGPU/TSL, PORTING.md, scene and navigation |
| Copenhagen Twin | https://github.com/martincollignon/copenhagen-twin | PBR, facade LOD, tile streamer, AO, tone mapping, shader tests |
| Slop Helsinki | https://github.com/kinotus/slop-helsinki | Textured models, local coordinates, terrain draping, collision |
| Slop Glens Falls | https://github.com/strapcat/slop-glens-falls | LiDAR tree extraction, tools/gf, vegetation |
| Slop Singapore | https://github.com/zz85/slop-singapore | Instancing, procedural environment, atmosphere, workers |
| Slop Calgary | https://github.com/edwinzhng/slop-calgary | Local datasets, attribution, procedural facades |
| HypeSeoul | https://hypeseoul.xyz/ | Conceptual AI repainting reference; no reuse without rights |
| GPU path tracer | https://github.com/gkjohnson/three-gpu-pathtracer | Progressive rendering and compatibility |
| Mesh BVH | https://github.com/gkjohnson/three-mesh-bvh | Picking and collision acceleration |
| Blender | https://www.blender.org/ | Cycles/Eevee reference renders |
| Rapier | https://rapier.rs/ | Optional walkthrough collision |
| Poly Haven / ambientCG | https://polyhaven.com/ ; https://ambientcg.com/ | Verify per-asset rights, PBR textures and HDRIs |
| glTF Transform | https://github.com/donmccurdy/glTF-Transform | Compression and asset optimization |
| Spark | https://github.com/sparkjsdev/spark | Hybrid splat appearance |

These are research leads from public documentation, not certified dependencies. Inspect exact commits, licenses, file paths, build scripts and asset provenance; verify claims by running code. Record adopt/adapt/reference/reject/defer. Prefer extracting narrow reusable techniques over forking a city simulator. Preserve notices; software licenses do not grant rights to imagery, models or textures. No paid inference, production deployment or external data upload without approval.

#### SC experiments (mandatory P0, conditional P1/P2)
| ID / priority | Implementation and comparison | Required evidence / exit condition |
|---|---|---|
| SC-01 P0 | Run Slop New York; isolate renderer, local scene, TSL and controls; compare current SlopePack renderer | Same fixture/camera, build logs, GPU profile; no game dependencies required |
| SC-02 P0 | Adapt Copenhagen techniques: material scale, facade textures, ground shader, AO, shadows, tone mapping; ablate each | Fixed-camera contact sheet, material fidelity and frame-time delta; no geometry drift |
| SC-03 P0 | WS2 derives tree candidates from LiDAR; WS3 renders instanced trees, shrubs and grass with LOD | Compare positions/heights to reference; report inferred species; memory/FPS with and without foliage |
| SC-04 P0 | Adapt Helsinki terrain and textured-building approach; register user-owned facade photos where possible | Alignment residuals, terrain seam/occlusion checks, fallback for missing textures |
| SC-05 P0 | Audit Calgary fork datasets and pipeline; compare with current Calgary reconstruction | Source/license matrix, repeatable acquisition, local accuracy evidence; no city-scale accuracy assumptions |
| SC-06 P0 | Eye-level navigation, orbit-to-walk transition, collision, stairs, touch controls; optional Rapier | Walk deck and path without clipping through locked objects; record usability and latency |
| SC-07 P1 | Solar position from location/date/timezone; shadow simulation with north and correct axes | Compare sun azimuth/elevation to independent reference; demonstrate morning/noon/evening; label uncertain occluders |
| SC-08 P1 | Compare raster WebGPU/WebGL, progressive path tracing and Blender Cycles/Eevee | Same camera/materials, render time, memory, image comparison and geometry hash; document unsupported effects |
| SC-09 P1 | Combine registered Gaussian splats with editable proposed meshes; test depth, masking and removal | OG-04 registration evidence, occlusion and ghosting tests; mesh-only fallback if masking fails |
| SC-10 P1 | Compare deterministic render against image-enhanced output with supported depth/mask/edge inputs | Locked-object and multi-view fidelity, cost/latency, reproducibility; reject misleading images; mock paid providers unless approved |
| SC-11 P2 | Explore wind, seasonal foliage, wet surfaces and atmosphere from Singapore | Fixed-seed comparisons, performance and clear conceptual labeling; no weather prediction claims |

For every experiment: pin revisions; provide one-command reproduction, fixture manifest, screenshots from identical cameras, video where interaction matters, raw measurements, failures and decision. Time-box initial spikes to 1–3 engineering days each; report estimates and blockers before expanding scope. Do not treat a documentation review as a completed experiment.

### A5. Shared benchmark and rendering evaluation
Use flat, moderate and steep Calgary residential fixtures (licensed/consented real sites plus synthetic control geometry). Use one common proposed deck, path, patio, retaining wall and vegetation arrangement per fixture; fixed plan, orbit and four eye-level cameras. Record geometry hash and baseline source confidence. Capture L1–L4 with identical framing, resolution, lighting and design revision. Compare to site photos where rights permit. Use blind randomized human ratings of realism, recognizability and usefulness; report sample size and individual ratings. Quantify projected landmark error and object-mask overlap for AI enhancement, separately from numerical geometry accuracy. Never use a perceptual score as proof of physical accuracy.

Suggested provisional performance targets: 30 FPS (p95 frame time <=33.3 ms) on a documented representative laptop at 1080p after warm-up; 24 FPS on a representative mobile device or explicit lower-quality fallback; p95 edit-to-preview <=100 ms for ordinary local edits; no generative API calls during editing. Measure cold load, GPU/CPU memory, frame time p50/p95, asset transfer, render duration and cost. Run three repeats per configuration; disclose browser, GPU, OS, resolution, scene complexity and thermal limitations. Compare quality at equivalent settings. If targets fail, record actual results and mitigation, not a pass.

WS3 score (only after hard gates): geometry preservation 30%, realism 25%, interactive performance 15%, UX 15%, maintenance 10%, infrastructure cost 5%. Score 0–5 per dimension with evidence; report weighted total and uncertainty. WS1/WS2 retain v2 gates and evaluation criteria. Hard gates: no baseline mutation, correct coordinates and units, stable revision identity, reproducible geometry, legal data/assets, explicit uncertainty, usable fallback and no unauthorized spending. No aggregate score overrides a failed gate.

### A6. Execution sequence and integration milestones
| Milestone | Parallel activities | Exit evidence |
|---|---|---|
| M0 baseline | Inspect repos, pin refs, verify licenses, freeze schemas and fixtures | Baseline screenshots, test results, contracts and experiment branches |
| M1 core spikes | WS1 freehand and Geo Editor; WS2 source alignment and segmentation; WS3 SC-01/02 | Three prototypes on same site, known dimensions and renderer comparison |
| M2 integrated scene | WS1 semantic commands; WS2 terrain/vegetation; WS3 SC-03–06 | Draw deck, place assets, walk around realistic scene; reload same revision |
| M3 quality extensions | WS2 terrain analysis/registration; WS3 SC-07–10; WS1 board/AI commands | Fixed-camera comparison, splat fallback, optional offline render, approved AI proposal flow |
| M4 decision | Run novice tasks, performance and source validation; time-box SC-11 and other P2 items | Scorecards, reproducible evidence, ADRs, prioritized issue-ready backlog |

P0 failures block a recommendation for the affected capability; P1/P2 can be deferred with rationale. Shared contracts must pass integration tests at every milestone. Keep production untouched; use feature flags and isolated branches. Agent may proceed autonomously within existing local resources; escalate credentials, restricted imagery, paid compute, privacy, destructive changes and deployment. If real data or hardware unavailable, label synthetic/proxy evidence and retain pending gates.

### A7. Final deliverables and reporting
Create `docs/rd-v3/` with master status, fixture/source manifests, shared schema and architecture ADRs; `ws1-canvas/`, `ws2-reconstruction/`, `ws3-rendering/` reports; dependency/license matrix; benchmark raw CSV/JSON and reproduction commands; same-camera contact sheets; demo recordings; integration test report; risks and issue-ready backlog. Link original v2 deliverables rather than duplicating evidence. Maintain experiment status (not started/running/pass/fail/blocked/deferred), commit, owner, artifact, next action and blocker. Report weekly or at each milestone within the execution session; no external scheduling implied.

Final demo: open actual property, inspect source confidence, sketch deck, convert to editable geometry, adjust height/material, walk around it, compare sunlight, branch alternative, reload revision, show deterministic high-quality render and optional AI enhancement with fidelity warnings. Demonstrate a failed registration and fallback. Deliver an architecture recommendation with alternatives and evidence, not a production release claim.

### A8. Agent kickoff
Execute this master plan as an R&D mandate. Start with M0 and produce an experiment inventory mapped to the three workstreams. Preserve existing functionality and all v2 acceptance criteria. Prioritize a believable interactive scene and a frictionless homeowner workflow over photorealism at any cost. Reuse suitable open-source components, benchmark competing approaches, and recommend the smallest coherent production architecture. Do not invent results or prematurely select a framework. No production deployment or incremental spending without approval.

---

## Part B — Retained v2 detailed experimental specification
The following original sections are retained for implementation detail. References to section numbers below refer to Part B. Part A governs the new workstream ownership, rendering scope and milestone order.

## 1. Mission and authority
Discover the lowest-friction way for homeowners to express outdoor design ideas directly on an accurate physical-world model. Build competing working prototypes, measure them, and recommend an architecture based on evidence rather than framework preference. The desired experience is an infinite creative workspace combined with a spatially aware 3D editor and AI visualization. Do not turn this into professional CAD. Do not replace the existing reconstruction pipeline merely to make a demo attractive.

Repositories: https://github.com/mepa1363/slopepack and Unmap (user identifies it as insights/unmap; verify the actual owner, repository and API contracts before integration). Inspect current branches, issues, audit reports, reconstruction contracts, sample assets and tests. Record commit SHAs and baseline screenshots. Reuse existing work where sound. Create isolated experiment branches or packages; do not deploy, incur paid API charges, or rewrite production architecture without approval. Report blockers rather than fabricating data or results.

## 2. Non-negotiable product principles
- Existing physical geometry is immutable by default; proposed changes are separate, reversible revisions. Source accuracy and editor precision are distinct.
- Freehand first, precision when needed. A homeowner can sketch an intention without choosing a tool or entering dimensions; the system offers an editable interpretation, never silently commits it.
- The canvas is spatially aware: every committed mark has an explicit anchor, coordinate frame, attachment surface and provenance. Screen-only notes remain visibly unanchored until resolved.
- Images are derived artifacts, not geometric truth. AI proposes; deterministic geometry and the user validate. Image providers and rendering engines are replaceable.
- Missing or stale site information must be visible. No claim of survey accuracy, structural safety or permit compliance without appropriate evidence.

## 3. Target experience and interaction vocabulary
1. Open a reconstructed property; orient using Unmap context, then enter the local site. Show existing terrain, house, boundaries and confidence indicators. Offer orbit, pan, zoom, top view and eye-level camera presets.
2. Draw anywhere. A stroke across grass can become a path; a closed sketch can become a deck or planting area; a stroke on a wall can become a note or proposed opening. Show a live projected stroke and the selected surface. Do not force semantic classification before drawing.
3. On release, offer a small contextual menu: keep ink, convert to object, add instruction, or discard. Show likely interpretations and let the user correct them. Preserve raw stroke data.
4. Manipulate the result directly: drag, resize, rotate, snap, change height/material, duplicate, delete or lock. Offer dimensions only when helpful. Undo/redo every mutation. Support mouse, trackpad and touch; pen pressure is optional. Distinguish navigation gestures from drawing, including two-finger navigation.
5. Drop a library object or ask AI to add one. Preview its footprint, ground contact and collisions. Ask before accepting a geometry-changing operation. Allow freeform conceptual objects when no parametric type fits.
6. Select an area and write “make this a cozy seating area”; the agent proposes editable scene operations and highlights what will change. Accept all or individual operations.
7. Generate a realistic view from a saved camera. Compare original, geometry preview and AI-enhanced image. Move an object and regenerate. Mark stale renders when geometry changes.
8. Explore alternatives on an infinite workspace: each design card contains a live or thumbnail 3D view, notes, renders and links to a revision. Pan/zoom the board without changing world coordinates. Duplicate an alternative without duplicating the baseline. Provide a focused full-screen 3D editing mode.

### Interaction cases to prototype
| Gesture | Interpretation | Required fallback |
|---|---|---|
| Closed rough loop | Area, deck, patio, bed | Keep ink or choose type |
| Open stroke | Path, fence, wall, note | Choose width/height or keep ink |
| Scribble over object | Select or suggest removal | Confirm; never erase baseline |
| Arrow + text | Anchored instruction | Screen note if no surface hit |
| Drag asset | Object placement | Explicit placement plane if no hit |
| Sketch in empty space | Unresolved intent | Choose work plane or retain note |

## 4. Architecture hypotheses to test
Separate the infinite workspace (2D organization) from the metric 3D site coordinate system. Test a seamless single-viewport experience as well as a board containing focused editors. Never use board coordinates as world coordinates.

- A — Three.js native editor: use Raycaster, OrbitControls, TransformControls, BufferGeometry, glTF and a command history. Evaluate three-mesh-bvh for dense-mesh picking, polygon clipping/triangulation libraries, and optional React Three Fiber/Drei only if compatible with the existing frontend. Prototype terrain-conforming ink and semantic conversion.
- B — Infinite board + embedded 3D: evaluate tldraw and Excalidraw for board interaction, custom shapes, persistence, touch, licensing and embedding a Three.js viewport. Compare event routing, focus, pointer capture and camera synchronization. Avoid running a live WebGL context for every offscreen card; use thumbnails and lazy activation.
- C — Map-integrated editor: MapLibre GL JS with Unmap basemap and terrain, plus a custom Three.js layer. Compare against two coordinated viewports. Evaluate map camera transforms, Mercator scale, terrain picking, depth/occlusion, GPU state and map attribution. Local DTM remains authoritative inside the site; prevent double terrain surfaces and seams.
- D — Blender: prototype a Python add-on using viewport ray casting, modal operators, Grease Pencil or curve objects, snapping and Geometry Nodes. Test headless deterministic rendering and geometry exchange via glTF plus metadata. Compare authoring speed and usability; do not assume homeowners should install Blender. Consider Blender as a backend even if browser editing wins.
- E — Alternative spatial engines: time-box Babylon.js and CesiumJS investigation for picking, gizmos, terrain and 3D Tiles. Only build a full competing prototype if a concrete advantage is identified.

Reference starting points (verify current versions, licenses and APIs): https://threejs.org/docs/ ; https://github.com/gkjohnson/three-mesh-bvh ; https://tldraw.dev/ ; https://docs.excalidraw.com/ ; https://maplibre.org/maplibre-gl-js/docs/ ; https://docs.blender.org/api/current/ ; https://cesium.com/platform/cesiumjs/ ; https://doc.babylonjs.com/ . These are investigation targets, not validated dependencies.

- F — OpenGeos hybrid editor: compare maplibre-gl-geo-editor/Geoman with native Three.js ink using the same canonical commands. Test map-integrated splats and LiDAR as optional appearance and inspection layers, not authoritative picking surfaces. See section 13 for mandatory experiments.

## 5. Canonical spatial model and contracts
Use a versioned SiteModel with source CRS, horizontal/vertical datum, local origin, units in metres, axis convention, source dates, confidence, terrain mesh, existing object IDs, boundaries and immutable source references. Define explicit WGS84 ↔ projected CRS ↔ local ENU ↔ renderer transforms. Use double precision for geospatial calculations and local coordinates for GPU rendering. Document axis conversion (e.g. Three.js Y-up versus ENU Z-up). Do not mix ellipsoidal and orthometric heights without a known transformation.

DesignRevision references a baseline and parent revision. Store typed objects, raw strokes, anchors, material parameters, constraints, commands and camera bookmarks. Meshes are reproducible derivatives. A stroke records pointer samples, world hits, surface IDs, optional triangle/barycentric anchor, normal, pressure, timestamps and unresolved segments. Anchor to stable semantic IDs where possible; detect stale anchors when a mesh is replaced. Store world-space fallback and request reattachment rather than silently moving ink.

Define commands: AddStroke, ResolveStroke, CreateObject, UpdateObject, MoveObject, DeleteProposedObject, ProposeExistingRemoval, SetMaterial, GradeArea, SetCamera, BranchRevision. Each command validates input, records provenance, supports inverse or replay, and is atomic. Persist JSON schema version and migrations. Export scene glTF plus canonical JSON; glTF alone does not preserve semantics or CRS.

Suggested object types: deck, patio, path, planting bed, retaining wall, stairs, pergola, vegetation, furniture, freeform mass and annotation. Begin with deck/path/area and one asset. A deck is a level plane with explicit elevation reference, not a terrain-draped polygon. Paths follow terrain or an explicit grade profile. Retaining walls and grading are conceptual previews, not engineering designs.

## 6. Freehand and spatial interaction implementation
- Raycast from pointer through camera into eligible site surfaces. Return hit position, normal, object ID, confidence and surface type. Filter overlays and non-pickable meshes. Use explicit work planes for elevated or empty-space drawing; expose depth ambiguity.
- Sample and resample strokes in world units, smooth without moving locked endpoints, simplify with a documented tolerance, and preserve original samples. Split strokes at occlusion gaps or surface changes. Avoid projecting through buildings. Show visible feedback when a hit is unavailable.
- Detect closure, approximate lines/rectangles and suggest semantic types using deterministic heuristics first. Optionally compare AI classification using a screenshot and structured stroke features. Return candidates and confidence; never discard the original sketch.
- Snap to vertices, edges, house faces, grid and existing objects with configurable tolerance and a visible toggle. Offer orthogonal constraints and numeric dimensions as optional refinements.
- Use polygon validation, self-intersection detection, triangulation and surface sampling. Reject invalid polygons or preview repairs. Distinguish XY footprint from 3D surface area and slope distance. Check boundary crossings, collision, ground clearance and terrain slope. Unknown source geometry yields unknown checks, not a pass.
- Use a command transaction for a gesture; throttle preview updates and commit once on release. Cancel safely on pointer loss, Escape or touch interruption. Test keyboard accessibility and discoverability of tools.

## 7. Unmap and data integration
Inspect Unmap capabilities before assuming terrain or imagery endpoints exist. Define a provider interface for basemap style, elevation, imagery, attribution and coverage. Use municipal DTM/DEM for ground, DSM for above-ground evidence, footprints and user photos for reconstruction. Record resolution, acquisition date, accuracy metadata and licensing separately. Align sources to common horizontal and vertical frames. Verify the Calgary data licenses for commercial use, caching, redistribution and AI processing. Google Photorealistic 3D Tiles may be tested as optional contextual viewing only after terms review; do not extract geometry, cache prohibited content or send Google-derived screenshots into AI models without explicit rights. Keep restricted context out of conditioning renders. Test site-only operation when basemap is unavailable.

## 8. AI design and visualization pipeline
Render a deterministic scene first. From one camera and revision export RGB/clay, metric depth with near/far metadata, normals, object-ID masks, semantic masks, edges and optional alpha. Preserve camera intrinsics/extrinsics, aspect ratio, crop and source rights. Separate existing/locked surfaces from proposed/editable surfaces. Generate masks for local enhancement. Use user photos only with appropriate permission and record provenance.

Implement a provider capability contract: supported input images, masks, explicit depth/edge controls, seed, output sizes, cost, latency and retention policy. Compare OpenAI and Gemini image editing with a compatible ControlNet/FLUX control workflow and Blender deterministic rendering. Do not imply a model honors depth merely because it accepts an image of a depth map. Keep unsupported controls explicit. Cache by revision/camera/provider/settings only where permitted. No paid calls without budget approval; use mocks or local fixtures until authorized.

AI planner reads structured scene and invokes constrained tools: query terrain, sample profile, list objects, find available area, propose deck/path/area, check collision and validate revision. It returns a previewable command batch with assumptions and unresolved questions. Treat user text and retrieved data as untrusted; validate schemas and permissions server-side. No arbitrary code execution or direct mutation of baseline. Compare manual drawing, sketch-to-object and natural-language-to-object workflows.

## 9. Experimental protocol
Use identical licensed fixtures across engines: flat yard, moderate slope/walkout, steep terraced yard; add a synthetic site with known dimensions, vertical wall, occluded area and deliberately invalid geometry. If real measured ground truth is unavailable, report reconstruction accuracy as unverified; do not substitute DEM resolution for accuracy. Freeze fixture hashes, camera poses and scripted tasks.

| Experiment | Deliverable | Evidence |
|---|---|---|
| E0 Baseline | Current pipeline and UX audit | Commit SHAs, screenshots, failure reproduction |
| E1 Freehand | A and B working browser prototypes | Draw on terrain/wall, no-hit, undo, touch |
| E2 Context | C integrated vs coordinated map | Alignment, picking, seams, attribution |
| E3 Blender | D authoring and render spike | Same deck/path, exchange round-trip, timing |
| E4 Semantics | Shared command and object engine | Raw ink → candidate → editable geometry |
| E5 AI | Conditioning and provider adapters | Same scene/camera, baseline vs conditioned |
| E6 Workflow | End-to-end prototype and usability | Recordings, task completion, errors |

For E5 compare photo+prompt, geometry+prompt, supported explicit depth/masks/edges, and deterministic render with localized enhancement. Use at least three seeds where supported, four cameras, three sites; record all failures, not just best outputs. If budget prevents full matrix, run a declared subset and mark remaining cells pending. Compare locked-object silhouette overlap, projected landmark drift, object count/location, occlusion, visual realism and multi-view consistency. Human review is required; pixel similarity alone is insufficient.

Run the OpenGeos experiments in section 13 alongside E1–E6; reuse the same fixtures, coordinate contracts and scoring gates.

## 10. Acceptance and decision gates
Provisional engineering targets, to be ratified after baseline; not claims about source accuracy:
- Synthetic coordinate round-trip ≤ 1 cm; known planar dimensions within 1 cm or 0.5%, whichever is larger. Save/reload preserves canonical geometry and IDs exactly within serialization tolerance.
- Zero silent baseline changes; undo/redo restores equivalent state. No unanchored stroke represented as a measured object. Invalid geometry is rejected or visibly flagged.
- Target 30 FPS minimum during editing on declared reference laptop, pointer feedback p95 ≤ 100 ms, initial usable site ≤ 5 s on documented fixture/network. Record actual hardware, mesh sizes, browser and measurements; include mobile/touch smoke test.
- At least five representative novice usability sessions if participants are available: draw deck, move it, add path, create alternative, generate view. Target ≥ 80% unassisted completion and median first deck ≤ 60 s after site load. If no participants, run scripted evaluation and mark human usability unverified.
- AI output must not be labeled geometry-locked. Establish provisional image gate: locked visible landmark drift ≤ 2% of image diagonal, no missing/added locked major structures, proposed object count consistent. Report failures and retain deterministic view. Calibrate thresholds with baseline and human review.

Score each candidate 0–5 with evidence: ease of use 30%, spatial fidelity 25%, extensibility 15%, performance 10%, integration/maintenance 10%, licensing/cost 10%. Hard failures in source rights, coordinate integrity or baseline preservation disqualify regardless of score. Compare browser-only, browser+Blender and map-integrated approaches. Record trade-offs and rejected alternatives in an ADR; do not select a winner before testing.

## 11. Execution sequence and outputs
Time-box initial discovery to one engineering day, each major editor spike to 2–3 days, and conditioning/UX comparison to 3–5 days. These are planning assumptions, not deadlines. Escalate when an experiment exceeds its budget or depends on unavailable data. Prefer small vertical slices over broad unfinished features.

Create `docs/spatial-canvas-rd/` with baseline.md, research.md (dated links, versions, license findings), architecture.md, interaction-spec.md, experiment-matrix.md, benchmark-results.md, decision-record.md and implementation-backlog.md. Store reproducible fixtures, test scripts, screenshots and short demo recordings in appropriate repository paths; avoid committing private property photos or large restricted assets. Include commands to run each prototype, environment setup, known limitations, costs and dependency licenses. Create issues only if authorized; otherwise produce issue-ready backlog with acceptance criteria and dependencies.

Required demo: open real or licensed fixture → orient on map → sketch deck directly on terrain → choose semantic deck → adjust elevation → draw path → drop furniture → undo/redo → branch design on infinite board → generate deterministic and AI view (or mock clearly labeled) → move deck → regenerate → reload and verify geometry. Show at least one failed/ambiguous gesture and its recovery. Include top-down, oblique and eye-level views.

## 12. Agent kickoff and reporting
Start by inspecting repository state and identifying reusable reconstruction/rendering modules. Produce a short baseline and experiment plan, then execute independent local spikes without waiting for framework approval. Pause only for destructive changes, external spend, restricted data, deployment, or genuinely missing prerequisites. Do not mark a gate passed without reproducible evidence. At completion provide: recommended architecture and runner-up; measured scorecard; screenshots and recordings; exact commits and run commands; unresolved blockers; phased production implementation plan. If no candidate passes the spatial integrity gates, recommend further reconstruction/editor work rather than shipping a visually convincing but inaccurate product.

## 13. OpenGeos ecosystem investigation — mandatory extension

Organization: https://github.com/opengeos . Review current repository inventory for additional candidates. The following shortlist is based on public documentation discussed during planning, not executed benchmarks. Verify each repository, pinned commit, package API, upstream dependencies, maintenance status, software license, model-weight license and data rights before adoption. Record evidence and reject unsuitable components rather than forcing integration.

| ID | Candidate | Priority | Hypothesis |
|---|---|---|---|
| OG-01 | [maplibre-gl-geo-editor](https://github.com/opengeos/maplibre-gl-geo-editor) | P0 | Reuse freehand geographic editing and snapping |
| OG-02 | [segment-geospatial (SamGeo)](https://github.com/opengeos/segment-geospatial) | P0 | Extract candidate site features from licensed imagery |
| OG-03 | [maplibre-gl-lidar](https://github.com/opengeos/maplibre-gl-lidar) | P0 | Inspect source point clouds against reconstructed meshes |
| OG-04 | [maplibre-gl-splat](https://github.com/opengeos/maplibre-gl-splat) | P0 | Combine realistic captured appearance with editable geometry |
| OG-05 | [GeoLibre](https://github.com/opengeos/GeoLibre) | P1 | Reuse workspace and renderer abstraction patterns |
| OG-06 | [whitebox-wasm](https://github.com/opengeos/whitebox-wasm), [lidar](https://github.com/opengeos/lidar) | P1 | Browser terrain analysis and hydrological research |
| OG-07 | [GeoAI](https://github.com/opengeos/geoai) | P1 | Feature recognition and constrained agent tools |
| OG-08 | [leafmap](https://github.com/opengeos/leafmap), [anymap](https://github.com/opengeos/anymap) | P2 | Rapid data inspection and research notebooks |

### OG-01 — Freehand map-to-world editor
Build a working Geo Editor prototype using Unmap context. Draw a rough deck footprint, refine it, transform geographic coordinates into site-local metres, and generate a level editable deck with explicit elevation. Repeat with a path and planting area. Synchronize selections and revisions with Three.js. Test snapping, undo/redo, touch, rotation, invalid polygons, and pitched-map drawing. Prevent feedback loops and duplicated command histories. Compare with E1 native Three.js on the same tasks. Gate: meet section 10 coordinate and persistence targets; no geographic footprint may silently imply a 3D surface anchor. Vertical-face and elevated drawing remain native 3D or explicit work-plane operations.

### OG-02 — Semantic reconstruction
Use SamGeo on licensed high-resolution aerial imagery with point/box prompts and automatic segmentation where supported. Compare house, deck, path, canopy and lawn candidate masks against manually labeled fixtures. Vectorize, simplify and validate footprints; align with DTM/DSM and LiDAR where available. Use DSM minus DTM only as approximate height evidence after alignment. Store candidate class, confidence, source date, mask and review status; distinguish segmentation from classification. Allow user correction, merge/split and rejection. Measure per-class IoU, boundary error, false positives and manual correction time. Gate: no unreviewed inferred object is promoted to locked measured geometry; report missing/occluded features and source uncertainty.

### OG-03 — Point-cloud inspection
Load licensed LAS/LAZ/COPC/EPT fixtures where supported; verify CRS, datum, units and classifications. Overlay source points and canonical terrain/house meshes. Test picking, filtering, elevation profiles and streaming. Calculate signed residuals, RMSE, median and p95 absolute residuals on comparable surfaces, separating ground and above-ground classes. Report density, coverage and acquisition dates. Use independent checkpoints where available; agreement with reconstruction input is not independent accuracy validation. Gate: known synthetic offsets are detected; no visual-only accuracy certification.

### OG-04 — Hybrid Gaussian splat experiment
Treat this as a dedicated reconstruction/visualization spike, not merely another image provider. Capture a consented backyard or use a licensed sample; evaluate phone video/multi-view photographs and a separate splat reconstruction pipeline (local or approved service). The OpenGeos plugin is a viewer candidate, not a reconstruction engine. Compare MapLibre integration and standalone Three.js/Spark rendering. Register splat coordinates to canonical geometry using independently measured control points where available; record scale, transform, residuals and uncertainty. Keep splats as appearance assets, with terrain/mesh as authoritative geometry for raycasting, dimensions and collision.

Test four modes: mesh only; splat only (visual baseline); hybrid mesh/splat; hybrid with proposed deck/path/furniture. Investigate depth/occlusion, masking or clipping existing splat regions, removal of existing objects, lighting mismatch, disocclusion holes and camera movement. Do not hide failures with generated imagery. If removal cannot be represented reliably, switch to mesh-only for that edit and disclose the limitation. Compare visual realism, registration error, load time, GPU memory, FPS and mobile viability. Gate: canonical geometry remains unchanged; proposed objects align across four camera views; no splat-derived measurement is represented as verified. Record capture burden and privacy/retention controls. No external uploads without permission.

### OG-05 — GeoLibre architecture audit
Inspect project serialization, renderer adapters, synchronized views, plugin interfaces, event routing and browser processing. Identify reusable modules versus patterns worth reimplementing. Produce a dependency and licensing map. Prototype only a narrow adapter or synchronized view if it improves E2. Do not fork the entire GIS application or import its professional GIS UX into the homeowner workflow.

### OG-06 — Terrain analysis
Inventory actual supported Whitebox WASM operations; compare slope, profiles, drainage and conceptual cut/fill against existing SlopePack algorithms or independent reference calculations. Investigate the lidar Python package for terrain depressions/hydrology, not as a general mesh reconstruction engine. Use synthetic planes, known volumes and real terrain; measure numerical error, runtime, memory and edge/no-data behavior. Verify units, grid resolution and boundary conditions. Drainage predictions are indicative only; no engineering or flood-safety certification. Use a worker if browser computation blocks editing. Adopt only operations with demonstrated accuracy and practical benefit.

### OG-07 — GeoAI and agent integration
Inventory actual detection/classification models, supported inputs and MCP tools. Compare with SamGeo and existing reconstruction pipeline. Wrap only useful capabilities in a read-only, schema-validated adapter; separate analysis proposals from mutation commands. Test an agent identifying existing trees, querying slope and proposing a deck while preserving locked objects. Validate permissions, data provenance, confidence, timeouts and failure recovery. No arbitrary code execution, unrestricted tool calls or direct baseline writes. Measure detection quality, latency and resource cost; mock paid or restricted services.

### OG-08 — Research tooling
Time-box leafmap/anymap investigation to data acquisition, inspection and reproducible notebooks. Prefer existing tools if they already cover these needs. Do not add notebook dependencies to the production editor without a demonstrated benefit.

## 14. Integrated architecture and revised execution plan

The following is a hypothesis, not a selected production stack:

```mermaid
flowchart TD
  U[Unmap: licensed geographic context] --> R[Reconstruction and source alignment]
  R --> S[Canonical site model: metric terrain and semantic objects]
  G[SamGeo / GeoAI candidate extraction] --> R
  L[LiDAR inspection and validation] --> R
  S --> D[Canonical design revisions and command engine]
  B[Infinite workspace] --> M[MapLibre / Geo Editor]
  B --> T[Three.js or alternative 3D editor]
  M <--> D
  T <--> D
  P[Registered Gaussian splat appearance] --> T
  W[Whitebox / terrain analysis] --> D
  D --> V[Deterministic rendering and conditioning passes]
  V --> A[Swappable AI visualization providers]
```

Canonical geometry, commands, provenance and validation remain owned by SlopePack. Unmap remains reusable infrastructure. OpenGeos libraries are replaceable adapters; their internal project state must not become the canonical design record. The appearance layer is optional and must degrade gracefully to a mesh-only view.

Execution order: E0 baseline and dependency/license discovery; E1/E2 with OG-01; parallel OG-02/03/04 reconstruction and appearance spikes; E3/E4 shared semantics and Blender comparison; E5 conditioning benchmark including hybrid versus mesh-only; OG-05/06/07 targeted follow-ups; E6 integrated homeowner workflow. OG-08 is optional if research tooling is already sufficient. Time-box each initial OpenGeos spike to 1–3 engineering days as a planning assumption; escalate missing data, compute or rights rather than bypassing gates. A blocked experiment is not a pass.

Extend the required demo with a feature correction, source point-cloud overlay, hybrid splat/mesh toggle, a proposed deck over captured appearance, and a failed registration or masking case with explicit fallback. Use the same site and revision across views. If real capture or data is unavailable, label synthetic evidence and keep the corresponding real-world gate pending.

Additional deliverables under `docs/spatial-canvas-rd/`: `opengeos-evaluation.md`, `dependency-decision-matrix.md`, `hybrid-reconstruction.md`, and `source-accuracy-report.md`. Include pinned versions, reproducible commands, fixture manifests, licensing evidence, quantitative results, screenshots and recordings. For each candidate record integrate/adapt/reject/defer, rationale, alternatives, maintenance burden and blockers. Update the existing architecture decision record and issue-ready backlog rather than creating a disconnected plan. Do not select a winner before comparing evidence under section 10. Retain Three.js, Blender and other original experiments.

**Original mandate north star:** a homeowner can draw what they imagine on the actual shape of their backyard, and SlopePack turns that intention into an editable, spatially grounded design and a believable visualization.
