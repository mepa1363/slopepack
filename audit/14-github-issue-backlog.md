# GitHub backlog reconciliation

All recommendations below are drafts. No issues, comments, labels or PRs were created. The audit retrieved issue/PR bodies, states, discussion and PR review records at the baseline. The evidence inventory gives each record’s URL and snapshot fingerprint. [51 issues and 45 PRs](evidence/github-inventory.json) · [Pinned source inventory](evidence/baseline.json)

| Existing work | What is supported | Backlog action |
|---|---|---|
| #1–46 and merged terrain/viewer PRs through #59 | Working CLI, terrain checks, datum conversions, scan alignment and delivery. Synthetic golden and scan recovery tests have clear scoped value. | Extend #44/#45’s validation protocol with independent residential references. The original implementation’s closure is not evidence of survey accuracy. |
| PR #60 | Curated offline comparison and editable deck depth, provenance and saved favourite. | Keep. Attach the cross-slope and tree-keep counterexamples to a follow-on; do not describe this as completed AI brief generation. |
| Closed Phase A #62, #68–70, PRs #84, #86–88 | Portable contract/compiler and synthetic corpus exist. Real public park case verifies source-to-scene transport. | Preserve closed delivery scopes. Add acceptance follow-ups for shared site protection, breaklines and field validation. Reopen any broader release checklist item that treats the public park transport check as residential certification. |
| Closed Phase B #63, #71–73, PRs #89, #91, #93 | Cross-backend parity and a reasonable technical fallback reproduced. | Keep technical decision; add per-class thin-feature coverage, licensed assets and measured-asset visual checks to #78. A new renderer bake-off ticket would duplicate #73. |
| #74–75 closed, PRs #90, #92 | Harness and direct adapter contracts verified offline. | Keep closure scoped to offline contracts. Require authorized live smoke and documented control semantics before promoting either direct adapter. |
| #64/#76 open, PRs #94–96 merged | 72 registered live attempts, 69 returned images, hashes and working blinded packet. | Continue existing #76; add observed extra wall, partial mask coverage, active/occluded feature labels, human scores and invoice reconciliation. Do not rerun the same batch simply to obtain prettier outputs. |
| #77 open | Decision and regression gate exists as an issue. | Keep open. Require ≥3 genuinely held-out sites, per-object veto and cross-view review before broad release. Direct alternatives remain unranked. |
| #65/#78/#79 open | Proposed technical/concept Studio and optional enhancement review. | Integrate the separate local Studio source after a deliberate reconciliation with main. Extend #78 with revision-bound camera and baseline visibility. Keep #79 conditional on #77; no parallel presentation-app rewrite. |
| #66/#80/#81 open | Structured brief and bounded tools, editable alternatives already requested. | Add the patch fixtures, shared validation service, transaction and reproducible failure examples; avoid duplicate “AI designer” issues. |
| #67/#82/#83 open | Optimization and integrated trials already requested. | Add gate evidence, human recognition, task-time comparator and cost-reconciliation criteria to the existing issues. |

## New follow-ups where the existing acceptance criteria are insufficient

1. **Shared existing-feature registry across all revision types** · P0 · proposed follow-up to #68/#69/#80. A keep available in a manual revision vanishes from an exploration revision. Move observation identity, footprint/volume uncertainty and protection into the site baseline. Acceptance and evidence are roadmap A2. [Counterexample](evidence/cross-slope/result.json)
2. **Fail or explicitly authorize full-footprint conflicts before publishing** · P0 · follow-up to #39/#69; reuse #80’s bounded validation. Implement parcel/design-area, deck/ground and protected-region checks for each entry point. Acceptance and evidence are roadmap A3. [Negative controls](evidence/geometry/metrics.json)
3. **Consent-controlled residential reference and discontinuity fixture** · P0 · follow-up to #44/#70 and prerequisite for #83. Independent field instruments, held-out checkpoints, timestamped feature elevations, openings and observed breaklines, with private evidence storage. Acceptance and evidence are roadmap A1. [Physical audit](03-physical-world-reconstruction-audit.md)

The phased work table supplies impact, dependencies, required tests, visual proof and complexity for every proposed change. #76/#77 and #78–83 already contain the remaining product work. [Roadmap](13-remediation-roadmap.md)
