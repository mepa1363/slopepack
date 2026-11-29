# Real-time visualization and rendering

**Keep deterministic, metric-scaled materials and directional shadows available in the interactive editor. Qualify the visual result with homeowners before choosing L2 or L3 as a default.** On this fixture, one material pass and three extra PBR channels changed the rendered ground, deck and patio at a modest measured cost. The window patterns are illustrative, the deck has a thin top and posts, and the source model has no adjacent properties. A more elaborate shader cannot establish that a person will recognize their yard. [Moderate-site contact sheet](evidence/moderate-tiers.jpg) · [Flat](evidence/flat-tiers.jpg) · [Steep](evidence/steep-tiers.jpg)

## What ran

All three interactive tiers use the same live Three.js r178 studio, canonical design history, pickable meshes, stable source IDs and camera objects. L1 uses flat base materials and a ground grid, L2 adds physical-repeat colour maps, a synthetic façade atlas, a directional shadow map and filmic tone mapping. L3 also reads OpenGL tangent-space normals, roughness and material ambient occlusion. The material adapter generates all decorative geometry outside the raycast roots. Sun position comes from the fixture longitude, latitude and offset-bearing timestamp. Geometry-only export still uses the original locked terrain, building and proposals. [Adapter](../../../research/rd-v3/rendering/appearance.js) · [Scene integration](../../../research/spatial-canvas/editor/scene.js) · [Material and asset receipts](../../../research/rd-v3/rendering/assets/README.md)

The 54 reference captures cover three grades, the six frozen plan/orbit/eye positions and three interactive tiers at 1920 × 1080. Ten additional moderate-site captures test individual effects under the same camera. All 64 include a compatible RenderResult and byte hash. Supplemental records include the measured world-to-camera/projection matrices and a SHA-256 over the baseline/proposal mesh vertex positions, indices, object IDs and world transforms. Each site produced one mesh hash and identical camera matrices across tiers and ablations. The first capture exposed a 0.028 mm plan-camera nudge from the orbit controller. Restoring the bookmark after the controller update removed that discrepancy in the final capture. [Render requests and results](evidence/render-results.json) · [Actual camera and mesh evidence](evidence/renders.json) · [Verification](../../../research/rd-v3/rendering/verify.mjs)

## Frame time and memory

Headless Chrome 158 used native ANGLE/Metal on an Apple M1 MacBook Air with 16 GiB RAM, macOS 27.2.1, DPR 1. Each of 51 runs included 12 warm-up intervals and 48 sampled RAF intervals during a small repeatable camera sweep. Each configuration ran three times, with the tier order shuffled per repeat. Time-elapsed WebGL queries sampled GPU work separately. The display refreshed around 60 Hz. No physical phone, scan-out, sustained thermal telemetry or complete GPU memory reading was available. Engine object counts and JS heap are included in the raw data. [Raw intervals, GPU queries, loads and transfer](evidence/raster.json)

| Moderate orbit, three repeats | Median submitted GPU time | Range of repeat-level p95 frame intervals | Rendered triangles |
|---|---:|---:|---:|
| L1 | 0.95 ms | 16.70–16.70 ms | 10,256 |
| L2 | 1.64 ms | 16.70–16.80 ms | 10,268 |
| L3 | 1.89 ms | 16.70–16.76 ms | 10,268 |
| L3, vegetation hidden | 1.82 ms | 16.70–16.80 ms | 4,004 |
| L3, shadows disabled | 1.35 ms | 16.70–16.80 ms | 10,268 |

The 33.3 ms laptop threshold held across all sampled configurations. The nine first usable observations ranged from 0.236 to 0.718 s and 3,255,726 transferred bytes each, including development modules. The loopback server, OS asset caches and persistent browser differ from a residential network. The moderate L3 JS heap range was 12.7–15.8 MiB. Hiding foliage reduced calls from 28 to 23. The adapter deliberately kept its buffers resident, so this toggle measures visibility cost. The heap includes browser GC variance. Texture/generator memory and reported triangle counts are in the raw per-repeat records. [Site and configuration results](evidence/summary.json)

