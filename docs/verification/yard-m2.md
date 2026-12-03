# Yard Designer M2 verification (final)

Written by the M2 finishing session. Stop point: M3 was not started here. This describes what the
branches contain, not what the plan row asked for.

## PRs

| Task | PR | State | What is built |
| --- | --- | --- | --- |
| M2-00 prep | #191 | merged | test page, glob `npm test`, deps |
| M2-01 terrain + BVH raycast | #211 | merged | GPU terrain in Studio; HRDEM context skirt (M2-01b) not built |
| M2-02 MaterialRegistry | #199 | merged | stylized tier |
| M2-03 massing port | #219 | merged | imports only; trees stay `THREE.InstancedMesh` |
| M2-04 cameras (maths, rig) | #221 | merged | |
| M2-13 cameras in Studio | #293 | merged | Orbit, Plan, Walk wired, lazy rig |
| M2-05 sun | #215 | merged | NOAA reference, suncalc, fitted shadow, time bar |
| M2-06 post pipeline | #229 | merged | exact 2 px outline |
| M2-14 post in Studio | #305 | merged | GTAO and ink outline, lazy `post` chunk, falls back and says so |
| M2-07 TruthChip, labels | #225 | merged | chip model, component, label layer |
| M2-08 measure maths | #223 | merged | |
| M2-15 measure in Studio | #321 | **open** | two-click tool, sigma per end, TruthChip readout |
| M2-09 `serve --lan` | #217 | merged | |
| M2-10 HUD shell | #227 | merged | tokens, header, option tabs, verb rail |
| M2-11 / b / c / d / e | #231 #277 #282 #287 #290 | merged | section geometry, height exaggeration, diorama section faces, banded shading, ink pass |
| M2-17 fonts | #334 | **open** (stacked on #321) | Young Serif, Atkinson Hyperlegible, self-hosted woff2, manifest + licences |
| CI fixes | #331 #332 | merged | walk test waits for movement; realistic tests expect 1024 px placeholders |

## Measured

- First-frame JS set: **295,971 B gzip** against the 308,000 B budget (`tests/viewer/test_bundle_budget.py`).
  Lazy chunks (limit 200,000 B each): yard-hud 15,469 B, post 2,251 B, three split 47,982 B, camera rig about 11.7 kB, raycast about 15 kB.
  Fonts: 61,724 B in total, loaded on demand, not preloaded.
- Playwright on headless Chromium with software WebGL 2: terrain heights within 1.5 px of the CPU mirror,
  GPU outline equal to the CPU dilation, measure dots within 1.5 px of the clicks at 1x and 2x exaggeration,
  measured heights are true heights (never the drawn height), fonts load and match their sha256.

## Unknown, and why

- **First render time (3 s phone, 1.5 s laptop), orbit frame rate, input latency, memory:** unknown.
  Software GL, CI and emulators are not hardware, so nothing here is a pass.
  `scripts/measure_perf.py` has no Studio 3D first-render probe yet (the Studio canvas does not record a first-frame time). Not added.
- **WebGPU:** never run (headless Chromium has none). All render tests ran on WebGL 2.
- **Phone:** never opened on a phone.
- GTAO with the orthographic Plan camera has not been checked by eye.

## Not built

- **M2-16**: storybook look in Studio (section faces driven by `designHeightAt`, shared slab bottom, 1x/1.5x pick test). Not started.
- M2-01b context skirt; virtual stick and slope-aware orbit clamp (M2-04); M2-10 tablet sheet, phone pill row, keys, runtime copy check.
- Screenshots at desktop and 390x844 for `?renderer=webgpu` and `?renderer=webgl` were not produced.
- The owner's headed M1 run has not happened.

## M2-17 deviation

APP-01 on main already mounts the Yard app behind `?ui=yard` (`studio/main.ts` to `yard/app/mount.ts`), so M2-17 is fonts only.
The OFL notice is not emitted beside the built woff2 files (licence texts are in `assets/fonts/`).

## Owner decisions still open

1. Ink pass on the low tier (it builds the ink pre-pass).
2. Measure click versus place tool interplay is untested; a measurement is lost when the scene rebuilds.
3. Emit OFL notices next to built fonts?
4. Trees on `InstancedMesh2`: swap with the test rewritten, or keep `THREE.InstancedMesh`.
5. suncalc is up to 0.21 deg off NOAA near the September equinox (`SUN_SIGMA_DEG`): accept, or port NOAA.
6. Alberta clocks follow the runtime's tzdata (2026c has `America/Edmonton` on UTC-6).
7. Low-tier shadow map is 1024 (spec 2048); chip height decimals (UI 6.1 says 1, formatter gives 2); outline width and colour (UI 3).
8. M2-01b, M2-16 and the remaining M2-10 items: separate issues, not yet opened.

## Known flakes

Playwright tests that wait on camera glides or post frames are sensitive to machine load (the fonts test once hung under heavy load before it was rewritten to hash files in Python).

## Baseline

Downloads to disclose: the two font families (fontsource/jsDelivr, SIL OFL) and the WhiteboxTools binary during setup.
