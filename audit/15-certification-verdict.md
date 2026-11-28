# Certification decision

**Overall product readiness — NOT CERTIFIED.** SlopePack can deliver a useful preliminary site pack and measurable design geometry. It has not demonstrated an end-to-end redesign that preserves the identity and constraints of an independently verified residential property.

| Category and weight | Component verdict | Reason |
|---|---|---|
| Physical-world reconstruction · 25% | CONDITIONALLY CERTIFIED for preliminary terrain inspection | Actual residential source transport passed, real public terrain recompiled. Absolute residential reference missing. Abrupt steps are smoothed without breaklines. [Physical findings](03-physical-world-reconstruction-audit.md) |
| Geometry preservation during redesign · 25% | NOT CERTIFIED | Known keep disappeared across design paths, while one image added a foreground wall under an explicit preserve-only brief. [Cross-slope](evidence/cross-slope/result.json) · [Wall mask](evidence/controls/wall-annotation.json) |
| Physical plausibility and spatial constraints · 15% | NOT CERTIFIED | Out-of-parcel grading compiled, and deck/terrain penetration went unreported. [Full negative case](evidence/geometry/metrics.json) |
| Visual realism and aesthetics · 15% | NOT CERTIFIED | Some convincing textures and lighting, sparse authoritative structure and contradictory generated features. Independent human preference data unavailable. [Visual audit](09-visual-quality-evaluation.md) |
| Design quality and instruction adherence · 10% | NOT CERTIFIED | Curated ideas ignore brief content, relighting adds objects. The isolated bounded proposal experiment is promising but is outside the product UI. [Design audit](05-design-exploration-audit.md) |
| Multi-view and iterative consistency · 5% | CONDITIONALLY CERTIFIED for deterministic views and tested edits | Registered geometry renders consistently and scoped deck edits preserve ground. Same-scene generative consistency and chained editing unverified. [Rendering](06-rendering-engine-experiments.md) |
| Performance, UX and cost · 5% | CONDITIONALLY CERTIFIED for local manual workflows | Local browser and delivery timings recorded. No professional task-time evidence or settled cost per accepted still. [UI journey](10-ui-ux-certification.md) |

**Additional component decisions.** Canonical scene architecture — **CONDITIONALLY CERTIFIED** for interchange of supported revisions. Design exploration — **NOT CERTIFIED**. Rendering — **CONDITIONALLY CERTIFIED** for matched technical rendering. AI image generation — **NOT CERTIFIED** for faithful delivery. Spatial fidelity — **NOT CERTIFIED**. Visual quality — **NOT CERTIFIED**. UI/UX — **CONDITIONALLY CERTIFIED** for preliminary manual inspection, editing and comparison. The complete requested AI customer journey remains unavailable.

## Mandatory gates

| Gate | Status | Evidence |
|---|---|---|
| Independent real-world accuracy within disclosed use-specific tolerances | BLOCKED | Independent residential controls and observation inventory unavailable. |
| Source resolution sufficient for represented terrain | FAIL | 1.2 m true step represented as a ramp, maximum measured centroid discrepancy 0.40 m. |
| Immutable-feature preservation in all workflows | FAIL | A 1 m² protected tree footprint was omitted in the exploration export and occupied by the deck. |
| Material dimensions, position and constraint violations disclosed | FAIL | 6 m² outside parcel with no conflict; −0.8 m deck/ground clearance without corresponding warning. |
| Accepted multi-view designs refer to one physical layout | PASS for deterministic registered views; NOT TESTED for accepted generated sets | Six matched cases. No approved provider-generated multi-view design with independent correspondences. |
| Generated imagery cannot overwrite quantities or accepted scene | PASS for examined paths | Source and render manifests bind geometry; archived C3 responses are derivative PNGs; no image-to-engine quantity path found. |
| Meaning of measured, inferred, designed and generated is clear to users | PARTIAL | Terrain source/status visible, but generic deck caveat conceals specific conflicts. No integrated accepted-image UX to assess. |

The proposed weights are retained for a future scored cohort. **No aggregate grade is issued**: no defensible numerical human-quality or field-accuracy scores exist, and two independently demonstrated geometry failures already veto release. Missing results are null in the scorecard. No successful CI count or visual score can reverse the mandatory failure.

**Reconsideration evidence.** Close roadmap A1–A3, repeat the counterexamples across every entry point, deliver a shared editable revision in three calibrated views, and demonstrate professional visual quality and homeowner recognition on genuinely held-out sites. Review optional provider outputs and costs separately, with failed attempts and independent ratings retained. [Traceability](01-requirements-traceability.md) · [Machine-readable verdict](benchmark-results.json)
