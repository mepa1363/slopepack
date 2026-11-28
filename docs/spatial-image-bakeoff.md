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
