# Spatial canvas and homeowner interaction

The v3 study reuses the Three.js editor, Geo Editor and Excalidraw from the v2 research branch. A single command history owns the proposed design. The same live Three.js scene used in the rendering experiment receives accepted sketches, object edits and camera changes. The optional study opens at `/?study=v3` and adds the frozen benchmark objects, material tiers, sunlight, source confidence, preservation notes and a walk mode. [Public homeowner recording](../../../research/rd-v3/canvas/evidence/homeowner.webm) · [Scripted task observations](../../../research/rd-v3/canvas/evidence/journey.json) · [Spatial exchange](../../../research/rd-v3/CONTRACT.md)

## Decisions from the trials

Use native surface ink for the next field pilot. It supports drawing directly on the viewed terrain and gives immediate feedback when the ray misses. Keep the map for geographic drafting and the board for alternatives. The runner-up pairs the same editor with an offline Blender render. None of the scripted timings establish which interaction homeowners find easiest. The previous comparison includes Blender authoring, tldraw, Babylon and Cesium, with a scored engineering assessment and separate licensing decisions. [v2 architecture scorecard](../../spatial-canvas-rd/decision-record.md) · [Blender viewport proof](../../../research/spatial-canvas/evidence/blender-viewport.json) · [Other engine trials](../../../research/spatial-canvas/evidence/alternative-engines.json)

Four real browser interaction paths drew the same 4 × 3 m outline over the seeded deck on the moderate fixture. Each added one level deck and reloaded with the same revision hash. The native variants used 0.25 m grid snapping and known screen targets. Matching existing controls makes this an optimistic precision task. Geographic input stayed unresolved during the exchange, then required explicit ground attachment. The earlier off-grid trial missed its short-edge tolerance and required numeric refinement. Its pitched-roof test missed the true horizontal location by over six metres. [Four-way raw results](../../../research/rd-v3/canvas/evidence/modes.json) · [Earlier map trials and failure reproduction](../../spatial-canvas-rd/map-context.md)

| Input and context | Raw samples with surface hits | Final four edge lengths in metres | Script elapsed, one run |
|---|---:|---|---:|
| Native plan | 34/34 | 4, 3, 4, 3 | 1.12 s |
| Native oblique | 34/34 | 4, 3, 4, 3 | 0.84 s |
| Live site on Excalidraw board | 34/34 | 4, 3, 4, 3 | 1.53 s |
| Geographic freehand with explicit attach | 0/34 | 4, 3, 4, 3 | 2.15 s |

The end-to-end recording shows a missed gesture, source inspection, deck and path interpretation, changing elevation and material, marking an inferred tree for preservation, moving a bench, undo and redo, accepting a local seating proposal, inspecting source points and a registered splat, and a rejected registration. A board branch retains the original scene while morning and evening light and L3 materials use the same geometry. A later edit marks the old image stale. The registered-returns view displayed all 3,934 WS2 observations with their measured synthetic elevations. The shifted WS2 cloud and the older appearance-only capture have separate failure controls. All six viewport modes exported byte-identical mesh-reference JPEGs for a fixed revision and camera. The still includes approved materials and proposed geometry. The historic captured splat is excluded from these files and from newly stored board thumbnails. [Registered points](../../../research/rd-v3/canvas/evidence/registered-returns.jpg)

The downloaded JPEG's SHA-256 and committed revision hash matched the exported receipt. The optional enhancement in the editor is a labeled local color filter. [Registration fallback](../../../research/rd-v3/canvas/evidence/rejected-registration.jpg) · [Evening branch](../../../research/rd-v3/canvas/evidence/branch-evening.jpg) · [Deterministic image](../../../research/rd-v3/canvas/evidence/view.jpg) · [Render request and result](../../../research/rd-v3/canvas/evidence/render.json)

## Walkthrough and responsiveness

A selected deck can gain a flight of conceptual treads in one reversible transaction. The treads are visible proposed meshes with stable IDs. Moving a parent deck regenerates its treads inside the same transaction. A keyboard or touchscreen can advance in 0.32 m increments or turn 15°. A swept movement check samples at intervals up to 0.04 m. It uses the canonical house, wall, synthetic tree controls, proposal footprints and WS2's source-coverage gap. A 0.22 m horizontal body radius guards obstacles. A 0.21 m per-sample ledge limit and 1.65 m eye height are walkthrough parameters. No physical clearance or code approval follows from these choices. [Walk kernel and controls](../../../research/spatial-canvas/editor/walk.js) · [Automated crossings](../../../research/spatial-canvas/editor/walk.test.mjs) · [On-deck view](../../../research/rd-v3/canvas/evidence/walk-deck.jpg)

