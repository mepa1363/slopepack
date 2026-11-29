# SlopePack Spatial AI roadmap

> **Status: frozen research, outside the MVP gates.** See [MVP.md](MVP.md). Do not extend this before MVP Gate 2 (field validation).

SlopePack owns the accepted terrain, editable design geometry and engineering
checks. Renderers and image providers consume revision-bound outputs through
adapters. Integrate operator Studio and design exploration through the same
accepted scene, validation and publication paths. [Master tracker #61](https://github.com/mepa1363/slopepack/issues/61)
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

## Approved implementation sequence

The integrated design brief adopts deterministic visualization for the residential
milestone. Physical reconstruction, deterministic visualization and structured
design have their own acceptance gates. Phase C qualifies optional image
enhancement only. Retain Three.js and optional Blender Cycles.

| Milestone | Issues and acceptance |
| --- | --- |
| M1 · Safe shared geometry | [#97](https://github.com/mepa1363/slopepack/issues/97) reproduces the 6 m² parcel overrun, 1 m² protected overlap and −0.80 m deck clearance in Studio and applicable delivery paths. Show localized failures and export a valid revision. |
| M2 · Residential digital twin | [#98](https://github.com/mepa1363/slopepack/issues/98), [#99](https://github.com/mepa1363/slopepack/issues/99) and [#100](https://github.com/mepa1363/slopepack/issues/100) supply rights-aware source evidence, stable identity and supported terrain to [#78](https://github.com/mepa1363/slopepack/issues/78). Start [#101](https://github.com/mepa1363/slopepack/issues/101) capture now. Evaluate one consented hillside residence with withheld controls and a frozen feature inventory. The park studies remain source-adapter replay fixtures. |
| M3 · Professional deterministic views | Use #78 and the [parametric landscape object library #107](https://github.com/mepa1363/slopepack/issues/107) to show existing conditions and one manual alternative with matched cameras, licensed assets and measured geometry. Collect professional review. |
| M4 · Structured spatial AI | [#80](https://github.com/mepa1363/slopepack/issues/80) and [#81](https://github.com/mepa1363/slopepack/issues/81) use accepted scene identities, supported geometry, bounded object operations and #97. Produce at least two editable, validated alternatives for a real brief or explain the constraints that make it infeasible. |
| M5 · Integrated Studio | Complete acquisition, inspection and correction, scene acceptance, design authoring, comparison and revision-bound export in #78 and #81. [#83](https://github.com/mepa1363/slopepack/issues/83) covers subsequent contractor trials. |

Review the existing Phase C outputs in [#76](https://github.com/mepa1363/slopepack/issues/76)
and [#77](https://github.com/mepa1363/slopepack/issues/77). Defer additional paid
bake-offs, [#79](https://github.com/mepa1363/slopepack/issues/79) image enhancement
and [#82](https://github.com/mepa1363/slopepack/issues/82) optimization. Treat
provider spending, dataset purchases and private evidence transfers as separate
founder decisions.

Use one PR per actionable issue. Record exact commands, results and evidence
gaps before updating checklists. Keep accepted terrain immutable and engineering
computations in float64 in EPSG:2955 / CGVD2013. Preserve provenance, uncertainty
and pass/fail/unknown results from the check engine. Keep private addresses, raw
scans, credentials and unconsented images out of public evidence.
