# Appearance and source-inspection lab

Orbit a photographed park, compare mesh and Gaussian rendering on the shared yard, review real SamGeo masks, and inspect classified Canadian airborne returns. [Hybrid results](../../../docs/spatial-canvas-rd/hybrid-reconstruction.md) · [Source accuracy](../../../docs/spatial-canvas-rd/source-accuracy-report.md)

## Run locally

Run from this directory in the experiment checkout. The browser needs WebGL2. The reference Mac used arm64, Chrome 158, Python 3.12.16 and Node 24. Training, browser instrumentation and SlopePack production have separate dependencies.

~~~sh
npm ci
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python fixtures.py
npm run dev -- --port 4367 --strictPort
~~~

Open [the local lab](http://127.0.0.1:4367). Site, mask review and captured park use committed assets. The LiDAR tab needs the LAS files generated from the two public Calgary fixture clips by fixtures.py. Query parameter `study=map5` selects the compatible historical map control. Use `study=map` or `study=lidar-native` to reproduce the two documented adapter failures.

In a second terminal run the browser trials. The scripts select the locally installed Chrome and Metal ANGLE on the reference Mac. The previously captured evidence is in the evidence directory. Review the point metadata, browser console and failed as well as successful load cases. The appearance recording follows a single synthetic site and contains the CC BY plant.

~~~sh
.venv/bin/playwright install ffmpeg
.venv/bin/python browser_trial.py
.venv/bin/python conditioning_overlap.py
.venv/bin/python review_trial.py
.venv/bin/python allocation_trial.py
npm run build
~~~

## Rebuild the source evidence

The aerial extraction downloads one public NAIP window. Inference runs locally on CPU with Meta's published ViT-B checkpoint. Its SHA-256 is `ec2df62732614e57411cdcf32a23ffdf28910380d03139ee0f4fcbe91eb8c912`. The COPC script performs a bounded HTTP range read against a public federal tile.

~~~sh
.venv/bin/python aerial_source.py
curl --fail --location --output /tmp/sam_vit_b_01ec64.pth https://dl.fbaipublicfiles.com/segment_anything/sam_vit_b_01ec64.pth
.venv/bin/python segmentation.py /tmp/sam_vit_b_01ec64.pth
.venv/bin/python copc_window.py
~~~

Install a verified local Brush v0.3.0 binary. The reference archive was brush-app-aarch64-apple-darwin.tar.xz with its accompanying SHA-256. Use the extracted brush_app binary below. The synthetic trial uses uncompressed PNGs because very small compressed images produced an early EOF in this release. Supply the measured duration of the training process to training_report.py. [Brush release](https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0)

~~~sh
BRUSH_BIN=/path/to/brush_app
SCRATCH=$(mktemp -d)
.venv/bin/python train_fixture.py "$SCRATCH/yard"
mkdir -p "$SCRATCH/derived"
time "$BRUSH_BIN" "$SCRATCH/yard" --total-steps 450 --eval-split-every 6 --eval-every 450 --eval-save-to-disk --export-every 450 --export-path "$SCRATCH/derived" --max-splats 18000 --sh-degree 0 --refine-every 80
# Example duration shown from the original run. Enter your measured time here.
.venv/bin/python training_report.py "$SCRATCH/yard" "$SCRATCH/derived" --wall-s 11.70
.venv/bin/python photo_reconstruction.py "$SCRATCH/aukerman" "$BRUSH_BIN"
.venv/bin/python pack_photo.py "$SCRATCH/aukerman"
~~~

The real-photo script downloads 30 images from one pinned commit, strips EXIF from resized copies, estimates poses, undistorts, trains and scores five RGB-withheld views. It requires a fresh scratch database for each run. The report includes SHA-256 hashes of every input photo. SfM camera recovery used the full set. The lab packages the learned degree-zero park appearance in the standard 32-byte Gaussian format with quantized colour, quaternion and opacity. No raw private images or external provider calls were needed.

## Dependency and rights notes

| Executed component | Licence and integration |
|---|---|
| Three 0.180.0 / Spark 0.1.10 | MIT. Spark commit 792d6d193db8b79ed4d1f32ef65cca9ec93f0896. Same Spark line used by the OG control. |
| OpenGeos maplibre-gl-splat 0.3.0 | MIT, 9ecff49e6f5d35cde4519db09b2f278d0dedf1bc. dvt3d 1.7.1 and Spark 0.1.10. |
| OpenGeos maplibre-gl-lidar 0.22.0 | MIT, 80955c44ff8d1ca225f46c4116bdfed874e55f5e. Includes deck.gl 9.4.2, loaders.gl LAS 4.5.5, copc 0.0.9, proj4 2.23.0, laz-perf 0.0.7. |
| MapLibre GL JS 6.20.0 and isolated 5.24.1 alias | BSD-3-Clause. npm flags a critical advisory for the old version. Use the comparison on loopback with the fixed fixtures. |
| SamGeo 1.6.0 / original SAM ViT-B | SamGeo code MIT, release 84f3fa0e5b5fde4f0a79226ddcc8d1c5b1cc85e5. Meta model and source Apache-2.0. SA-1B training data was not downloaded. |
| pycolmap 4.2.1 / Brush 0.3.0 | COLMAP BSD-3-Clause, Brush Apache-2.0 at 3edecbb2fe79d3e2c87eeab85b15e0b1dd10d486. |
| Playwright 1.65.2 / webgl-memory 1.1.3 / Vite 6.4.6 | Apache-2.0 / MIT / MIT respectively. Measurement and development dependencies. |

- The synthetic yard, simulated returns and controls are original CC0 fixtures.
- **Houseplant by Marcel Padilla**, CC BY 4.0. Byte stream unchanged. Rotation, placement and display scale added by this experiment. Retain credit on renders and recordings containing the plant. [Pinned source](https://github.com/marcelpadilla/splats/tree/c3e5ec0a8ddb3ab26f28a067a29d272fe1a23411/data/plant) · [Licence](https://creativecommons.org/licenses/by/4.0/)
- Real park frames and their local reconstruction use OpenDroneMap's CC0 Aukerman data. [Pinned licence](https://github.com/OpenDroneMap/odm_data_aukerman/blob/4e8031630f4193494c79b1c1d3524108826d1ba9/license.txt)
- Image review uses public-domain USDA Farm Service Agency NAIP 2024 aerial photography. [NAIP](https://catalog.data.gov/dataset/national-agriculture-imagery-program-naip-imagery)
- Contains information licensed under the Open Government Licence – Canada and Open Government Licence – City of Calgary. The point cloud derives from NRCan Calgary West 2020. The Riley roof comparison uses City DAS building outlines. Retain those notices with derivatives. [Federal terms](https://open.canada.ca/en/open-government-licence-canada/) · [City terms](https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa)
