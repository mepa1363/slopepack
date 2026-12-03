# Performance runbook (T12)

This runbook tells you how to measure slopepack on real hardware. It covers the
laptop run (automated) and the phone run (manual). The budgets come from
`docs/SPEC.md` section 8 and `docs/STUDIO_V0.md` section 12.

The rule that matters most: a budget is `pass` or `fail` only when it was
measured on real hardware. On CI, in an emulated phone, or with software
WebGL, the harness reports `unknown` and says why. It never invents a pass.

## Budgets

| Budget | Without scan | With scan | Depends on hardware |
| --- | --- | --- | --- |
| `slopepack run` time | 2 min or less | 10 min or less | yes |
| Pack size | 2 MB or less | 15 MB or less | no |
| First render, laptop / phone | 2 s / 3 s or less | 3 s / 5 s or less | yes |
| Orbit, laptop / phone | 60 / 30 fps or more | 60 / 30 fps or more | yes |
| p95 input-to-next-frame latency (orbit, pan, Studio plan drawing) | 100 ms or less (proposed) | same | yes |

"2 MB" and "15 MB" mean 2,000,000 and 15,000,000 bytes (the same as the package step).
Orbit FPS passes at 0.95 x the target (57 of 60, 28.5 of 30) so a 60 Hz panel is not a
false fail; see `docs/adr/0019-perf-budget-tolerance.md`.

The latency budget is a proposal. `STUDIO_V0.md` asks for a documented budget
before certification, and nobody has approved one yet. Every latency verdict
carries `provisional: true`. The console marks a provisional verdict with a star
(`PASS*`). A provisional verdict is not certified: do not cite it as a pass in
`STUDIO_V0_REPORT.md`. Change `PROPOSED_LATENCY_P95_MS` in
`scripts/measure_perf.py` once you decide.

## What the harness measures

`scripts/measure_perf.py` uses only the standard library and the packages the
project already has.

- Pipeline time per step: `clip`, `derive`, `check` (only when the lot has
  `options.gpkg`) and `package`. It runs each twice on a private scratch copy
  of the lot. The first run is cold (no `project.lock`, no outputs). The second
  is warm and must be skipped by the `project.lock` logic. Your lot, its
  `project.lock` and its `pack/` are not touched.
- `resolve`, `dem` and `fuse` are not timed. They need the network or a scan.
  The total is therefore a lower bound. It can show a `fail`, never a `pass`.
- Pack size: every file in the scratch `pack/` folder, in bytes. The profile is
  `with_scan` when the pack has a scan mesh or `alignment_scan`. A size under the limit
  is `unknown`, not `pass`, when a part is missing: `--no-pdf`, no `index.html`, or a lot
  with scan inputs (`fuse`) that this harness does not package. A size over the limit
  is always `fail`. The harness refuses to run if the viewer is not built.
- First render of the built `pack/index.html`: `performance.now()` when the
  viewer draws its first frame (`window.__slopepack.firstRenderMs`). It loads
  the page twice. The first load is the cold browser, the reload is warm.
- Sustained orbit FPS: frames the viewer actually drew (a `requestAnimationFrame`
  tick with a WebGL `clear()`) while the harness drags the mouse in a circle for
  `--orbit-seconds` (default 10). If fewer than 90 percent of the ticks drew a
  frame, the result is `unknown` (input could not keep up with the display).
- p95 input-to-next-painted-frame latency: from the pointer event time stamp to
  the second `requestAnimationFrame` after it. This is a close proxy. The browser
  gives no exact time for when a frame reaches the screen. It is measured for
  3D orbit, Plan pan, and Studio plan drawing. The Studio samples are 30 point
  clicks plus 10 rounds of "Draw section" (the button click and two plan clicks), so they
  include those button clicks. They stop at the next painted frame and do not include
  the server round trip (the section result arrives later).
- Host, browser and WebGL renderer, the dataset id (the first 12 characters of the
  SHA-256 of the lot folder name, never the name, the address or a path), the
  timestamp, and a verdict per budget. Error text is redacted: paths, the address and
  pydantic input values are removed. Keep your own note of which hash is which lot.

## Run it on a laptop

Use a real laptop that is plugged in, with the lid open, no other heavy apps,
and a normal screen. Close other browser windows.

```
npm run build --prefix viewer          # once, and after viewer changes
uv run python scripts/measure_perf.py \
  --lot lots/<lot> \
  --out lots/<lot>/work/perf/laptop-$(date +%Y%m%dT%H%M%S).json \
  --headed
```

