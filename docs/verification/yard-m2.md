# Yard Designer M2 verification

Written by the M2 session. Stop point: M3 was not started by this session. Everything below is
what the branches actually contain, not what the plan row asked for.

## PRs

| Task | PR | State when written | Built |
| --- | --- | --- | --- |
| M2-00 prep (test page, glob `npm test`, deps) | #191 | merged | yes |
| M2-02 MaterialRegistry (stylized) | #199 | merged | yes |
| M2-01 terrain grid + height texture + BVH raycast | #211 | merged | yes, Studio terrain on the GPU path; HRDEM context skirt not built (M2-01b) |
| M2-12 copy, formatters, badges | #213 | merged | yes |
| M2-03 massing port | #219 | merged | moved, imports only; trees stay `THREE.InstancedMesh` (see below) |
| M2-04 cameras | #221 | merged | maths and rig, driven in a browser; not wired into Studio |
| M2-09 `serve --lan` | #217 | merged | yes |
| M2-05 sun | #215 | open | yes (NOAA reference, suncalc, fitted shadow, time bar) |
| M2-08 measure | #223 | open | maths only; no two-click tool |
| M2-07 TruthChip, labels | #225 | open | chip model + Solid component; label layer untested and unwired |
| M2-10 HUD shell | #227 | open | tokens, header/option tabs, verb rail; **no fonts** |
| M2-06 post | #229 | open | pipeline + exact 2 px outline; unwired |
| M2-11 storybook | #231 | open | **partial**: section geometry, wobble, exaggeration maths |

## Measured

- Studio first-3D-frame set: **281,868 B gzip** against the 308,000 B budget (M0 baseline 279,756 B).
  Lazy chunk: `raycast` 15,060 B (limit 200,000 B each). Measured with `tests/viewer/test_bundle_budget.py` on `main`.
- Pixel tests on headless Chromium with software GL (WebGL 2): terrain heights within 1.5 px of the CPU mirror
  (both caps), shadow offsets, GPU outline equal to the CPU dilation pixel for pixel, dig/fill ID counts within 1 %.

## Unknown, and why

- **First render time, frame rate, memory on any device:** unknown. CI, an emulator and headless
  software GL are not hardware; nothing here is recorded as a pass. The owner's M1 laptop (headed)
  can give a real number with `scripts/measure_perf.py`.
- **WebGPU backend:** never run (headless Chromium has none). Every render test ran on WebGL 2.
- **Phone:** the packaged viewer served over the LAN was never opened on a phone.
- GTAO and SMAA output are not asserted; SMAA is not exercised.

## What was not built (do not read the PR list as "M2 done")

- M2-01b context skirt; M2-04 wiring, virtual stick, slope-aware orbit clamp; M2-06 wiring and a depth-tested mask;
  M2-07 wiring and label tests; M2-08 pick tool; M2-10 fonts, tablet sheet, phone pill row, keys, doc wiring,
  runtime copy check, screenshots; M2-11 shading, ink pass, section meshes, hatches, exaggeration in the scene.
- No Studio end-to-end test clicks the 3D canvas or drives the time bar.
- Screenshots at desktop and 390×844 for `?renderer=webgpu` and `?renderer=webgl` were not produced
  for these PRs (nothing new is mounted in Studio yet).

## Owner decisions

1. **D16** (ADR 0029): camera-controls and three-mesh-bvh load lazily although spec §10 says initial. Needed before wiring M2-04.
2. **Fonts:** OK to download Young Serif and Atkinson Hyperlegible (OFL, fontsource/jsDelivr, OFL.txt from google/fonts, sha256 in the manifest)?
3. **Trees on `InstancedMesh2`** (M2-03): its `count`/`instanceMatrix` differ, so the plan's "tests pass with imports only" cannot hold. Swap with the test rewritten, or keep `THREE.InstancedMesh`.
4. **suncalc vs NOAA** (M2-05): up to 0.21° off NOAA near the September equinox; recorded as `SUN_SIGMA_DEG`. Accept, or port NOAA to TS.
5. **Alberta clocks:** tzdata 2026c has `America/Edmonton` on permanent UTC-6; older runtimes show UTC-7. The time bar follows the runtime's tzdata.
6. Low-tier shadow map is 1024 (spec says 2048); chip height decimals (UI §6.1 says 1, formatter gives 2); outline width in CSS px vs device px and gold vs ink (UI §3).
7. Packaged viewer on the yard renderer (D9, M2-09b) and `--tls` for `serve --lan`.
8. M2-01b skirt, M2-11 completion and the wiring PRs: separate issues, not yet opened.

## Baseline

`origin/main` CI was green on the merge runs I checked; the strict suite was green apart from artefacts I caused
(switching branches during a run). One download to disclose: the WhiteboxTools binary and its package fetch from whiteboxgeo.com
during setup.
