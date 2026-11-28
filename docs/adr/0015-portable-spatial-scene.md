# 0015. Portable scene and camera contract

Status: accepted for Spatial AI A1 and implemented by the A2 compiler.

The [scene contract](../../src/slopepack/scene_contract.py) defines v1 alongside the
existing pack. The Python terrain and check pipeline owns accepted ground, option
geometry, engineering quantities, and pass/fail/unknown decisions. The compiler
reads the selected inputs and emits a revision-bound manifest and derived geometry.
Renderers consume that bundle and the same camera. An image provider receives
explicitly selected image and control passes after authorization. Its outputs are
visual proposals. Engineering quantities continue to come from the spatial model and
check engine, with their source uncertainty and unknown reasons.

## Source inventory

| Existing input | Portable representation |
| --- | --- |
| Accepted base or fused DEM, mask and provenance | Existing terrain mesh with its source provenance and companion class masks. Keep holes and inferred cells distinct. Preserve the detailed fused source mask where present. |
| `pack.json`, `terrain.bin`, `index.html` | Viewer deliveries described in ADRs 0005 and 0010. Use the same origin. Use the accepted rasters for float64 compilation. |
| Parcel and City rooflines | Existing plan boundaries and building outlines. City polygons describe rooflines. With no confirmed height, export an outline with `height_basis: unavailable` or explicitly label an illustrative extrusion `assumed` with inferred vertical provenance and a reason. |
| Manual options and keep areas | Selected A/B/C option with stable IDs based on source layer and GeoPackage feature ID. Terraces are at their absolute CGVD2013 levels. Wall geometry uses check-engine samples. Mark keeps as protected and retain their known plan geometry. |
| `checks.json`, `options.json`, surface stamps and `project.lock` | Bind to the tested surface and selected option. Preserve the check output with its provenance, uncertainty and unknowns. Surface stamps pair derived files with the ground used to compute them. The lock is a freshness cache. |
| `exploration.json` and SolidJS Explore | Layout source/date, resolved idea and effective dimensions. A deck is a separate level surface sampled at the starting edge midpoint. Planting, play and route follow sampled ground. Today is the accepted terrain. Browser favourites and notes are local UI state. |
| Alignment preview, contours, flow and spot elevations | Keep their existing paths in v0. Raw scans and previews stay outside this portable export. Report any requested unsupported feature explicitly. |
| Visual props | Decorative geometry. Use a separate role from accepted or proposed geometry so a renderer can disable it for controls. |

## Manifest and assets

- `accepted_surface_sha256` is the existing SHA-256 over the sorted lot-relative
  path and content digest pairs for the accepted DEM, status mask and raster
  sidecar, computed by `project.hash_files`. An export never writes back to them.
- `design` is absent or null for the baseline. A manual revision identifies the
  options file by its exact-byte SHA-256 and names the selected option. When checks
  are available, the asset reference binds their exact output bytes to the revision.
  An exploration revision identifies the exact layout bytes and records the selected
  idea and the resolved deck depth for a deck concept.
- IDs are case-sensitive, source-scoped strings such as `terrain:accepted`,
  `manual:terraces:27` and `exploration:deck`. Repeated exports reuse the same
  source key even when the camera, material, or geometry changes. Use persistent
  GeoPackage feature IDs within the same file lineage. Recreating features or
  rebuilding the GeoPackage can assign new IDs. Loader counters locate check
  results within one revision and can change when earlier features are removed.
  The compiler must refuse ID collisions. Consumers join objects by ID and
  never by list position or geometry hash.
- Every object references shared provenance records. Omitted or unsupported objects
  carry an omission reason and no geometry. Assumed building heights carry 3D
  inferred provenance and an explanation. Confirmed heights reference a specific
  measured or user-confirmed 3D record. An unavailable height permits a plan
  outline. Protected IDs must be available to downstream mask producers.
- Each asset reference has a bundle-relative POSIX path and SHA-256 of exactly the
  bytes at that path. Consumers verify digests and resolve paths within the bundle.
  Geometry sidecars carry local ENU float64 positions and zero-based indices, in
  triples for oriented triangles and pairs for line segments. The compiler can
  reuse sidecars for unchanged geometry. For repeatable compiler output, write
  UTF-8 with sorted keys, compact JSON, finite numbers and one terminal LF.
- Surface mask assets retain their source raster georeferencing and byte class
  values. The roles distinguish measured/inferred status from detailed fusion
  source. GLB is a separately hashed transport artifact derived from the manifest
  and sidecars. Camera poses, protected IDs and provenance are read from the manifest.
  The mask class provenance keys are `dem.<class>` for status and
  `dem_source.<class>` for detailed fusion. An outside class has no elevation.
- A graded manual scene references the full accepted mesh under terrain's
  `geometry` and the active mesh under `visible_geometry`. In that case renderers
  use the active mesh in place of the full mesh. Its triangles were clipped at
  the effective design polygons. Clipped vertices follow the original face
  planes so the cut terraces are visible and the unchanged terrain keeps its
  slope. Separate level terrace faces and wall strips use the design engine's
  absolute levels. Keep holes remain in the grade and their outlines remain protected.
- A render result records the manifest file SHA-256 and camera ID, plus backend
  version, settings and each output digest. An image experiment binds its input
  to that render result. Consumers use exact file-byte hashes to reject stale
  inputs. Rewriting JSON may change its byte digest, even if values compare equal.

## Coordinate frame

The absolute point is `(E, N, H)` in EPSG:2955 / CGVD2013. Subtract the pack origin
`(e₀, n₀, h₀)` in float64 to obtain local east, grid north and up metres
`(e, n, u)`. Restore absolute positions by adding the origin once. Directions
omit translation. There is no exaggeration, hidden vertical conversion or map
reprojection in a renderer.

