# Yard Designer M0-05 bake-off

Status: **laptop run done, phones not run.** The laptop rows below were measured on a real GPU.
Every phone row is `unknown` until the owner runs the page on the phones. CI and emulators cannot
record a verdict: software WebGL, headless browsers and emulated phones are `unknown` by the
harness's own rule (`docs/PERFORMANCE_RUNBOOK.md`).

## What runs

`viewer/bakeoff.html` draws the same scene on every device: a 512 x 512 terrain (a synthetic
20 % slope with a swell; it stands in for the owner's lot, decision D6 in ADR 0029), house massing, 200 plants (10 species,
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
iOS 26). The page must run in a *secure context* or the browser hides WebGPU and the webgpu run
falls back to WebGL 2 (read as `unknown`). Plain `http://<laptop-ip>` is not secure; localhost and
https are.

- **Android:** plug the phone in with USB debugging, run `adb reverse tcp:8765 tcp:8765`, serve
  without `--lan`, and open the printed `127.0.0.1` URLs in Chrome on the phone.
- **iPhone:** serve over https. Make a certificate the phone trusts (for example `mkcert` with its
  root certificate installed on the iPhone), then pass `--cert` and `--key`. A tunnel such as
  `tailscale serve` also gives https.

```bash
uv run python scripts/measure_perf.py --page bakeoff --serve --lan --device phone --real-device --cert cert.pem --key key.pem --out work/bakeoff/phones
```

The command prints one URL per backend, each with a random token for this session; results sent
without the token are refused. Open each URL on the phone, with nothing else running and the
screen kept on, and do **three runs of each** (the runbook reports the worst of three). Each
posted result becomes a JSON file in `work/bakeoff/phones`.

`--real-device` is the owner's statement that the phone in hand is a physical device. Without it
every phone result is `unknown`. The report also refuses to treat a run as a phone unless the page
looks like one (a mobile user agent or touch points, and not an automated browser). The result card
shows the JSON in a text box; a result that was only copied by hand has no verdict, because the
harness takes results only from the page's own post.

## Results

**Laptop: run on 2026-12-02**, Apple M1, headed Chromium 159 on the real GPU (Metal), at 1200 x 800,
pixel ratio 1, the page in a secure context (127.0.0.1). The harness's host rules gave a verdict.

At the default scene (50k blades) both backends sit on the 60 Hz display's frame cap, so frame
time cannot separate them. `--blades N` adds grass load until they separate:

| Blades | Backend asked | Backend used | fps | p50 ms | p95 ms | Runs |
| --- | --- | --- | --- | --- | --- | --- |
| 50,000 | webgpu | webgpu | 59.99 | 16.7 | 17.3 | 1 |
| 50,000 | webgl | webgl2 | 60.00 | 16.7 | 17.3 | 1 |
| 500,000 | webgpu | webgpu | 45.68 | 16.8 | 33.8 | 1 |
| 500,000 | webgl | webgl2 | 33.68 | 33.3 | 34.2 | 1 |
| 1,000,000 | webgpu | webgpu | 29.75 (27.57 to 30.13) | 50.0 | 50.0 | 3, median |
| 1,000,000 | webgl | webgl2 | 27.74 (26.11 to 27.88) | 50.0 | 50.0 | 3, median |
| 2,000,000 | webgpu | webgpu | 14.75 | 66.6 | 84.2 | 1 |
| 2,000,000 | webgl | webgl2 | 15.63 | 66.6 | 83.3 | 1 |

Read: WebGPU was equal or faster up to 1 million blades (about 7 % at 1 million, 36 % at 500k).
At 2 million the single runs differ by 6 % the other way with equal p50, which is inside the
run-to-run spread seen at 1 million, so it is not a finding. Draw calls (42) and triangles
(1.19 million at the default scene) are identical on both. JS heap: 83 to 108 MB (WebGPU) against
87 to 88 MB (WebGL 2) at 1 million blades. The GPU memory estimate is the same on both backends
by construction (D7), so it does not separate them.

**Laptop with the real Yard Designer grass (M5-04), 2026-12-02**, same Apple M1, headed Chromium on the real
GPU, 1200 x 800, pixel ratio 1: `--grass yard` draws `grass.ts` with the medium tier's cap (50,000 blades over
an all-lawn disk of 15 m, the worst case for load) in place of the synthetic patch:

```bash
uv run python scripts/measure_perf.py --page bakeoff --renderer webgpu --headed --grass yard --out work/bakeoff/laptop-yard-webgpu.json
uv run python scripts/measure_perf.py --page bakeoff --renderer webgl --headed --grass yard --out work/bakeoff/laptop-yard-webgl.json
```

For a phone add `--device phone` to the `--serve` command: the URLs then carry `&grass=yard&r=8` (the phone radius, 8 m, about 250 blades per m2 at the cap). A run whose page did not report `scene.grass = yard` (an old build) is refused. The row below is indicative only: one run per backend, load average about 12, pixel ratio 1, both at the 60 Hz cap.

| Blades | Backend asked | Backend used | fps | p50 ms | p95 ms | Runs |
| --- | --- | --- | --- | --- | --- | --- |
| 50,000 (yard grass) | webgpu | webgpu | 60.00 | 16.7 | 17.8 | 1 |
| 50,000 (yard grass) | webgl | webgl2 | 60.00 | 16.7 | 18.6 | 1 |

One run each, after moving the grass disk clear of the house; the machine was still loaded by other sessions (load average about 12).
Draw calls (42) and triangles (1,193,026) equal the synthetic patch. The harness gave `pass` for `orbit_fps` on both.

**Phones: not run.** These rows are the owner's, and the ADR rule ("on any test phone") needs them.

| Device | Backend asked | Backend used | fps | p95 frame ms | Draw calls | Heap MB | GPU | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| iPhone, iOS 26 | webgpu | | | | | | | unknown |
| iPhone, iOS 26 | webgl | | | | | | | unknown |
| Android 13, mid-range | webgpu | | | | | | | unknown |
| Android 13, mid-range | webgl | | | | | | | unknown |
| iPhone, pre-iOS 26 | webgl (WebGPU absent) | | | | | | | unknown |

On a phone, add `--blades` only if the default scene sits on the frame cap (60 fps for both):
the default scene is the one the budgets are written against, the extra load only separates
backends.

## Decisions this feeds (ADR 0029)

Decided on the owner's behalf on 2026-12-02 (ADR 0029, D5 to D9): the comparator is
WebGPURenderer's own WebGL 2 backend; the terrain stays synthetic; GPU memory is an estimate; the
initial budget is locked at 308,000 B gzip on the first-3D-frame set; only Studio's scene moved.
**Still open:** the backend default. The laptop shows no evidence against WebGPU; the rule is
"on any test phone", so the phone rows decide. Tier numbers in `tiers.ts` stay provisional until
those rows are in.

## Measured in CI-like conditions (not a verdict)

A one-off headless Chromium run on a laptop with software WebGL (SwiftShader) in a 900 x 600
window drew about 0.6 fps. That is why such a host is `unknown`: it says nothing about real GPUs. The scene and
the scene checks are the only things this run shows: 42 draw calls and 1.19 million triangles
per frame, 8 textures, 15 geometries.
