# Yard Designer M0-05 bake-off

Status: **prepared, not run on devices.** Every hardware verdict below is `unknown` until the
owner runs the page on real devices. Nothing here is a pass. CI and emulators cannot record one:
software WebGL, headless browsers and emulated phones are `unknown` by the harness's own rule
(`docs/PERFORMANCE_RUNBOOK.md`).

## What runs

`viewer/bakeoff.html` draws the same scene on every device: a 512 x 512 terrain (a synthetic
20 % slope with a swell; **it stands in for the owner's lot, which the plan asks for. The owner
needs to say whether that is acceptable or whether the real lot's terrain should be loaded**), house massing, 200 plants (10 species,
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
   WebGPURenderer on both of its backends. It does not measure the classic `WebGLRenderer`, so the
   "WebGL" rows are WebGPURenderer's WebGL 2 path. A classic run is possible (`GTAOPass` exists
   for it) but needs the TSL grass ported to a classic material. **The owner needs to decide**
   whether the WebGPURenderer-on-WebGL2 comparison is enough, or whether to build a classic variant.
   Memory: the page records the JS heap (`performance.memory`, Chrome only, so absent on iPhones)
   and three's own resource counts. It cannot read GPU memory, so the 10 % memory test cannot be
   run from this page alone.
2. **Initial budget.** Lock the 300 kB provisional budget at measured + 10 %. Two figures exist
   (ADR 0029, "M0-04 renderer wiring"): the initial set (101.4 kB gzip) and everything the first
   3D frame needs (about 278 kB gzip). Pick which one the budget covers.
3. **Tier numbers.** `viewer/src/yard/render/tiers.ts` holds provisional tier settings. Fit them
   to these results.

## Measured in CI-like conditions (not a verdict)

A one-off headless Chromium run on a laptop with software WebGL (SwiftShader) in a 900 x 600
window drew about 0.6 fps. That is why such a host is `unknown`: it says nothing about real GPUs. The scene and
the scene checks are the only things this run shows: 42 draw calls and 1.19 million triangles
per frame, 8 textures, 15 geometries.