Use `--headed`. A headless browser is always a blocker: every render budget is
`unknown` without it. Headless Chromium can also fall back to software WebGL
(SwiftShader). Look at `browser.webgl_renderer` in the JSON: it should name your GPU.

Useful options:

- `--orbit-seconds N` shorter run for a quick check (the budget run uses 10).
- `--no-pdf` skips the one-page PDF in the pipeline. Do not use it for a budget
  run: the PDF is part of the pack size and the run time.
- `--skip-studio` skips the Studio measurement. Studio must be built.

### Cold and warm

Record both and keep them apart.

- Pipeline cold: the first run in the report (`pipeline.cold`). No
  `project.lock`, no outputs. The operating system file cache is not cleared
  by the harness. For a harder cold run, restart the laptop and run once.
- Pipeline warm: the second run (`pipeline.warm`). Every step should say
  `skipped: true`. If one does not, that step does not honour `project.lock`
  and that is a bug to report.
- First render: `first_render_ms_cold` is the first page load. The
  `first_render_ms_warm` value is a reload with the browser cache filled.
  The budget uses the cold value.

Run the harness three times and keep all three files. Report the worst, not
the best.

### Read the result

`budgets[].status` is `pass`, `fail` or `unknown`. For `unknown`, read
`reason`. Common reasons:

- `CI environment`: `CI` or `GITHUB_ACTIONS` is set.
- `headless browser`: you did not use `--headed`.
- `software WebGL renderer`: no GPU was used.
- `size is only a lower bound`: a pack part is missing (see Pack size).
- `the viewer drew N of M counted frames`: the orbit drag did not drive rendering.
- `emulated phone`: you used `--phone-emulation`.
- `network steps (resolve, dem) are not timed`: the run time is a lower bound.
- `not measured`: that part did not run. `render.reason` says why.

For a certification report, `unknown` is not a pass. Fix the cause or record
the budget as BLOCKED.

## Phone run (manual)

The harness cannot drive a real phone. `--phone-emulation` runs a desktop
Chromium with a phone viewport. Use it only to check the harness itself.
Every phone budget it reports is `unknown`.

