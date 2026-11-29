# Spatial Canvas editor experiment

The yard opens in drawing mode. Sketch a loop, choose **Deck**, then set its level above the fixture datum. The plan, Three.js surface and both boards share one revision history. The initial site is a synthetic moderate slope. Append `?site=flat` or `?site=steep` to repeat with another fixture. Coordinates and camera poses come from [the frozen fixture](../fixtures.json).

## Run locally

Use Node 24, npm and the lockfiles. These commands start local research servers. From the repository root, install the three packages and start the map server.

```sh
npm ci --prefix research/spatial-canvas/hybrid
npm ci --prefix research/spatial-canvas/editor
npm ci --prefix research/spatial-canvas/map
npm --prefix research/spatial-canvas/map run dev
```

In a second terminal, start the editor and open http://127.0.0.1:4177.

```sh
cd research/spatial-canvas/editor
npm run dev -- --port 4177 --strictPort
```

For the recorded production-bundle configuration, build the editor and start Vite preview. The map stays on port 4178. The local proxy gives both views the same origin.

```sh
cd research/spatial-canvas/editor
npm run build
npx vite preview --host 127.0.0.1 --port 4179 --strictPort
```

## Open a real property

Choose **My property** from the canvas. The workspace opens in a yard view centred on the placed iPhone point cloud. Switch the surface to accepted ground (DEM), original bare earth (DTM) or upper surface (DSM). Hide the scan to see the terrain at full opacity. The observations inspector includes height above the original DTM. **CAD plan** and **Download site DXF** use the original metric drawing from the same property pack.

Prepare a workspace from the original Studio preview directory or locked lot pack, the vertex-coloured PLY and the placement saved from the viewer. Keep the output in the private lot directory. From the repository root run:

```sh
uv run --frozen --with plyfile --with pillow python research/spatial-canvas/field/prepare_property.py \
  "$PACK_DIR" "$SCAN_PLY" "$PLACEMENT_JSON" "$PRIVATE_LOT/yard.slopepack"
```

The preparer verifies the production package output receipt at its original path, and checks the scan SHA-256, project frame, metric DXF units and CAD audit. It preserves the original CAD and samples up to 200,000 coloured points for display. Choose **Open local workspace** to read the archive on your device. For automatic opening, put `SLOPEPACK_PROPERTY_FILE=/absolute/private/path/yard.slopepack` in the editor’s ignored `.env.local` and restart the local server. The production build contains the generic viewer. The scan and location stay in the local archive.

**Draw a deck footprint** activates measured-ground picking on the accepted DEM. Switch to **Plan view**, place the corners, close the outline and save the draft. The draft records projected coordinates, anchor elevations and vertical datum. Reopen it in the same property workspace. The standalone sketch saves independently of the synthetic canvas revision history. Field controls are still needed to confirm scan registration or use it for dimensions.

The following replay opens the archive in Chromium, selects surfaces, sketches a rectangle on measured cells, reopens the saved footprint and compares the downloaded DXF byte-for-byte. It writes screenshots, a WebM recording and a JSON result beside the private archive.

```sh
uv run --frozen python research/spatial-canvas/editor/property_replay.py "$PRIVATE_LOT/yard.slopepack"
```

### Compare two terrain sources and open the yard offline

With a federal workspace and a municipal pack in the same site frame, the following commands compare every original scan point on shared measured triangles and embed the viewer, scan sample and CAD in a local HTML file. Use a fresh private output directory and open its `open-yard.html` from disk. The comparison records source hashes. The offline exporter checks that the comparison belongs to the selected workspace.

```sh
uv run --frozen --with plyfile --with pillow python research/spatial-canvas/field/compare_terrain.py \
  "$FEDERAL_PACK" "$MUNICIPAL_PACK" "$SCAN_PLY" "$PLACEMENT_JSON" "$PRIVATE_LOT/yard.slopepack" "$FIELD_DIR"
node research/spatial-canvas/editor/build_offline.mjs "$PRIVATE_LOT/yard.slopepack" "$FIELD_DIR"
```

Use separate sheets for landmarks used in registration and independently measured checkpoints held back for field verification. The full scan comparison describes agreement with modeled ground. [Registration sheet](../field/registration-landmarks.csv) · [Independent checkpoint sheet](../field/independent-checkpoints.csv) · [Field session instructions](../../../docs/residential-field-session.md)

## Reproduce the measurements

Install the repository's locked Python environment with `uv sync --frozen`. Install its Chromium binary with `uv run playwright install chromium`. Run from the editor directory with the map server and preview running. The workflow captures browser video locally with Playwright and needs ffmpeg for the 2× playback encode. The reference-laptop benchmark and inset-board experiment additionally use installed Google Chrome on macOS.

```sh
npm test
node picking.mjs
export CANVAS_URL=http://127.0.0.1:4179
uv run python journey.py
uv run python bridge.py
uv run python hardware.py
uv run python embedded.py
```

