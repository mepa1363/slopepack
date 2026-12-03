# M8-02: splat "reality view" spike (finding)

Status: spike, partly built. Spark itself is **not installed** in this branch (see "What did not work").
Everything that does not need Spark is built and tested. No real splat, scan or survey exists in this
repository, so every accuracy figure below comes from synthetic data and is labelled so.

## Question

Can a Gaussian splat of the lot be drawn as a read-only backdrop behind the design, aligned to the pack
origin, in a view separate from the WebGPU Studio scene, without ever touching terrain or the design?

## What was built

| Piece | File | Tested by |
| --- | --- | --- |
| 4-parameter control-point fit (x, y, z, heading; no scale, no tilt) with RMS, sigma and degrees of freedom | `viewer/src/yard/reality/align.ts` | `viewer/tests/yard/reality-align.test.ts` |
| Frames: Y-up to Z-up, float64 placement then float32 | `frame.ts` | `reality-frame.test.ts` |
| Read-only session `{ align, show, hide, close }`, no dispatch | `session.ts` | `reality-session.test.ts` (frozen doc, same sha256 before and after) |
| Backend lookup that never imports Spark statically | `loader.ts` | `reality-loader.test.ts` |
| Separate WebGL-only page (`three`, never `three/webgpu`) | `view.ts`, `viewer/reality.html`, `viewer/vite.reality.config.ts` | build, `tests/viewer/test_yard_reality.py` |
| Python/TS convention parity | `tests/fixtures/yard/reality_align.json` | `test_yard_reality.py` (`scan_fit.Pose.forward` reproduces the surveyed points to 1e-9) |

## Alignment accuracy (synthetic, exact answer)

Four surveyed points (EPSG:2955 / CGVD2013, survey sigma 0.02 m) and a splat generated from them with a
known pose (x 12.5, y 9.75, z 1.2, heading 30°) and vertical offsets of ±0.01 m:

- pose recovered to within 1e-9 (m and degrees); the implied horizontal scale is 1 (a diagnostic, never fitted);
- residuals: zero horizontally, exactly the ±0.01 m offsets vertically;
- **RMS 0.0100 m, sigma0 0.00707 m (pooled, 8 degrees of freedom = 3 × 4 − 4), vertical sigma 0.01155 m** (z residuals only, n − 1); the survey sigma (0.02 m) is recorded beside them, not added to them;
- a copy of the splat scaled by 0.8 is refused (`unknown`, "not metric"), and so is a 2 % scale error that the 0.10 m RMS gate alone would miss (limit 1 %); it is never rescaled. Tilt is not checked: the splat must already be gravity-aligned;
- control points that still carry absolute coordinates (translation over 10 km) and points with a missing or non-numeric coordinate are refused;
- four points that sit within 1 m of each other are refused (`unknown`, heading not observable).

These figures show the arithmetic is right. They say **nothing** about how well a real splat of the lot
aligns: that needs a real splat, four surveyed points and the same points picked in the splat. The
Gate for the owner's lot is **`unknown`**.

The fit is closed form and uses the same rotation convention as `slopepack.scan_fit.Pose`
(right-handed yaw, then translation), so a LiDAR-registered splat and a scan share one frame (ADR 0012).
A splat from photos alone has no metric scale; ADR 0027 keeps it out of any measured layer, and this fit
fails its RMS gate by design rather than adding a free scale.

## Float32 centres

A float32 holds about 0.5 m at an absolute northing near 5.66 million m (`Math.fround(5659000.1234)` is
off by 0.12 m, asserted in the frame test). Centres are therefore placed in float64 and made relative to
the pack origin first: a point 200 m from the origin keeps better than 1 mm. Spark's `ExtSplats` keeps
centres as float32 (its type declarations list `extArrays: [Uint32Array, Uint32Array]` and
`SplatMesh({ extSplats })`), unlike the default packed encoding, whose float16 centres quantise at about
6 cm 100 m from the splat's own origin (my arithmetic, not a Spark measurement). The alignment is applied
as the mesh transform (translation and heading, one placement path), so the splat's own centres stay small.

## Sizes

- Spark 2.4.0, MIT licence, peer `three >=0.180.0`, no runtime dependencies.
- Registry unpacked size 17,189,886 B.
- `dist/spark.module.min.js`: 2,852,378 B raw, **981,097 B gzip** (scratch install outside the repo). A
  tree-shaken chunk will be smaller; how much is unknown until it is installed and built.
- Without Spark, the reality page builds to one chunk of 532 kB raw, **132 kB gzip** (three's core).
- The 200,000 B lazy budget cannot hold Spark. The view is its own page, so Studio's budgets are untouched.
  ADR 0029 D17 records this and waits for the owner.

## What worked

- The read-only boundary is structural: the session has no write path and the backend never receives the
  document or terrain. The frozen-document and unchanged-hash test is a regression guard (the session does not
  read them today, so it cannot fail now); a Python test fails if the reality module imports an op, engine,
  kernel or WebGPU module.
- Keeping Spark behind `SplatBackend` and a glob lookup: the page builds and says `unknown` ("Spark 2 is
  not installed in this build") instead of failing or guessing.

## What did not work

- **Spark was not installed.** The permission classifier denied `npm i -E @sparkjsdev/spark@2.4.0` in the
  repository, so `spark-backend.ts` does not exist, nothing was rendered, and no splat was drawn. I read
  the 2.4.0 type declarations from a scratch install outside the repo (`ExtSplats`, `SplatMesh`,
  `SparkRenderer({ renderer })`), but have not run any of them.
- No real splat, survey or device was available, so there are no frame-time, memory, load-time or phone
  numbers. Hardware budgets are `unknown`.
- The spec's assumption of a lazy chunk under 200 kB does not hold for Spark (about 1 MB gzip for the
  whole module).

## Known gaps

- The page draws the parcel outline, not the design (it passes an empty document), so "behind the design" is not shown yet.
- Splat files in a Y-up or Y-down (COLMAP) frame are not converted or refused: `centres()` is assumed Z-up. `frame.zUp` exists and is tested but is not wired in.
- `viewer/vite.reality.config.ts` is not in `tsconfig.json` `include`; `reality-dist` has no gzip budget until Spark is installed.

## Recommendation

1. Owner decides whether an optional backdrop is worth a page of up to about 1 MB gzip. If not, stop here:
   the alignment, session and boundary code stay useful for any other backdrop.
2. If yes, in a normal terminal: `cd viewer && npm i -E @sparkjsdev/spark@2.4.0`, then add
   `viewer/src/yard/reality/spark-backend.ts` exporting `createBackend()`: a `THREE.WebGLRenderer`,
   `new SparkRenderer({ renderer })` (the view passes `{ renderer, scene, camera }` to `createBackend`, and runs a frame loop once a splat is shown), load with `SplatMesh({ fileBytes, extSplats: true })`, and in `show`
   set `mesh.position` to the pack-local translation (three axes `[x, z, -y]`) and rotate by the heading
   about up. Measure the chunk, write its budget in `bundle-budget.json` and ADR 0029 D17.
3. Real inputs the owner must supply: a metric, gravity-aligned (LiDAR) splat of the lot (`.spz`, `.ply`,
   `.splat` or `.ksplat`); four points surveyed in EPSG:2955 / CGVD2013 with their sigma; the same four
   points picked in the splat (`{ "pairs": [{ "splat": [x,y,z], "surveyed": [x,y,z] }], "survey_sigma_m": 0.02 }`,
   surveyed values with the pack origin removed).
4. Never let a photo-only splat use a free scale as a measured layer (ADR 0027). If the owner wants an
   illustrative one, that is a new decision and a new ADR.
