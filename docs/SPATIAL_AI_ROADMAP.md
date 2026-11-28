# SlopePack Spatial AI roadmap

SlopePack owns the accepted terrain, editable design geometry and engineering
checks. Renderers and image providers consume revision-bound outputs through
adapters. The offline Studio v0 and its SolidJS exploration continue to run
independently. [Master tracker #61](https://github.com/mepa1363/slopepack/issues/61)
holds the current scope, dependencies and decisions.

## A–C evidence

| Phase | Work | Exit evidence |
| --- | --- | --- |
| [A · Foundations](https://github.com/mepa1363/slopepack/issues/62) | [A1 contract](https://github.com/mepa1363/slopepack/issues/68), [A2 compiler](https://github.com/mepa1363/slopepack/issues/69), [A3 fixtures](https://github.com/mepa1363/slopepack/issues/70) | Golden fixtures verify coordinates, scale, geometry and origin. Two renderers consume the same accepted scene. |
| [B · Renderers](https://github.com/mepa1363/slopepack/issues/63) | [B1 Three.js](https://github.com/mepa1363/slopepack/issues/71), [B2 Blender](https://github.com/mepa1363/slopepack/issues/72), [B3 comparison](https://github.com/mepa1363/slopepack/issues/73) | Reproducible control bundles and an ADR select an interactive renderer and optional offline renderer, with a deterministic fallback and v0 regressions covered. |
| [C · Image providers](https://github.com/mepa1363/slopepack/issues/64) | [C1 harness](https://github.com/mepa1363/slopepack/issues/74), [C2 adapters](https://github.com/mepa1363/slopepack/issues/75), [C3 bake-off](https://github.com/mepa1363/slopepack/issues/76), [C4 decision](https://github.com/mepa1363/slopepack/issues/77) | Independent review of spatial fidelity, quality, reliability, privacy and cost supports an explicit decision. Deterministic-only is a valid outcome. |

B2 can start after A2 and A3 and supply the second-renderer evidence that closes
A. B1 also depends on A2 and A3. C1 can start once A1 and B1 are satisfied. The
full C3 comparison requires B3 and C2. Live experiments require advance
authorization for budget, upload consent and evaluation thresholds.

## Productization approval

The founder reviews A–C evidence and explicitly approves productization before
D–F begin.

| Phase | Work |
| --- | --- |
| [D · Visualization Studio](https://github.com/mepa1363/slopepack/issues/65) | [D1 deterministic preview](https://github.com/mepa1363/slopepack/issues/78) can follow a deterministic-only C4 decision and founder approval. [D2 AI enhancement](https://github.com/mepa1363/slopepack/issues/79) requires a workflow qualified by C4. |
| [E · Editable design](https://github.com/mepa1363/slopepack/issues/66) | [E1 structured brief and tools](https://github.com/mepa1363/slopepack/issues/80) and [E2 editable alternatives](https://github.com/mepa1363/slopepack/issues/81) preserve validation and user acceptance. |
| [F · Optimization and trials](https://github.com/mepa1363/slopepack/issues/67) | [F1 deterministic candidate search](https://github.com/mepa1363/slopepack/issues/82) and [F2 contractor trials](https://github.com/mepa1363/slopepack/issues/83) supply evidence for a v1 decision. |

Use one PR per actionable issue. Record exact commands, results and evidence
gaps before updating checklists. Keep accepted terrain immutable and engineering
computations in float64 in EPSG:2955 / CGVD2013. Preserve provenance, uncertainty
and pass/fail/unknown results from the check engine. Keep private addresses, raw
scans, credentials and unconsented images out of public evidence.