## Controlled experiments

| Experiment | Findings and decision |
|---|---|
| SC-02 material ablations | On the moderate SE eye view, masking differences above 8/255 in any JPEG sRGB channel changed 31.24% of pixels when the physical repeat was replaced with a common 8 m scale, 6.08% for the façade, 44.53% for ground texture, 6.07% for material AO, 10.05% for shadows and 43.12% for tone mapping. L2 versus L3 changed 10.93%. These measures identify visible changes. Human preference and resemblance to a real site remain open. Keep physical UV scale and shadows as testable controls. [Ablation sheet](evidence/ablation.jpg) |
| SC-03 vegetation | WS2 provided nine candidate instances across the three graded fixtures, with three trees per site. Seeded leaf cards, instanced branch segments and underplanting simplify to canopy clusters at 28 m with hysteresis. The output explicitly labels species unknown. Plant centres and heights come from registered returns, while the generic crown/underplanting are illustrative. In the moderate site, omitting vegetation changed 5.8% of SE-view pixels. Occlusion in the NE eye view illustrates why a tree silhouette needs checking against site capture. [WS2 observations](../../../research/rd-v3/reconstruction/observations.json) · [NE eye, L3](evidence/images/moderate-eye-ne-L3.jpg) |
| SC-04 façade and terrain | Eight analytic control points per site attach the original synthetic atlas to the east wall. Max UV discrepancy across sites was 0.000006 texel. Rays 1 mm inside and outside the footprint hit roof and terrain respectively, with maximum seam-height error below 0.0000001 m. A deliberate U offset of 0.15 produced 115.2 texels of error and switched the façade to solid mesh. Blocking all twelve fetched maps preserved geometry and generated twelve warnings per site. Actual photo registration and independent property residuals are pending. [Failure receipts](evidence/faults.json) · [Fallback](evidence/fallback.jpg) |
| SC-07 sunlight | The adapter converts ENU sun direction to the renderer’s east/up/south basis. Morning, noon and evening retain the same SE camera, revision and geometry hash. The shadow comparison uses only synthetic occluders and a local fixture horizon. The aggregate solar study checks the algorithm independently. [Lighting sheet](evidence/lighting.jpg) · [Independent check](../../../research/rd-v3/verify_sun.py) |
| SC-08 backend interchange | The editor exports the visible appearance to glTF for the separately executed path tracer/Blender comparison. A directional-light transport defect surfaced because glTF lights emit along local −Z, while Three’s light uses its target. The exporter now derives and checks the clone orientation without mutating the live light. Export per camera to preserve vegetation LOD. Sky, hemisphere lighting and final tone mapping require renderer-specific handling. [Matched export runner](../../../research/rd-v3/backends/export_appearance.py) |
| SC-09–10 splat and enhancement | Prior execution exposed splat spill onto proposed geometry and generated imagery that changed fixed features. The live studio keeps appearance separate from picking and retains the mesh-only mode. V3 plant/registration controls and mesh hashes cannot validate real-property splats or generated images. Carry the field consent, independent alignment and locked-object image gates forward. [Prior registered hybrid study](../../spatial-canvas-rd/hybrid-reconstruction.md) · [Prior image fidelity evidence](../../spatial-canvas-rd/decision-record.md) |
| SC-11 wet appearance | A fixed-seed wet/dim preset changes roughness and sun intensity. At the SE eye it changed 57.51% of pixels above the same threshold. It preserved the frozen mesh hash. This demonstrates a conceptual material variant. Accurate local weather, seasons, moving shadows and wind-driven canopy shape require separate evidence. [Fixed-camera comparison](evidence/lighting.jpg) |

## Upstream experiments and rights

