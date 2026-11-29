# Replay the reconstruction study

From the repository root with Node 24, Python 3.12 and uv installed, this command regenerates the synthetic point clouds and meshes, scores both public parks, exercises the read-only query and runs three pinned upstream probes. The fork probe downloads about 4 MB of public data and code to temporary storage. The other numerical controls use committed inputs. Replays write results to this research directory.

~~~sh
rd=research/rd-v3/reconstruction
uv run --no-project --python 3.12 --with-requirements "$rd/requirements.txt" python "$rd/run.py" --forks
~~~

Omit `--forks` for an offline core run in the prepared Python environment. Add `--cache /path/to/public-fork-cache` for repeat upstream runs. Downloaded files must match their pinned Git blob IDs. The upstream files and hard-coded geographic frame are used only for these comparisons. No code or city atlas is imported into production. The repeated timing batches include an initial mesh-cache load followed by two cached batches and have different costs. Raw timings may vary with other local processes. The reference machine was an arm64 M1 MacBook Air with 16 GB of unified memory.

## Read-only floor query

~~~sh
uv run --no-project --python 3.12 --with-requirements "$rd/requirements.txt" python "$rd/query.py" moderate 10 -7
uv run --no-project --python 3.12 --with-requirements "$rd/requirements.txt" python "$rd/query.py" riley 2 -4
~~~

The first sample is inside the occluded patch and returns `unknown`. The park query returns ENU offsets from the declared EPSG:2955/CGVD2013 origin in metres. Add the local up value to `origin.h` to recover a park orthometric height. Five named fixtures are supported. No user-supplied paths, outgoing requests or state mutations are part of the query interface.

## Browser observations and supported area

The editor calls `loadRegisteredPoints(siteName, siteHash, npzHash)`. The loader verifies the site, registered observation receipt, byte length and SHA-256 before returning the original float32 ENU arrays and LAS classes. The payload stores registered east, north and up in metres followed by 8-bit LAS class codes. Class 2 is ground. Class 1 remains unclassified. Every browser position and classification is checked against the source NPZ. The accepted transform is already applied to the positions. [Loader](registered-points.mjs) · [Checks](evidence/browser-support.json)

For synchronous editing and walking, keep the full footprint inside `support.safeBounds` and exclude any contact with `support.unsupportedBounds`. Both are ENU rectangles [west, south, east, north] in metres. The original `unknownBounds` describes only missing grid vertices. Omitting the surrounding quads creates a larger hole. Safe bounds shrink the outer perimeter and expand the hole by the measured maximum per-axis registration shift plus a 10 µm guard. The offline check unions every projected registered triangle and confirms coverage of the entire accepted region. Individual queries can still inspect observed triangles outside that conservative envelope.

## Optional OpenGeos replications

Use the environments and pinned setup in the retained v2 recipes for these heavier tools. The SamGeo and Whitebox wrappers verify the exact weight or WASI binary hash before execution. The GeoAI replay expects cached weights and forces offline model lookup. Running these commands writes fresh reports under `evidence/` while preserving the v2 evidence. [Hybrid packages and checkpoint acquisition](../../spatial-canvas/hybrid/README.md) · [GeoAI and WASI installation](../../spatial-canvas/README.md)

~~~sh
"$SAM_PYTHON" "$rd/opengeos_replay.py" samgeo "$SAM_VIT_B_CHECKPOINT"
"$SAM_PYTHON" "$rd/opengeos_replay.py" copc
uv run --frozen python "$rd/opengeos_replay.py" whitebox "$WHITEBOX_WASI_074"
PYTHONPATH="$GEOAI_CHECKOUT" "$MODELS_PYTHON" "$rd/opengeos_replay.py" geoai
~~~

The COPC replay range-reads one public NRCan tile and compares all decoded XYZ and class values to the local extract. SamGeo and GeoAI use the v2 256 × 256 public NAIP crop and agent-drawn labels. The Python paths are the local interpreters in the hybrid and model environments. The GeoAI source pin is `74732c18f3c252e5512f306d3420f07f648b726b`. These optional environments are independent of the production environment.

For the real capture registration, `capture.py` fits and evaluates the frozen control file offline. To regenerate that file, reproduce the v2 Aukerman pycolmap calibration and run the following command. It range-reads only the first 128 KiB of each original public image at the pinned commit for GPS tags. The existing v2 manifest holds entire-image hashes. [Reconstruction and capture procedure](../../spatial-canvas/hybrid/README.md)

~~~sh
"$SAM_PYTHON" "$rd/capture.py" --extract "$AUKERMAN_SCRATCH/undistorted/sparse"
~~~

## Files and checks

- [Observations](observations.json) contains source and transform identity, raw control errors, inferred tree heights, support and roof extents for all shared benchmark properties. The NPZs store scanner coordinates, registered ENU points, ground triangles and separate fit/check correspondences. The asset transform applies to the scanner coordinates. Registered vertices are already in the site frame.
- [Registered synthetic query checks](evidence/query-checks.json) exercise metric heights, named no-data and off-site regions, and real park origins. The steep noisy source has a recorded failure at a 1 cm diagnostic. Running the check preserves that regression case. Projection and canonical revision gates are evaluated independently.
- [Fork results](evidence/forks.json) pin source hashes and output the full Glens Falls validation summary, Helsinki filter/edge trials and Calgary coverage/relative relief. The output checksum identifies the generated fork database without redistributing it.
- [Park measurements](evidence/parks.json) record class-2 ground residuals, cross-source building dimensions, every vegetation candidate and the one-to-one inventory association distances.
- [Capture fit](evidence/park-capture-registration.json) contains the proposed diagnostic transform and all ten held-out positions. Do not apply it to a metric property. [Full analysis, gate outcomes and backlog](../../../docs/rd-v3/ws2-reconstruction/README.md) · [Source rights and attributions](../../../docs/rd-v3/ws2-reconstruction/sources.md)
