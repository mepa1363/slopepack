# Managed image adapters

Documentation checked 2026-11-28. These profiles were verified against offline
HTTP fixtures. Verify model availability, retention terms and prices again
before a live experiment.

| Provider and profile | Controls | Standard API pricing used for estimates |
| --- | --- | --- |
| OpenAI `gpt-image-2.6-flare`, Image API edits, medium quality and complexity | Up to two reference PNGs within this profile. An explicit alpha mask is regional guidance. | US$5 per million text-input tokens, US$8 per million image-input tokens, US$30 per million image-output tokens. |
| Gemini `gemini-3.1-flash-image`, Interactions API, 1K PNG, interaction storage disabled | Up to two reference PNGs within this profile. | US$0.50 per million input tokens, US$3 per million text/thinking output tokens, US$60 per million image-output tokens. One 1K image is about US$0.0672 before input and thinking. |

Both adapters take RGB first and accept an optional clay reference. Both require
a 1024 × 1024 output and validate the actual returned PNG grid. Comparison of a
non-square source on a square provider grid needs a registered transform from
the benchmark. Neither API profile accepts native metric depth or native edge
conditioning. The OpenAI mask is an explicit PNG edit region with alpha and
the original frame dimensions. A model can modify geometry outside the mask.

The profiles limit the input to two PNGs under 4 MB each and no larger than
1,024 px on either side, and cap prompt length at 4,000 characters. Gemini
requests an output-token ceiling of 4,096. OpenAI requests one image and fixes
size and quality. Each attempt reserves US$0.30 in the local ledger. Treat
that reserve as an experiment policy. Provider billing and enforcement are
external. Stop on observed overage. Missing usage keeps the reservation
marked as reserved. Usage-based estimates are distinct from final billed cost.

OpenAI's default abuse-monitoring retention is up to 30 days. Availability of
shorter retention varies by model and account. The Gemini paid-tier profile
records the documented 55-day abuse-monitoring retention even with interaction
storage disabled. Use only the assets named in explicit per-request consent.
The adapters use HTTPS to fixed provider endpoints and do not follow redirects.
Manifest logs keep requested and safely reported model IDs separate. A missing
effective model ID stays unknown.

```sh
uv run pytest -q tests/test_image_experiments.py tests/test_image_providers.py
```

The same request passes through the two offline transports. Tests verify wire
payloads, no-contact dry runs, local validation, usage estimates, HTTP errors,
multiple-output rejection and spending reservations. A live smoke test requires
approved budget, consent and evaluation thresholds.

[OpenAI image guide](https://developers.openai.com/api/docs/guides/image-generation) · [OpenAI pricing](https://platform.openai.com/pricing/) · [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data) · [Gemini image guide](https://ai.google.dev/gemini-api/docs/image-generation) · [Gemini Interactions](https://ai.google.dev/api/interactions-api) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Gemini monitoring terms](https://ai.google.dev/gemini-api/docs/usage-policies)