A conservative inner extent and missing-quad envelope from WS2 govern complete footprints, path width, furniture extent and walk body radius. The same validator runs on commit, fork, restored history and the redo tail. Both points (8.75, −7) and (9.85, −8.4) in the moderate yard are withheld despite falling outside the original missing-vertex box. [Source support gate](../../../research/spatial-canvas/editor/coverage.js)

All three gradient fixtures passed the synthetic obstacle, boundary, path, tread ascent/descent and adjacent ledge tests. The first steep-site tread calculation intersected rising ground along its width. Deriving a lower bound for the tread elevation from its corners recovered the 35% control. Real unknown ground, full-body collision against arbitrary meshes, head clearance, railings, wheelchair access and physical mobile motion remain open. The editor reran emulated touch walking in a 390 × 844 Chrome viewport. The earlier editor study separately exercised touch drawing and interruption by a second finger. [v3 touch observations](../../../research/rd-v3/canvas/evidence/touch.json) · [v2 touch observations](../../../research/spatial-canvas/editor/evidence/journey.json)

Apple M1, 16 GiB MacBook Air, macOS 27.2.1 and Chrome 158.0.8127.38 used the ANGLE Metal backend. Three fresh browser contexts loaded the moderate study on loopback with a warmed Vite server. The 2,202 × 1,168 window left exactly 1,920 × 1,080 drawing-buffer pixels after editor chrome. L2 submitted 28 draws and 10,268 triangles for the sampled scene. Each trial had a 500 ms warm-up and 25 material changes. Timing starts immediately before the actual button handler and ends at the next animation callback. Frame intervals use the renderer's animation loop. Walk timings cover 24 alternating forward/back button handlers per repeat and end at the first animation callback with a newer submitted Three.js render frame. Display scan-out, first-time installation, physical phone performance and thermal telemetry were outside this measurement. [Per-frame and per-edit observations](../../../research/rd-v3/canvas/evidence/timing.json) · [Timing probe](../../../research/rd-v3/canvas/timing.js)

| Repeat | Frame p50 / p95 | Edit p50 / p95 | Walk p50 / p95 | Shell ready after two frames | Resource transfer |
|---|---:|---:|---:|---:|---:|
| 1 | 16.7 / 16.7 ms | 17.3 / 17.9 ms | 16.7 / 18.3 ms | 174 ms | 3.83 MB |
| 2 | 16.7 / 16.8 ms | 17.3 / 17.8 ms | 16.7 / 17.3 ms | 150 ms | 3.83 MB |
| 3 | 16.7 / 16.7 ms | 17.3 / 19.1 ms | 16.6 / 17.6 ms | 155 ms | 3.83 MB |

Generate stays disabled while material initialization is pending. Missing maps produce an explicit fallback in the view and receipt, and an unreadable registered point cloud returns to the mesh. [Readiness and failure checks](../../../research/rd-v3/canvas/evidence/readiness.json)

The script waits for L2 setup before exercising the editor. The shell-ready timestamp can precede the last texture decode. A throttled remote load and a true cold-cache startup remain open. The integration run completed eight timed task groups with zero page errors. No novice participants were available. Error rates, assistance, subjective ease, the 80% unassisted target and the 60-second first-deck target remain unverified. Automated pointer input knows the correct target in advance.

## Actual residential property

The local property route opened a checksummed archive containing a placed phone scan, DTM, DSM, accepted ground and a metric CAD plan. The replay clicked a footprint and reopened it in the projected frame. The proposed level deck passed checks across its full footprint for parcel containment, building and protected areas, and measured terrain cells. The replay verified the private PNG hash, source hashes, projection and vertical datum, actual material bytes, corrupt-texture fallback, expected drawn corners and byte-identical CAD export. An altered origin was rejected. [Redacted property result](../../../research/rd-v3/canvas/evidence/private-replay.json) · [Footprint support checks](../../../research/spatial-canvas/editor/property-support.js)