For a real phone, measure by hand on a recent phone (the budget says "recent
phone"). Write down the model, OS and browser version.

### Safe procedure

The pack holds a real address. Keep it on your own devices.

1. Build the pack on the laptop. Use a lot you may share with yourself. Do not
   upload the pack to a cloud drive, chat app or public link.
2. Copy `lots/<lot>/pack/index.html` to the phone with AirDrop or a USB cable.
   The file is self-contained. Do not copy the `lots/` folder or any scan.
3. Charge the phone above 50 percent. Turn off low-power mode and
   battery saver. Close other apps. Let the phone cool for a few minutes after
   a charge or a heavy task. Use the same brightness each time.
4. Open the file in the phone's browser. Force-quit the browser first for the
   cold run. Open the file again for the warm run.
5. Delete `index.html` from the phone when you finish, and empty "Recently
   deleted".

### What to measure

Use a remote inspector on a cable. Safari on iPhone: enable Web Inspector, then
Develop menu on a Mac. Chrome on Android: `chrome://inspect` on the laptop.
Type into the console (these only read and run timers):

```js
window.__slopepack.firstRenderMs            // first render, ms since navigation
window.__slopepack.benchmark(60)            // mean ms per forced render
```

For orbit FPS, start this, then orbit with one finger for 10 seconds, without
stopping:

```js
(() => { const t = []; let on = true;
  const f = (n) => { t.push(n); if (on) requestAnimationFrame(f); };
  requestAnimationFrame(f);
  setTimeout(() => { on = false;
    const d = t.slice(1).map((v, i) => v - t[i]);
    console.log('fps', (d.length / (d.reduce((a, b) => a + b) / 1000)).toFixed(1),
      'p95 frame ms', d.sort((a, b) => a - b)[Math.ceil(0.95 * d.length) - 1].toFixed(1));
  }, 10000); })();
```

Do the same for pan (Plan tab). Repeat three times.

### What to record

Put these in `lots/<lot>/work/perf/phone-<date>.md` (gitignored):

- Dataset id (the lot folder name, in your own notes), pack profile (with or without scan), pack
  size in bytes.
- Phone model, OS version, browser and version, power and thermal state, battery
  level, cold or warm.
- First render (ms) for three cold runs and three warm runs.
- Orbit and pan FPS and p95 frame time for three runs.
- Anything you felt: stutter, a blank screen, a reload by the browser.

Compare by hand with the budgets above (30 fps orbit, 3 s or 5 s first render).
Report the worst of three runs.

## The Yard Designer bake-off page

`scripts/measure_perf.py --page bakeoff --renderer webgpu|webgl` runs `viewer/bakeoff.html` in a
local Chromium and writes a report; `--serve [--lan] --device phone --real-device` serves the page
to other devices and writes each posted result. The same host rules apply as for a lot run: a
headless browser, software WebGL, CI, or a page that asked for WebGPU and fell back, is `unknown`.
The commands, the device list and the results table are in
[verification/yard-bakeoff.md](verification/yard-bakeoff.md).

`--grass yard` draws the real near-field grass (medium tier cap, 50,000 blades over an all-lawn disk) in
place of the synthetic patch; a page that did not report it is refused. `--device phone` uses the 8 m
grass radius, a laptop 15 m. `--device phone` is accepted only with `--serve`; `--blades` overrides the 50,000 cap.

## Reading tier and pixel ratio (Studio 3D)

Open Studio with `?debug=perf` (any build). The line at the corner reads `tier <low|medium|high> · dpr <n> · <backend>`.
The canvas carries the same values as `data-tier`, `data-dpr` and `data-backend` (plus `data-look` and `data-camera`).

- **Tier** is `low` when `navigator.deviceMemory` is under 4 GB, otherwise `medium`. The start-up
  micro-benchmark that could raise it to `high` or lower it to `low` is not wired (`microBenchMs` is
  undefined), so `high` never appears yet. The tier numbers (shadow map 1024, 2048, 4096; grass caps 10,000,
  50,000, 300,000 (grass is drawn only by the bake-off `--grass yard` so far, not by Studio); terrain cells 128, 256, 512) are provisional until phones are measured.
- **DPR** starts at `min(devicePixelRatio, max)`, with max 2 on a laptop and 1.75 on a phone, minimum 1, in
  steps of 0.25. It steps down after 30 frames averaging slower than 30 fps, and up after 120 frames
  averaging under 20 ms. After a step up is undone by a step down, stepping up is blocked for 10 s, doubling on each repeat up to 300 s. DPR never rises above its starting value. "Phone" means a coarse pointer and a short side under 600 CSS px, so a tablet gets the laptop range. A run whose DPR moved is not a fixed-resolution run: report the DPR beside the fps.
- **Backend** is `webgpu` or `webgl2`. `?renderer=webgl` forces the WebGL 2 backend. If you asked for WebGPU
  and read `webgl2`, the browser had no usable adapter: the run is a WebGL 2 run.

## Yard Designer pages and budgets

- Studio's first-3D-frame set is budgeted at 308,000 B gzip and each lazy chunk at 200,000 B
  (`viewer/bundle-budget.json`, `tests/viewer/test_bundle_budget.py -s` prints the measured sizes).
- The splat reality view is a separate page (`viewer/reality.html`, `npm run build:reality`) with its own
  budget (page 150,000 B, Spark chunk 1,050,000 B). It is not part of any Studio run. Nothing on it has
  been timed on a device: frame time, memory and load time are `unknown`.
- The bake-off and the pixel-test pages are not products: do not quote their fps as a Studio number.

## Frame-time tools: `?debug=perf` (development builds only)

stats-gl (frame time, CPU and GPU panels) and the three.js Inspector load only in a development
build, never in production (ADR 0029, checked by `tests/viewer/test_no_dev_tools_in_production.py`).
In a production build `?debug=perf` shows only the tier, pixel ratio and backend line.

- `npm run dev` in `viewer/` loads them, but the dev server is unbundled, so use it to look, not to time.
- For realistic numbers build a perf build: `NODE_ENV=development npx vite build --mode development --config vite.studio.config.ts`.
- The Inspector instruments every render and adds CPU cost that stats-gl then reports. The GPU panel
  only fills because the Inspector resolves the timestamps; if the two are ever split, the loop must
  call `renderer.resolveTimestampsAsync` itself.
- After a context restore stats-gl is re-attached, but the Inspector is not: reload the page.

## Where results go

Reports go under `lots/<lot>/work/perf/`. That folder is inside `lots/`,
which is gitignored, and `.gitignore` also ignores any `work/perf/` folder
elsewhere. Do not commit a report. Reports hold your host details and the lot
folder hash. They never hold the address, a path or any scan data.

For the certification report (`docs/verification/STUDIO_V0_REPORT.md`), copy
only the numbers and the `unknown` reasons you want to show, and name the
hardware.
