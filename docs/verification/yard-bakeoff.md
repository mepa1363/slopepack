# Yard Designer M0-05 bake-off

Status: **prepared, not run on devices.** Every hardware verdict below is `unknown` until the
owner runs the page on real devices. Nothing here is a pass. CI and emulators cannot record one:
software WebGL, headless browsers and emulated phones are `unknown` by the harness's own rule
(`docs/PERFORMANCE_RUNBOOK.md`).

## What runs

`viewer/bakeoff.html` draws the same scene on every device: a 512 x 512 terrain (a synthetic
20 % slope with a swell, standing in for the owner's lot), house massing, 200 plants (10 species,
10 instanced meshes), a 50k-blade TSL grass patch, one 2048 shadow map and GTAO. It orbits for
`seconds` (default 10) and records every frame interval, draw calls, triangles, memory counts and
the GPU name. Through `createRenderer` it asks for `?renderer=webgpu` (automatic: WebGPU, falling
back to WebGL 2) or `?renderer=webgl` (WebGPURenderer forced onto its WebGL 2 backend).

## What the owner runs

Build once: `cd viewer && npm run build`.

**Laptop** (a real display, not headless):

```bash
uv run python scripts/measure_perf.py --page bakeoff --renderer webgpu --headed --out work/bakeoff/laptop-webgpu.json
uv run python scripts/measure_perf.py --page bakeoff --renderer webgl --headed --out work/bakeoff/laptop-webgl.json
```

**Phones** (iPhone on iOS 26, a mid-range Android 13, and one iPhone that cannot update to
iOS 26). Serve the page on the local network, then open each printed URL on the phone, one run
each, with nothing else running on the phone and the screen kept on:

```bash
uv run python scripts/measure_perf.py --page bakeoff --serve --lan --device phone --real-device --out work/bakeoff/phones
```

`--real-device` is the owner's statement that a physical phone is running the page. Without it
every phone result is `unknown`. Each posted result becomes a JSON file in `work/bakeoff/phones`.
The page also shows the JSON with a Copy button, in case the network blocks the post.

## Results (fill in from the JSON files)

| Device | Backend asked | Backend used | fps | p95 frame ms | Draw calls | Heap MB | GPU | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Laptop | webgpu | | | | | | | unknown |
| Laptop | webgl | | | | | | | unknown |
| iPhone, iOS 26 | webgpu | | | | | | | unknown |
| iPhone, iOS 26 | webgl | | | | | | | unknown |
| Android 13, mid-range | webgpu | | | | | | | unknown |
| Android 13, mid-range | webgl | | | | | | | unknown |
| iPhone, pre-iOS 26 | webgl (WebGPU absent) | | | | | | | unknown |

## Decisions this feeds (ADR 0029)

1. **Backend default.** Decision 2 says WebGPU stays the default unless it is more than 10 %
   worse than `WebGLRenderer` on frame time or memory on any test phone. The page measures
   WebGPURenderer on both of its backends. It does not measure the classic `WebGLRenderer`
   (which cannot draw the TSL grass or GTAO), so the "WebGL" rows are WebGPURenderer's WebGL 2
   path. **The owner needs to decide** whether that comparison is enough, or whether a reduced
   classic scene should be added to measure the old renderer directly.
2. **Initial budget.** Lock the 300 kB provisional budget at measured + 10 %. Two figures exist
   (ADR 0029, "M0-04 renderer wiring"): the initial set (101.4 kB gzip) and everything the first
   3D frame needs (about 278 kB gzip). Pick which one the budget covers.
3. **Tier numbers.** `viewer/src/yard/render/tiers.ts` holds provisional tier settings. Fit them
   to these results.

## Measured in CI-like conditions (not a verdict)

Headless Chromium on a laptop with software WebGL (SwiftShader) ran the page: about 0.6 fps at
900 x 600. That is why such a host is `unknown`: it says nothing about real GPUs. The scene and
the scene checks are the only things this run shows: 42 draw calls and 1.19 million triangles
per frame, 8 textures, 15 geometries.
