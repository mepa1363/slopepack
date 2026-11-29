# Four eye-level views with the same edge-conditioned model

**Withhold this enhancement for design review.** The model changed the house's windows, introduced patterns across clear sky and returned a filtered black frame for one of four viewpoints. The local compositing step preserved every locked pixel in the three available outputs, but inconsistent deck and bench appearance remained inside editable regions. [Four-camera comparison](four-cameras.jpg)

The three new runs used the same pinned Stable Diffusion v1.5 / ControlNet Canny checkpoints, existing prompt and deterministic moderate-yard revision as the prior southeast trial. The study used seed 23, explicit edge strength 1, 15 requested steps, img2img strength 0.65 and guidance scale 7.0 at 384 × 216 px. The pipeline loaded the cached FP16-weight variant into FP32 and ran on CPU with its original safety checker. All inputs were local synthetic controls, with foliage disabled in the source and conditioning passes. The new calls took 35.0–49.4 seconds each, excluding model load, and used zero paid services. [New settings and outputs](run/results.json) · [Existing southeast run](../local-enhancement/results.json) · [Local environment](environment.json)

| View | Fixed reference and observed outcome |
|---|---|
| Southeast | The reference shows six window groups across two faces. The model rendered two prominent openings and a patchwork sky. The earlier estimated visible house-mask overlap was 0.909, with maximum annotated corner drift of 0.45% of the diagonal. The silhouette alone missed the façade change. [Southeast annotations](../local-enhancement/assessment.json) |
| Southwest | The cropped left façade has one visible window group. In the output, repeated horizontal bands and openings fill the left edge. The original clear sky contains rectangular shapes. The low wall stays recognizable, while dark irregular branches or ridges appear across the lawn. |
| Northwest | The original view shows a bench, deck, wall and the close façade edge. The pipeline returned a black image with its filter flag set. No localized output was generated. |
| Northeast | Two window groups at the right edge turn into deep, open-looking recesses. The bench and deck appear joined against a distorted horizon. Their surfaces take on a different finish from the southeast and southwest images. |

A depth-based comparison followed canonical world points between the three unfiltered views. For each ordered camera pair, the analysis back-projected pixel centres using metric axial depth, reprojected with the recorded extrinsics and retained matching object IDs, up to 8 cm depth disagreement and view-corrected normal dot product above 0.97. The table gives sample-weighted mean absolute sRGB channel difference on a 0–255 scale. Samples can recur in both directions. Lighting, texture sampling and occlusion make even deterministic references differ. This quantifies view-dependent appearance at assumed geometric correspondences. It does not independently locate an invented object in 3D. [Pair-level counts and measurements](comparison.json)

| Surface | Directed pixel matches | Original deterministic views | Generated views |
|---|---:|---:|---:|
| Locked house | 14,861 | 8.06 | 65.85 |
| Proposed objects | 5,159 | 7.70 | 52.78 |
| Fixed study wall | 3,832 | 3.17 | 37.39 |

Human ratings are pending (n = 0). Visual observations above are internal inspections. Four cameras at one seed and one site establish a failure for this recipe. Eight other camera/site combinations and other model families remain open. Use the deterministic views for geometric comparisons.

## Rights and reproduction

The synthetic benchmark is CC0, and the local material derivatives carry per-file source and CC0 rights. Both model cards identify the CreativeML OpenRAIL-M model terms, including use restrictions. The experiment distributes conditioning inputs, generated frames and receipts. Weights are obtained separately under their checkpoint terms. [Material provenance](../../../../research/rd-v3/rendering/assets/sources.json) · [Base checkpoint and terms](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/blob/451f4fe16113bff5a5d2269ed5ad43b0592e9a14/README.md) · [ControlNet checkpoint and terms](https://huggingface.co/lllyasviel/control_v11p_sd15_canny/blob/115a470d547982438f70198e353a921996e2e819/README.md)

Start from the repository root, set `MODEL_PYTHON` to the installed diffusion interpreter with access to the two pinned local checkpoints and set `RD_CONTROLS` to the export directory produced by the controls command. Use a new directory so previous model receipts survive retries.

```sh
RD_CONTROLS=$(mktemp -d)
export RD_CONTROLS
bash research/rd-v3/run.sh controls
multiview_output=$(mktemp -d)
bash research/rd-v3/conditioning/multiview.sh "$multiview_output/run"
uv run --script research/rd-v3/conditioning/multiview.py "$RD_CONTROLS" "$multiview_output"
```

To replay the correspondence calculations and contact sheet directly from the checked-in evidence, use the following command. It verifies each input and generated-frame hash without loading the model or starting a GPU session.

```sh
uv run --script research/rd-v3/conditioning/multiview.py --archived docs/rd-v3/evidence/multiview/controls docs/rd-v3/evidence/multiview
```

The comparison verifies the prior input digests and records each projection matrix, geometry and revision identity in the retained controls. The southeast inputs and output are linked through the previous ledger. Files under `controls/` and `run/` retain the three new conditions, the filtered frame, and both available localized images.