On that same parcel, the recording follows the original stone deck and a wood alternative raised another 0.30 m. Each design restores its measured footprint, level, camera eye, target, up vector, field of view, clipping planes, light and source layers. A local alternatives file preserves both designs across a page reload and binds them to the archive and revision hashes. Both restored PNGs matched their original bytes. The renderer validates each export against the shared RenderResult schema before download. A saved file with an incorrect site hash left the active design intact. Morning and evening produced different images from the same deck and camera. Both render receipts store the timestamp, timezone and output digest. The sun uses a Calgary-centre position and approximate grid north. [Property adapter](../../../research/spatial-canvas/editor/property-concept.js) · [Private replay assertions](../../../research/spatial-canvas/editor/property_replay.py)

The replay stepped 0.24 m and turned on both the measured ground mesh and the proposed deck. Eye height was 1.65 m above each supporting surface. Movement checks a 0.44 m wide body against the parcel, protected areas, measured cells and deck edge along each step. Inspection selects accepted ground even from the DSM or scan-only view, and exits when the source surface changes. Ground and deck have separate entry controls because the private concept has no designed stair. For the registration failure drill, the adapter tested a candidate half-metre displacement at 12 positions in the checksummed display cloud. It withheld the scan at 0.50 m RMSE and kept the terrain and deck visible. Restoring the archived display transform restored the scan. The comparison tests display placement. Independent field registration, unobserved obstacles, detailed clearance and survey accuracy remain open. The deck elevation uses the highest measured corner of every overlapping cell. [Bounded movement and registration check](../../../research/spatial-canvas/editor/property-inspection.js)

The public dataset contains original CC0 yard controls and synthetic observations. The optional hybrid footage shows the attributed Houseplant splat by Marcel Padilla, CC BY 4.0, at a chosen display scale. Materials are local Poly Haven CC0 derivatives. The residential archive, private alternatives, four render bundles, images and recording remain outside Git. The public replay requires no addresses, private photos, hosted data or paid services. [Splat attribution](../../../research/spatial-canvas/hybrid) · [Material sources](../../../research/rd-v3/rendering/assets/sources.json)

## Reproduction

From the repository root use Node 24, the npm lockfiles, the locked Python environment, Playwright's Chromium, installed Google Chrome and ffmpeg. Install the four local packages once. The v3 public runner uses available loopback servers on ports 4178 and 4277, starts missing ones and stops its own processes. Use `--only journey`, `modes`, `timing`, `touch` or `readiness` to replay a subset. The run creates fresh synthetic revision IDs and timing records. Published images and receipts identify their corresponding revision.

```sh
for dir in viewer research/spatial-canvas/{editor,map,hybrid}; do npm ci --prefix "$dir"; done
uv sync --frozen
uv run --frozen playwright install chromium
research/rd-v3/canvas/run.sh
```

The real-property experiment requires the local archive and a fresh private output directory outside the repository. While the local editor is running, open `http://127.0.0.1:4277/property.html?study=v3`, load the archive, save a closed footprint on accepted ground and open it under **Deck concept**. To replay and retain private evidence, run the command below. It prints a redacted receipt. The folder contains `private-alternatives.json`, the recording `canvas-property-demo.webm`, and four PNG-plus-receipt ZIPs for the original evening view, morning, the alternative and the registration fallback. [Private replay](../../../research/rd-v3/canvas/private_replay.py)

```sh
uv run --frozen python research/rd-v3/canvas/private_replay.py "$PRIVATE_WORKSPACE" --private-dir "$NEW_PRIVATE_DIR"
```

## Next work

1. Extend the one-deck property adapter to the shared board and full proposal history. Test a moved multi-object design with stable protected IDs on the residential pack, including a footprint straddling an unknown cell and an explicit approved stair.
2. Test plan, oblique and board from an empty design with five consenting novices. Counterbalance task order and record assistance, completion, errors, time, and ease. Revisit the interaction ranking with those results.
3. Test walk, pinch/navigation interruption and material edits on a physical phone. Measure frame presentation, heat, memory and input latency on the same scene. The highest-risk interactions are direct drawing at eye level, passing stairs near a drop and switching input focus between board and canvas.
