# Yard Designer M9 verification (Realistic tier)

PRs (none merged; the owner merges): M9-01 (issue #240, PR #284, branch `yard/M9-01-realistic-materials`) and M9-02 (issue #285, branch `yard/M9-02-realistic-sky-post`, stacked on M9-01).

## Built (M9-01)

| What | Where | Test |
|---|---|---|
| Realistic `MaterialSpec` for every registry kind (`tier: "realistic"`, roughness, metalness, optional KTX2 set + tile size, `ssr` on pavers and patio). The `aliasOf` field is gone. | `viewer/src/yard/render/materials/registry.ts` | `viewer/tests/yard/materials.test.ts`: no spec has `aliasOf`; every stylized `hatch` and `opacity` carries over; the sets the specs name equal `TEXTURE_SETS`; every set has colour, normal and ORM at 1k and 2k in the manifest. |
| `textureRes({phone, tier})`: 1k for phones and the low tier, 2k otherwise | same | same file, exact answers for 4 inputs |
| Lazy node material with triplanar KTX2 sampling (colour sRGB, ORM linear, glTF-packed and used as is: no second roughness factor). Colour is tinted by the kind's base over its set's reference, so the three lawn classes stay distinct. Sets load on demand (`load(kinds)`), only those a scene uses; a failed load disposes what loaded. | `render/materials/realistic.ts` | `tests/viewer/test_yard_realistic.py`: loads the 1k pavers set, 4 px, colour space read by the loader (`srgb` colour, linear ORM), compiles and draws a lit plane (software GL). `materials.test.ts`: tint exact answers. |
| Manifest: the M4-06 schema (version 1; category `textures`; id = path minus suffix) plus `res`, `kind`, `source_id`, `placeholder`. Checker: CC0-1.0 only, sha256, bytes, header size under the tier ceiling (1k: 1024, 2k: 2048), no unlisted file | `tests/yard/assets_check.py` | `tests/yard/test_texture_assets.py` (the M4-06 `test_assets_manifest.py` covers models and the whole manifest: licence, hash, bytes, paths): the real manifest is clean with exactly 48 textures; each of 10 tampered copies (licence, no licence, bytes, hash, missing, unlisted, oversize header, truncated file, path outside the folder, duplicate) fails with exactly one named message |
| Deterministic placeholder generator (4x4 RGBA8 KTX2, flat colour) and `assets/manifest.json` | `scripts/assets/placeholders.py`, `assets/` | two runs write identical bytes (the committed files are now the real downloads) |
| KTX2Loader and helpers kept out of the first-frame `three` chunk (no group of their own: see ADR 0029 M9-02 notes) | `vite.studio.config.ts`, `tests/viewer/test_bundle_budget.py` | no first-frame chunk contains `THREE.KTX2Loader`; `realistic.ts` and `sky.ts` are dynamic entries |
| Unhashed `basis_transcoder.{js,wasm}` emitted next to the chunks; `.ktx2` never inlined | `viewer/vite.realistic.mjs` (yardtest build now; Studio build in M9-02) | build |

## Differences from the plan and spec (owner to confirm)

1. **Texture tooling.** Spec §9.3 names `gltf-transform optimize --texture-compress ktx2`. gltf-transform works on glTF files, so it cannot compress standalone texture sets or an HDRI. The textures use the KTX-Software `ktx` command line (a build-time system tool, not an npm dependency, not shipped). ADR 0029 has a note. Models (M4-06) can still use gltf-transform.
2. **One manifest, two writers.** M4-06 (`viewer/scripts/assets/build.mjs`, models) merged its own `assets/manifest.json` and `tests/yard/test_assets_manifest.py`; this PR merged both schemas: textures use the M4 record (`id`, `category: "textures"`, `tier` low for 1k and medium for 2k, `triangles: 0`) plus their own fields, so M4's test passes over all records. `build.mjs` keeps the existing `textures` records when it rewrites the manifest (M9-03), and `placeholders.py` writes only those. The placeholder texture records appear to `loadCategory("textures")` in `catalog/assets.ts`; nothing in the drawer uses that category yet.
3. **Placeholders are replaced.** The 48 texture files and 2 sky files are now the approved downloads (M9-04, below). `scripts/assets/placeholders.py` still generates the flat-colour stand-ins for tests that need them.
4. **Eight texture sets only.** grass, mulch, soil, gravel, pavers, flagstone, concrete, timber. Kinds with no set (house, roof, canopy, hedge, skirt and so on) are untextured PBR, still `realistic`, not aliases.
5. **Projection.** Triplanar in world space, tile size in metres per kind (`repeatM`). Untested on real maps: seams and tile repetition are `unknown` until the real sets are reviewed by eye.
6. **Normal maps are shipped but not applied.** three's `normalMap()` builds its tangent frame from mesh UVs, which a triplanar projection does not have; a per-axis blend is needed and not built. Colour, roughness, occlusion and metalness are applied. The normal files stay in the manifest so the sets are complete.
7. **Estimate hatch.** The registry carries `hatch` only for kinds that are always estimates (none today); per-object estimates are applied by the caller through `userData.hatch` (`scene/massing.ts`, `render/legacy.ts`). The realistic `get(kind)` is one material per kind with no per-status variant, so **M9-02 must keep that caller path when it swaps looks, and tests it**; the `hatch` equality assertion in `materials.test.ts` only checks the copy is faithful.

## Assets approved and fetched (M9-04)

All CC0 per spec §9.3. The ids are candidates from memory of the sites: **confirm the CC0 line on each page before fetching**; a page that says otherwise is dropped and its set swapped. File sizes are unknown until fetched; after `ktx create` expect roughly 0.2 to 1 MB per map at 1k and 0.8 to 4 MB at 2k (an estimate, not a measurement).

| Set | Source id (candidate) | Page | Maps used | Tiers |
|---|---|---|---|---|
| grass | ambientCG Grass004 | https://ambientcg.com/view?id=Grass004 | Color, NormalGL, AmbientOcclusion + Roughness (ORM) | 1k phone, 2k laptop |
| mulch | ambientCG Bark012 | https://ambientcg.com/view?id=Bark012 | same | same |
| soil | ambientCG Ground054 | https://ambientcg.com/view?id=Ground054 | same | same |
| gravel | ambientCG Gravel022 | https://ambientcg.com/view?id=Gravel022 | same | same |
| pavers | ambientCG PavingStones130 | https://ambientcg.com/view?id=PavingStones130 | same | same |
| flagstone | ambientCG PavingStones092 | https://ambientcg.com/view?id=PavingStones092 | same | same |
| concrete | ambientCG Concrete034 | https://ambientcg.com/view?id=Concrete034 | same | same |
| timber | ambientCG WoodFloor041 | https://ambientcg.com/view?id=WoodFloor041 | same | same |

Download the 1K-JPG and 2K-JPG zips (or PNG for normals). Metalness is zero for all eight, so ORM blue is 0.

HDRI (M9-02): Poly Haven `kloofendal_48d_partly_cloudy_puresky` (candidate; confirm CC0 on https://polyhaven.com/a/kloofendal_48d_partly_cloudy_puresky), 1k for phones, 2k for laptops.

Tool (build time only): KTX-Software `ktx` CLI, https://github.com/KhronosGroup/KTX-Software/releases, v4.4.x (Apache-2.0; pick the exact tag when installing). Per map:

```bash
# colour (sRGB, BasisLZ), normal and ORM (linear, UASTC + zstd); resize to 1024 or 2048 first
ktx create --format R8G8B8A8_SRGB  --encode basis-lz --generate-mipmap in_color.png  out_color.ktx2
ktx create --format R8G8B8A8_UNORM --encode uastc --zstd 18 --generate-mipmap in_normal.png out_normal.ktx2
```

Then update `assets/manifest.json` (path, sha256, bytes, res, kind, `licence: "CC0-1.0"`, source id and URL, `placeholder: false`) and run `uv run pytest tests/yard/test_assets_manifest.py`. The checker fails a missing licence, a hash or byte mismatch, and a 1k file over 1024 px.

## Unknown (not measured)

- Real-map look, seams and tiling: the real files load in the browser tests (size, format, colour space), but nobody has looked at them on screen.
- GPU memory and frame time of 2k sets on any device; phone numbers need a real phone. Headless software GL proves loading only, never a pass.
- WebGPU backend: the loader test runs on WebGL 2 only.

## Built (M9-02)

| What | Where | Test |
|---|---|---|
| Node list per look and tier; low tier has no TRAA, no SSR; Stylized is the default look | `render/post-plan.ts` | `post-plan.test.ts`: exact lists for 6 look/tier pairs |
| TRAA (medium, high) and SSR on paving (high), lazy; outline composited after TRAA | `render/post.ts` (`createPost(..., { look })`, `enableRealistic()`, `nodes`) | `tests/viewer/test_yard_realistic_post.py`: low tier lists `scene, mask, outline` in both looks and `settleFrames` is 0 after `enableRealistic`; realistic medium and high build their graph (`settleFrames` 16) and compile without error on WebGL 2 (software GL). No pavers are in that scene, so the SSR material path (`mrtNode`) is not exercised |
| `settle(n)`: n more frames after the last change, then idle | `render/loop.ts` | `loop.test.ts`: exactly 3 frames then none |
| HDRI sky, KTX2 RGBA16F equirect, 1k phone / 2k laptop; placeholders 8x4 | `render/sky.ts`, `assets/textures/sky/` | manifest test: 2 `hdri` entries, `vkFormat` 97; browser test: loads, linear filtering, equirect mapping, linear colour space, half float, and `clear()` restores background and environment |
| Look switch: materials by kind, sky, never a light; failed load keeps the previous look; later request wins; resources disposed on switch-back, supersession and failure | `render/look.ts` | `look.test.ts` (9 tests): stylized default loads nothing; sun rig bit-identical; restore returns the same material objects; realistic-then-stylized while loading discards and disposes the late load; a throwing lookup leaves no mesh swapped |
| "Realistic look" toggle, unchecked by default | `hud/look-toggle.ts`, `studio/scene3d.ts` | built; `canvas.dataset.look` reports the look. Not clicked in a browser test (see unknown) |
| Shadow study identical across looks | `testpage/cases/shadow.ts` (ground material only) + `look.test.ts` (the switch) | pixel test: the shadow edge rows of a north-south scan are equal with the stylized and the realistic ground material; node test: the light is bit-identical across the switch. The pixel fixture does not apply the sky; whether the HDRI's environment light changes shadow contrast is `unknown` until the real HDRI is chosen |

## M9-02: differences and what remains

1. **Studio wiring is partial.** `gh pr list` showed no merged M2 wiring of the registry, post-processing or cameras into Studio's scene (`studio/scene3d.ts` draws legacy Lambert meshes with no `userData.kind` and no `RenderPipeline`; `yard-m2-finish` is working on it). The toggle therefore swaps the **sky and environment** in Studio. Remaining when the wiring lands: (a) `createLook` needs the scene's meshes tagged with `userData.kind` (it swaps by that tag); (b) Studio's frame must render through `createPost(renderer, scene, camera, tier, { look })`, call `await post.enableRealistic()` after a switch to realistic, and call `loop.settle(post.settleFrames())` after each change; (c) the scene is rebuilt on layer toggles and object edits, which resets the look to stylized: keep the choice in the Yard document or a module variable as the time bar does.
2. **"Shadow study identical across tiers" is proved across looks.** Shadow-map size differs by quality tier by design (1024, 2048, 4096), so low, medium and high are not compared with each other; both looks use the same light and map size at a given tier.
3. **Estimate hatch.** `look.ts` leaves any mesh with `userData.hatch` on its stylized material, so a per-object estimate keeps its hatch in the realistic look.
4. **Asset manifest clash with M4-06 (PR #279).** Both PRs add `assets/manifest.json` and `tests/yard/test_assets_manifest.py` with different schemas (`version`/`id`/`category`/`triangles` there; `schema`/`res`/`kind`/`placeholder` here). Whichever merges second must reconcile the two (one manifest schema with `kind: texture|hdri|model`); not done here because the merge order is the owner's.
5. **TRAA and the 2 px outline (known deviation).** TRAA sets a camera view offset for the whole pipeline, so the mask pass is jittered too and the ring can move by up to half a pixel between frames. The exact-2-px outline test runs without TRAA. Fix when needed: render the mask with an unjittered camera clone.
6. **SSR.** Only the graph (the review also notes pavers are forced to metalness 1 in the SSR input and SSR is added on top of image-based specular, which may double-count reflection; unmeasured). Only the graph's compilation is tested (WebGL 2, software GL). Whether reflections look right on paving, and their cost, are `unknown`; SSR stays optional and high-tier only.

## Measured (M9-02)

Studio first-frame set 291,277 B gzip (budget 308,000; the baseline of current `origin/main` was not measured separately). KTX2 loader chunk 24,135 B gzip, lazy; `basis_transcoder.js` 57 kB raw and `.wasm` 527 kB raw, fetched only for compressed KTX2 files. Frame time, GPU memory and phone behaviour: `unknown` (no device run).
7. **HDRI choice.** A "puresky" HDRI can still hold a bright sun disc, lighting the scene through `scene.environment` from a direction unrelated to the sun rig and filling shadows. Shadow positions do not move; shadow contrast with the real HDRI is `unknown`. Options when the real file is chosen: `environmentIntensity`, a sky with the sun removed, or a clamp.
8. **Bundle, for when post is wired into Studio.** `three-post` now also matches `tsl/utils` (TRAA and SSR helpers) so they cannot fall into the first-frame `three` chunk. Studio does not import `post.ts` yet, so TRAA and SSR are not in the 291,277 B figure.


## Real assets (M9-04, measured)

Owner approved the download on 2026-12-03. CC0 was confirmed on each source page (ambientCG pages say "CC0 license"; the Poly Haven page and its licence page say CC0 1.0). Sources are JPG (ambientCG) and Radiance HDR (Poly Haven); the 307 MB of originals stay outside the repo. Their sizes and sha256 are in the table at the end.

Converted with `scripts/assets/convert.py` and `ktx` v4.4.2 (unpacked from the official macOS package into a scratch folder, not installed; Pillow and numpy ran in a scratch venv, neither is a project dependency):

- **Textures:** colour, normal and ORM, all BasisLZ (ETC1S) with mipmaps. ORM is R = ambient occlusion (255 where the set has none, as for concrete), G = roughness, B = 0. UASTC for normals and ORM was tried first and came to 122 MB, so it was dropped.
- **Sky:** Radiance HDR decoded to half-float RGBA, the sun disc clamped to 65504, written as zstd-compressed RGBA16F KTX2.

| tier | textures (24 files) | sky | total |
|---|---|---|---|
| 1k (phone) | 3,147,710 B | 926,522 B | 4,074,232 B |
| 2k (laptop) | 12,349,510 B | 3,241,380 B | 15,590,890 B |
| both | | | 19,665,122 B (about 19.7 MB, limit 30 MB) |

`tests/yard/test_texture_assets.py` fails if any record is still a placeholder, the sum passes 30 MB, or the sky headers change. All 50 records carry `licence: CC0-1.0`, source id and URL, author, sha256 and bytes.

Regenerate: download the zips and `.hdr` files in the fetch list into one folder, then `python scripts/assets/convert.py <folder>` with `ktx` on PATH.

Not measured: the zstd sky and BasisLZ maps passed the headless WebGL 2 loader tests, but their look, GPU memory and decode time on a phone are unknown.

### Downloaded sources

| file | bytes | sha256 |
|---|---|---|
| Bark012_1K-JPG.zip | 10,336,310 | `6e26e4c24fe53cf564909b371afbfc84041d9077f39bf8eb4ae16951df1c4763` |
| Bark012_2K-JPG.zip | 33,676,387 | `8514e883c1171f64e3190e075dd32ac60599426e5e7d4aa0271c1615ce7549c2` |
| Concrete034_1K-JPG.zip | 3,657,575 | `5839d284d94ffb8d2a56df742ec522b13dd311c52dbd42b8fd33f0409ceedb81` |
| Concrete034_2K-JPG.zip | 10,598,720 | `fafd7cd3aee2b703abbb12b7810ef565ab76ac7ea3b1ea9a73b088e423e670b3` |
| Grass004_1K-JPG.zip | 11,003,149 | `4b63495f459db8481f4d5144e4e9069345c81cf898cc71f2216f5dd3bb344469` |
| Grass004_2K-JPG.zip | 39,900,302 | `d7d3f08e8bb1e59aed0c3dbb85ea0b46d5308481f89b6a3fd62c0ec9e862245b` |
| Gravel022_1K-JPG.zip | 10,076,010 | `7049ff2bd4d8f87317c26bbffb8c5621208fbfcc615765038eef92fd227c220f` |
| Gravel022_2K-JPG.zip | 31,828,286 | `2ed452c2f2f74b8f6c90f80d681c5b01f1007f23c0865962f82cf7964d7d8ff5` |
| Ground054_1K-JPG.zip | 8,674,949 | `b325ec2f167dce95a0fabc61a2104641288cf20915419578c3efdb46200c563e` |
| Ground054_2K-JPG.zip | 32,987,812 | `643e7c8689bac041f17c660eff6a5459bfe0535d4466737beb0e64902b23235a` |
| PavingStones092_1K-JPG.zip | 9,015,156 | `4e2fb75243e38de8c23cc7740f2ef34ff933f30994590b221631b13167feedf5` |
| PavingStones092_2K-JPG.zip | 32,808,016 | `70abed1eaec67e096c923426ee3d27893c26439879097931400be6bad73d5d8e` |
| PavingStones130_1K-JPG.zip | 9,135,555 | `94d065307f5389465afd0bbbc0e55ee990838cec24484a892442b027a8dc826c` |
| PavingStones130_2K-JPG.zip | 34,140,944 | `1585c244e116a7cddecb38f9802159687b69978fa11f0b6d89c0eedb0e00e8f5` |
| WoodFloor041_1K-JPG.zip | 6,395,278 | `e7364ef32a8db269b2475e76a7e1832eca82bdf6574191cd96b1cdb2b362cdc6` |
| WoodFloor041_2K-JPG.zip | 23,153,824 | `f80d5875cfd72a2607d1fc2b8a8dc1272f22d4ef1d1111758b2a0727cc58cdae` |
| sky_1k.hdr | 1,435,119 | `fd94c84997b8a3c353b62c2125a9b44e19509956986a126e472684432a02d798` |
| sky_2k.hdr | 5,451,493 | `5244534e9cf5b606f2ff513aa00ddb161b0a4826ffd88a0d3bd03ac29247d198` |