- [Workflow recording](evidence/workflow.webm) shows map orientation, a missed stroke, deck/path conversion, a bench, history, overlay modes, a failed registration, a branch, mock enhancement and reload. The warm-tinted comparison is a local deterministic image filter labeled as a mock. No paid calls.
- [Journey observations](evidence/journey.json) include the software-rendered fallback and a two-contact mobile emulation. The deck corners are screen-projected, drawn via pointer events and checked against the known 4 × 3 m footprint after explicit grid snapping. This tests the editor and fixture rather than field reconstruction accuracy.
- [Reference laptop trials](evidence/hardware.json) report the browser, OS, GPU backend, elapsed frames, worst frame, p95 and sample counts. Each trial draws four loops. Feedback ends after CPU submission of the visible frame and excludes display scanout. Load time starts at navigation and ends after two animation frames on localhost.
- [Bridge observations](evidence/bridge.json) exercise wall notes, Geoman freehand input, explicit ground attachment, duplicate-history avoidance, stale rendering and local glTF export. The geographic raw input retains its original screen and longitude/latitude samples. Its accepted proposal references the current terrain version separately.
- [Picking timings](evidence/picking.json) use 128 deterministic vertical rays per mesh with the same CPU, V8 runtime and vertex arrays. BVH construction is reported separately. The ordinary editor uses Three.js Raycaster on the small eligible meshes.
- [Inset-board observations](evidence/embedded.json) cover actual deck creation, wheel routing and focus return in both toolkits. The board initially shows thumbnail revisions and no active site rendering. **Edit on board** opens a single interactive site inset over the board. **Open** returns to full-screen site editing. Board panning or zooming does not mutate metric geometry.

## Data and replay

The editor uses the shipped viewer's heightfield mesh builder and ENU-to-Three transform. Only source terrain and house meshes participate in attachment picking. Raw samples include timestamp, screen position, pressure when available, surface, triangle, barycentric coordinates, mesh version, normal and world-space fallback. Misses remain explicit. A reviewed feature is still an inference. Geometry and pressure values carry synthetic fixture provenance.

[Revision schema v1](revision.schema.json) defines the stored command document. Ajv checks new transactions and loaded revision logs. The engine checks triangle membership, finite placement, site boundaries, house collisions, deck clearance, polygon intersections, object locks, and the replayable redo tail. A gesture produces one atomic accepted transaction. Forks copy the parent command prefix and reference one immutable baseline. JSON storage uses a separate key per site. Incompatible imported versions and stale baseline IDs are rejected. A corrupt stored design is retained while a recovery workspace opens. This is the first schema version. Existing production scene and Studio files require a separate explicit adapter.

The local **Export scene** download contains the baseline definition, canonical revision JSON and glTF geometry. Visibility changes in the appearance panel do not remove source geometry from export. [Mesh-only](evidence/oblique.jpg), [hybrid](evidence/hybrid.jpg) and [registration failure](evidence/misregistered.jpg) use the same revision. The captured Houseplant in the screenshots and recording is by Marcel Padilla. The adapter changes its display rotation and scale. [Captured asset and attribution](https://github.com/marcelpadilla/splats/tree/c3e5ec0a8ddb3ab26f28a067a29d272fe1a23411/data/plant) · [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/). Its display scale carries no independent field measurement. The ground and house are explicitly synthetic. Source rights, point residuals and capture limitations are in [the hybrid spike](../hybrid).

## Scope and dependency decisions

| Component | Direct pin and software terms | Experiment |
|---|---|---|
| Three.js, three-mesh-bvh | 0.178.0 MIT, 0.10.0 MIT | Native scene, raycasting, OrbitControls, triangulation, glTF export and dense-pick benchmark. The production viewer uses its own Three.js pin. |
| Excalidraw | 0.18.1 MIT | Board images, links, notes, pan/zoom and local persistence. Thumbnail layout and local scene history have separate storage. |
| tldraw SDK and assets | 5.6.2, tldraw license | Local comparison of shape cards, wheel routing, focus and storage. The SDK displays its production-license notice. Production rights require a separate decision. [Upstream license](https://github.com/tldraw/tldraw/blob/main/LICENSE.md) |
| Spark | 0.1.10 MIT | Optional appearance adapter. Dedicated viewer comparison and real asset credits live alongside the hybrid spike. |
| React and React DOM | 18.3.1 MIT | Used only in lazily loaded board adapters. |
| simplify-js | 1.2.4 BSD-2-Clause | Simplify ink in the horizontal metric plane at 0.06 m tolerance, retaining original samples. |
| robust-segment-intersect and polygon-clipping | 1.0.1 MIT and 0.15.7 MIT | Validate footprints and reject house intersections. |
| Ajv, Vite | 8.17.1 MIT and 6.1.0 MIT | Validate JSON Schema and serve/build the isolated experiment. |

The available snap control uses a 0.25 m grid. A work plane anchors a note to an explicit height. It does not establish measured 3D geometry in empty space. GradeArea is a reversible proposed level surface, with no cut/fill or drainage certification. Bench preview checks the house and parcel. Collisions among proposals, generic model importing, feature-instance editing, arbitrary production-pack import, full pen/trackpad accessibility and cross-tab collaborative history still require separate work. The browser recording uses a fixture canopy review card. The independent aerial segmentation experiment has its own evidence and coordinate system. All task completion reported here is scripted.

## Failures observed during the runs

The first live-board drag landed on Excalidraw's input canvas even when the site inset was visible. Giving the board its own CSS stacking context restored input ownership. A host message panel initially intercepted the embedded map's drawing toolbar. The panel now passes input through, with only the attachment button accepting clicks. The first development-server load of the optional Spark dependency restarted the page during the point-overlay capture. The recorded workflow uses the built editor bundle and waits for the appearance adapter before taking its screenshots.

On the M1 reference laptop, one of the final three Metal trials contained a 33.4 ms frame, at the edge of the 30 FPS floor. The software-rendered fallback averaged 24.38 FPS and missed that floor. Quantitative results apply to the 4,052-triangle editing case. The separate hybrid benchmark measures splat costs. No participant task times or physical-phone results were collected.
