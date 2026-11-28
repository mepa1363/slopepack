# Controlled image bake-off preparation

The offline runner uses the six verified B3 cases. It derives a 1,024 × 1,024
camera for each case, retaining the pose and vertical projection. The compiler's
accepted surface and design remain bound to the outputs. It renders the square
baseline and recalculates the landmark's pixel and depth on that grid.

Each provider has two conditions. The first uses RGB only. The second uses
RGB and a clay reference. OpenAI additionally receives an explicit alpha mask
in that condition. The mask protects pixels belonging to the renderer's
protected objects. Masks are prompt guidance in that adapter. Evaluate raw
outputs before using the separately tested exact-pixel compositor. Its inputs
are the reference RGB, the candidate and an explicit registered mask.

## Reproduce without external calls

```sh
npm --prefix viewer run build:spatial
out=$(mktemp -d)
uv run python -m tests.image_bakeoff --selection tests/fixtures/spatial/render-bakeoff/scorecard.json --output "$out/plan"
uv run pytest -q tests/test_image_bakeoff.py tests/test_image_experiments.py tests/test_image_providers.py
```

The dry run checks all 72 requests using the two real adapters against a
transport that rejects sends. Three cases and 36 attempts are held out.
There are 24 first-attempt observations if the full plan executes. There
are no automatic retries beyond the three predeclared attempts per
case, provider and condition. The reservation is US$21.60 at the current
adapter cap. Actual charges, latency and quality remain unknown until measured. The
[verified dry-run summary](../tests/fixtures/spatial/image-bakeoff/dry-run-summary.json)
binds to the B3 scorecard without including its reviewer identity map.

## fal.ai experiment

Use `--fal` with the offline command above to validate the fal transport.
The 72 planned requests use Nano Banana 2 and GPT Image 2.6 Flare. Flare's
mask encodes protected pixels in black and editable pixels in white. The
transport sends inline PNGs, requests inline results and disables fal request
storage, fallback and retries. Flare is available for offline preflight only
while an enforceable spending bound is pending. Its reservation is a planning
value. [Nano Banana schema](https://fal.ai/models/fal-ai/nano-banana-2/edit/api)
[Flare schema](https://fal.ai/models/openai/gpt-image-2.6/flare/edit/api)

After approval for the exact synthetic experiment, build the renderer and run
the 36 Nano Banana trials with a local `FAL_KEY`. The runner checks the
advertised US$0.08 per image rate before inference and reserves US$2.88 total.

```sh
npm --prefix viewer run build:spatial
uv run python -m tests.fal_bakeoff_live --selection tests/fixtures/spatial/render-bakeoff/scorecard.json --output lots/c3-fal-run --approve-synthetic-nano-live
```

Use a fresh ignored directory for the first run. A partial run exits with
the count of generated images and preserves its ledger. Use the same
directory with `--resume` in place of `--selection` and its path to send only
untouched trials. An interrupted trial with a dispatch marker is never sent
again. Review billing anomalies before continuing. The ledger distinguishes
estimates derived from response headers and reservations. Reconcile with the
account statement to get actual charges. The review copies omit provider
metadata. Pool both candidates before blind scoring.

## Compare the founder-selected Gemini models

The live C3 matrix compares the original Nano Banana (Gemini 2.5 Flash
Image) with Nano Banana 2, both through fal. The original endpoint's live
pricing API quotes US$0.0398 per image. The second leg caps 36 slots at
US$1.4328. Matching the frozen first leg verifies the input fingerprint of
every synthetic case, condition and trial before live dispatch. The earlier
Flare plan remains reproducible with `--fal`. Use `--fal-gemini` for the new
pair offline. [Gemini 2.5 Flash Image schema](https://fal.ai/models/fal-ai/nano-banana/edit/api)

```sh
uv run python -m tests.fal_bakeoff_live --selection tests/fixtures/spatial/render-bakeoff/scorecard.json --output lots/c3-gemini --compare-with lots/c3-fal-run --approve-synthetic-nano-live
uv run python -m tests.c3_review pack --first lots/c3-fal-run --second lots/c3-gemini --output lots/c3-review
uv run python -m tests.c3_review score --index lots/c3-review/private-index.json --ratings path/to/slopepack-c3-scores.json --output lots/c3-results.json
```

To resume the original Gemini leg, replace `--selection` and its file path
with `--resume` and keep the same output and comparison directories.

Open `review/Review.html` locally. Share only the `review` directory with
the reviewer. It contains the candidates, deterministic references and
protected masks but omits the model mapping. Reviewed scores bind to the
candidate image hashes. Candidate landmark error is measured in fractions
of the image diagonal. Expected occlusion is scored for visibility. It has
no point error when correctly preserved. Raw protected-pixel equality and
exact compositing are reported separately from the visual judgment of
protected outlines. Pixel equality is sensitive to lighting and is not a
semantic mask IoU measurement.

The scorecard keeps failed calls in each denominator. A changed or
uncertain protected outline, wrong landmark visibility or critical geometry
change makes an image ineligible. For actual cost, supply `--billing` with
a JSON object mapping each `model/request_sha256` to its reconciled USD
charge, including failed requests. Account billing and inter-reviewer
disagreement stay null when unavailable.

## Live evidence required

Before live calls, record the founder-approved synthetic inputs, providers,
budget and final thresholds. The initial thresholds are copied from #76
and marked proposed in the manifest. Keep each actual attempt, including
failures, in the denominator. Measure first-attempt usability over the
24 first attempts. Record costs for every attempted call and reconcile
provider usage estimates with billing before calculating cost per accepted
still. Report median and p95 latency and landmark displacement as a fraction
of the image diagonal. Keep development and held-out results separate.

The plan writes a blinded review template, with its identity map in the
operator's matrix. Publish the template with candidate images and baseline
references after generating fresh opaque IDs. Keep the provider and condition
mapping private until independent reviewers submit their judgments. Record
geometry changes, rejected or missing outputs, and disagreement. Any
critical geometry change vetoes acceptance. Quantities and checks continue
to come from the spatial model.

The raw square baseline, masks, case metadata and local evidence remain in
the operator's output directory. The real hillside case is excluded from the
managed-provider plan. See [C3 #76](https://github.com/mepa1363/slopepack/issues/76).