We pinned Copenhagen Twin to `c230030b3e96ed1b1a2ed91b212666791552584b`. Its façade LOD uses viewing distance and observed atlas density. Its ground shader varies roughness and material coverage, its postprocessor selects AgX, and its main loop can run GTAO. We ran 26 upstream tests for façade layout, physical styling, ground and texture memory. The first sparse checkout omitted supporting budget and building metadata. Including the pinned files allowed all 26 tests to pass. For this parcel we tested local material AO, ACES filmic tone mapping and a single PCF shadow map. We did not measure a GTAO port. No Copenhagen city photos, models or atlas data ship with the prototype. [Façade LOD](https://github.com/martincollignon/copenhagen-twin/blob/c230030b3e96ed1b1a2ed91b212666791552584b/js/facade-lod.js) · [Ground shader](https://github.com/martincollignon/copenhagen-twin/blob/c230030b3e96ed1b1a2ed91b212666791552584b/js/ground-shader-cph.js) · [Postprocessing](https://github.com/martincollignon/copenhagen-twin/blob/c230030b3e96ed1b1a2ed91b212666791552584b/js/post-processing.js)

Slop Singapore at `3b98b6765a658e7da241f11da569abb8b44d2822` uses seeded tree variants, leaf cards and distance-dependent LOD. Its weather system modulates lighting, haze and surface wetness. Two upstream weather tests passed. Our local tree generator and wetness control use original code, with no transferred city data. Poly Haven's four CC0 material samples are the externally sourced appearance assets. Their 12 maps have source dates, per-file hashes, attribution, physical extent and reproducible derivative preparation. [Singapore trees](https://github.com/zz85/slop-singapore/blob/3b98b6765a658e7da241f11da569abb8b44d2822/js/trees.js) · [Weather](https://github.com/zz85/slop-singapore/blob/3b98b6765a658e7da241f11da569abb8b44d2822/js/weather.js) · [Test log](evidence/upstream-tests.txt) · [Per-asset sources](../../../research/rd-v3/rendering/assets/sources.json)

## Acceptance status and next experiment

The synthetic raster, camera-identity, replayable-input, asset-rights and missing-asset controls passed on the stated inputs. The screenshot matrix makes the stylized block-house geometry and repeating lawn pattern visible. Site recognizability, realistic interactive quality, reference-grade residential alignment, physical mobile performance, long sessions and homeowner ease remain unverified. No blind participant submitted a rating (n = 0). The local randomized study accepts individual realism, recognizability and design-usefulness responses for six matched images. Each participant must opt in, and their answers remain local until they choose to export. The WS3 weighted score is withheld until hard gates and representative evidence support it. [Blind rating form](rate.html)

The next comparison should use one consented house with held-out front, side and deck measurements, realistic deck edges, surface-provenance flags and a licensed neutral reference photograph. Run the same camera grid on a physical phone and ask at least five consenting novice users to identify structures and complete edits. This determines whether the extra PBR maps improve decisions enough to justify their cost and when a basic material or mesh-only fallback needs to replace an inferred appearance.

## Reproduce

From the repository root with Node 24, npm, uv and local Google Chrome installed:

```sh
npm ci --prefix research/spatial-canvas/editor
uv run --script research/rd-v3/rendering/capture.py
uv run --script research/rd-v3/rendering/summarize.py
node research/rd-v3/rendering/verify.mjs
research/rd-v3/rendering/upstream.sh
```

The capture starts a local Vite development server on port 4274, blocks browser requests outside loopback and writes to the evidence directory. Use `--only timing`, `--only images` or `--only faults` to run one stage. The first two dependency installs and optional upstream test fetches use the network. The rendering run consumes the checked-in, licensed files without API calls. For interactive editing, use the WS1 v3 editor route.

## Cross-renderer follow-up

The matched PBR exports also ran in WebGPU raster, browser path tracing, Eevee and Cycles. A local same-seed model trial at four eye cameras exposed inconsistent facade openings and filtered one view. [Cross-renderer methods and images](../backend-comparison.md) · [Four-camera enhancement check](../evidence/multiview/README.md)