| Frame | Point from local ENU | Recovery |
| --- | --- | --- |
| Three.js and glTF | `(e, u, −n)` | `(x, −z, y)` |
| Blender world | `(e, n, u)` | `(x, y, z)` |

Both are right-handed. The glTF-to-Blender import applies the inverse basis exactly
once. Direct sidecar loading into Blender uses ENU directly. Apply the same
rotations to normals, camera directions and tangents. Quantize only derived
renderer buffers. A2 measures the resulting scene-transport error against its
1 cm tolerance. Field accuracy continues to depend on the source and its uncertainty.

## Camera and pixel coordinates

Pose is expressed with local ENU `eye`, `target` and an `up` hint. Normalize
`target − eye` to get forward, normalize `forward × up` to get right, and
compute corrected up as `right × forward`. Camera axes are right, corrected up
and negative forward, so the camera looks down its local −Z. The basis requires
nonzero vectors and an angle with sine of at least `1e-8` between aim and up. A
nadir plan view can use `up=(0,1,0)` for grid north at the top.

Both clip distances are positive axial metres with `near_m < far_m`.
Use a centered, symmetric frustum. Perspective specifies **vertical** FOV in
degrees. Orthographic specifies the full **vertical** span in metres. The image
has square pixels and aspect `width_px / height_px`. With axial depth `d`
and camera-plane coordinates `(x, y)`, the half-height `s` is
`d × tan(vertical_fov_deg / 2)` (angle converted to radians) or
`vertical_span_m / 2`. The half-width is `s × aspect`.

Continuous pixels are `(width_px / 2 + x × height_px / (2s),
height_px / 2 − y × height_px / (2s))`. The upper-left edge is `(0,0)`.
Sample centers are at `(column + 0.5, row + 0.5)`. Output passes use this same
grid. The reference projector clips axial depth and returns continuous pixels
even off-image. Consumers apply image bounds, occlusion and validity separately.
Metric depth is positive axial depth, including for oblique rays.

Three.js uses the specified vertical FOV and aspect, or ortho bounds of
`±s × aspect` by `±s`. Blender adapters match the same frustum and square
pixel grid. With vertical sensor fit, set the perspective lens to
`sensor_height / (2 × tan(vertical_fov_deg / 2))` and the orthographic
scale to the vertical span. Use the pose basis and keep shift, crop and resolution
percentage fixed at zero shift, full frame and 100% resolution. Renderer adapters
will verify projected fixture coordinates on the actual backend. See the
[Blender camera view plane implementation](https://projects.blender.org/blender/blender/src/commit/741e9ebfbd960a10dac0d4a51bf802a1e03ccf05/source/blender/blenkernel/intern/camera.cc).

## Verification

`uv run pytest -q tests/test_scene_contract.py` validates the synthetic manifest
and its geometry sidecars, exact axis/origin round trips, perspective and
orthographic projections on a non-square grid, and rejection of malformed
records. Python validation enforces cross-field constraints outside JSON Schema.
Generate the structural schemas from the models without an extra dependency.

```sh
uv run python -c 'import json; from slopepack.scene_contract import SceneManifest; print(json.dumps(SceneManifest.model_json_schema(), indent=2))'
uv run python -c 'import json; from slopepack.scene_contract import Geometry; print(json.dumps(Geometry.model_json_schema(), indent=2))'
```

## Offline compiler

Run `slopepack scene` after preparing a lot with `resolve` and `clip`. Run
`slopepack check` first for a manual option. Pass the same `--rules` path to
both commands if the original check used an override. Use `--fused` for an
accepted fused surface and its revisions.

```sh
uv run slopepack scene --lot lots/example --output lots/example/scene-today
uv run slopepack scene --lot lots/example --option A --output lots/example/scene-a
uv run slopepack scene --lot lots/example --idea hybrid --deck-depth 4 --output lots/example/scene-hybrid
```

The compiler writes a new directory with `scene.json`, `scene.glb`, exact
source masks, geometry sidecars and, for a manual option, the revision's checks.
It accepts an optional `--cameras` JSON array of v1 camera records. By default
it supplies a fixed overview for a given lot. It verifies that the manual check
inputs and outputs are current and publishes only after all required assets have
been prepared. The original pack, project lock, accepted DEM and options are
read-only during export. The GLB transports geometry and stable IDs for the same
visible scene in Three.js axes. See the [glTF binary format specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html).

Rooflines export as outlines draped to the model with unavailable roof heights.
The compiler adds no decorative props. It uses the existing roof and parcel
source coordinates and validates required samples. Retain generated bundles in
the private lot folder when running on private inputs. A building with a source
ID keeps it through geometry edits. A single legacy roof outline has a fixed
ID within its lot. Multiple legacy outlines lack persistent source IDs, so
their fallback IDs survive reordering and change if the outline geometry changes.

The compiler and pack compute the same whole-metre height origin with float64
accumulation. Rebuilding an older pack may change this origin by one metre
when float32 summation previously rounded the mean to the wrong side of a
half-metre boundary. Exporting a scene leaves existing pack files intact.

`uv run pytest -q tests/test_scene_compile.py tests/test_scene_contract.py tests/test_fuse.py`
recreates the synthetic outputs, measures GLB positions against local float64
geometry and checks input bytes. For a fresh directory with the test artifacts,
append `--basetemp "$(mktemp -d)"` to that command. B1/B2 exercise the actual
renderer adapters. The v0 viewer continues to read its existing pack format.
