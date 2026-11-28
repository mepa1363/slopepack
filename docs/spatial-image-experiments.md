# Offline image experiment harness

The harness verifies the portable scene, design revision, camera, pixel grid
and bytes of each selected render control. The provider interface distinguishes
reference images, an explicit edit mask, native depth and native edges. A
missing or unsupported control produces an error before any dispatch. The
depth validity pass denotes sampled pixels. An edit mask uses its own
`edit_mask` asset.

`DeterministicBaseline` returns the verified RGB bytes. `MockProvider` supports
offline success and failure scenarios. The live adapters are a separate issue.

An external request needs approval for the exact provider, model and selected
upload contents. Create a `Consent` for that request only after receiving
authorization. A dry run validates the request and returns its maximum reserved
charge. It makes zero provider calls. Give repeated trials distinct sample IDs
so caching cannot turn independent trials into a single request.

A run's budget is in integer US microdollars. It persists in `budget.sqlite`
under the experiment directory. Concurrent calls reserve the per-attempt upper
bound before dispatch. An ambiguous failure or a stopped process retains the
reservation until reconciliation. The application rejects a different limit
when reopening the same run. Cancelled attempts can still incur a charge after
dispatch, and their images are never published to the cache.

The cache binds the request and provider identity to verified image bytes.
The attempt log records hashes, model, selected controls, latency,
cost and error categories. It excludes keys, raw prompts, private paths,
and provider response or exception text. Keep experiment directories local.

```sh
uv run pytest -q tests/test_image_experiments.py
```

The tests use synthetic render manifests and PNGs. They cover upload consent,
budget recovery across restarts, cancellation before and during dispatch,
unsupported controls, digest and revision validation, invalid responses,
distinct sample IDs, and the local fallback. The tests involve zero live calls.
