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

The latency budget is a proposal. `STUDIO_V0.md` asks for a documented budget
before certification, and nobody has approved one yet. Every latency verdict
carries `provisional: true`. Change `PROPOSED_LATENCY_P95_MS` in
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
  `with_scan` when the pack has a scan mesh or `alignment_scan`.
- First render of the built `pack/index.html`: `performance.now()` when the
  viewer draws its first frame (`window.__slopepack.firstRenderMs`). It loads
  the page twice. The first load is the cold browser, the reload is warm.
- Sustained orbit FPS: `requestAnimationFrame` frame count while the harness
  drags the mouse in a circle for `--orbit-seconds` (default 10).
- p95 input-to-next-painted-frame latency: from the pointer event time stamp to
  the second `requestAnimationFrame` after it. This is a close proxy. The browser
  gives no exact time for when a frame reaches the screen. It is measured for
  3D orbit, Plan pan, and Studio plan drawing (point clicks and section
  drawing).
- Host, browser and WebGL renderer, the dataset id (the lot folder name only,
  never the address or a path), the timestamp, and a verdict per budget.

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

Use `--headed`. Headless Chromium on some machines falls back to software
WebGL (SwiftShader). The harness then reports `unknown` for every render
budget. Look at `browser.webgl_renderer` in the JSON: it should name your GPU.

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
- `software WebGL renderer`: no GPU was used.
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

- Dataset id (the lot folder name), pack profile (with or without scan), pack
  size in bytes.
- Phone model, OS version, browser and version, power and thermal state, battery
  level, cold or warm.
- First render (ms) for three cold runs and three warm runs.
- Orbit and pan FPS and p95 frame time for three runs.
- Anything you felt: stutter, a blank screen, a reload by the browser.

Compare by hand with the budgets above (30 fps orbit, 3 s or 5 s first render).
Report the worst of three runs.

## Where results go

Reports go under `lots/<lot>/work/perf/`. That folder is inside `lots/`,
which is gitignored, and `.gitignore` also ignores any `work/perf/` folder
elsewhere. Do not commit a report. Reports hold your host details and the lot
folder name. They never hold the address, a path or any scan data.

For the certification report (`docs/verification/STUDIO_V0_REPORT.md`), copy
only the numbers and the `unknown` reasons you want to show, and name the
hardware.
