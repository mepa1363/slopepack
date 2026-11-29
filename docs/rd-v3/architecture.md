# Architecture decision for the next pilot

**Advance a focused mesh editor with reversible design commands and a replaceable raster appearance adapter.** Use SlopePack’s verified site frame, support masks, immutable existing geometry and provenance as the reference. Attach Unmap context and the infinite board to the same revision. Start the next field pilot with the tested Three.js/WebGL2 implementation and L2 materials. Enable L3 where the measured budget and available source detail support it.

A person can draw on the visible ground, review the interpretation, change height and material, inspect a tree, walk the proposed deck, switch alternatives and reopen the same revision. Direct drawing, top view and a live board all produced the known 4 × 3 m footprint. Geo Editor also achieved it after review of the geographic input. The real-property adapter saved a stone deck and a raised wood alternative, restored both exact cameras and revisions from a local file and supported bounded steps on measured ground and the proposed deck. Morning and evening views differed at a fixed camera. A deliberate 0.5 m scan offset triggered mesh-only fallback. This adapter covers one deck workflow. General property editing, command history, board integration and independent field validation remain open. [Homeowner evidence](ws1-canvas/README.md) · [Property receipt](../../research/rd-v3/canvas/evidence/private-replay.json)

~~~mermaid
flowchart LR
  inputs[Licensed sources and local capture] --> align[Registration and support checks]
  align --> site[Immutable SiteModel]
  site --> query[Read-only terrain and confidence]
  site --> history[DesignRevision and reviewed commands]
  canvas[Focused editor, board and optional map] <--> history
  history --> render[RenderRequest]
  site --> render
  assets[Rights-checked appearance] --> render
  render --> raster[Interactive raster]
  render --> offline[Optional offline render]
  raster --> result[Hashed RenderResult]
  offline --> result
~~~

An attachment records its surface, frame and source. Real parcel measurements require the projected reference and explicit vertical datum. Missing coverage, a stale source or failed registration must travel with the result. Appearance adapters may change shading, level of detail and lighting. The command history owns mutations, and the accepted site mesh supplies the surfaces used for measurements. The frozen exchange is a synthetic benchmark profile. The separate property adapter binds its own metric source identity. [Exchange profile](../../research/rd-v3/CONTRACT.md) · [Schema](../../research/rd-v3/exchange.schema.json) · [Reconstruction decision](ws2-reconstruction/README.md)

## Alternatives and scores

**Runner-up:** the same browser canvas with Blender as an optional render worker. Cycles and Eevee rendered the shared PBR asset. The observed glTF light-orientation defect shows why the offline route needs camera, sun and material regressions. A mandatory offline stage adds seconds and a second runtime. Human preference has yet to establish a benefit that justifies making it the default. [Controlled renderer comparison](backend-comparison.md)

| Candidate | Demonstrated advantage | Constraint on recommendation |
|---|---|---|
| Focused browser raster with board | Shared edits, immediate preview, identity after reload, usable fallback, three successful 1080p repeats on the M1 per tested quality configuration | Human and physical mobile qualification pending. Source and mesh detail limit recognizability. |
| Same canvas plus Blender | Deterministic stills, shared cameras, authoring and interchange checks | Additional process, colour and environment differences. Blind preference is unknown. |
| WebGPU with city TSL | Hardware backend and working WebGL2 parcel fallback, measured shader cost | Additional Three revision and shader maintenance. No demonstrated preference or new editing capability. |
| Map as primary editor | Geographic outlines and context | Plan/surface ambiguity under pitch, wall attachment and touch/SDK complexity. Keep optional plan entry with explicit anchor review. |
| Blender as primary authoring surface | Accurate mesh authoring and exchange | Viewport operator works. Homeowner boarding, review and navigation have not been qualified in that UI. |
| Babylon or Cesium | 100 Babylon CPU mesh picks and Cesium ENU/ECEF round trips verified | Numerical probes do not establish an editor or rendering advantage. [New measurements](evidence/baseline/alternative-engines.json) |
| Splat-first or image-first design | Captured texture or synthetic appearance may help illustration | Rejected registration, occlusion contamination and invented features disqualify spatial authority. [Hybrid evidence](../spatial-canvas-rd/hybrid-reconstruction.md) · [AI failure](evidence/local-enhancement/assessment.json) |

The retained v2 scores were 4.00/5 for the focused browser and board, 3.80 for mandatory Blender, 3.35 for the map-integrated editor and 2.95 for Blender authoring. The weights were ease 30%, fidelity 25%, extensibility 15%, performance 10%, integration/maintenance 10% and licensing/cost 10%. They are engineering judgments based partly on scripted tasks. A one-point ease change moves the total by 0.30, exceeding the lead over Blender. V3 adds empirical timings, source failures and transport checks. Human ease ratings are pending. [v2 scorecard and individual dimensions](../spatial-canvas-rd/decision-record.md)

**WS3 weighted total withheld.** Its weights are geometry preservation 30%, realism 25%, interactive performance 15%, UX 15%, maintenance 10% and infrastructure cost 5%. The public controls support geometry preservation and laptop performance. Blind realism and homeowner usability have sample size zero. Physical-device fallback and absolute residential accuracy are open. Real-facade registration, tree heights and splat placement failed or lack required controls. Incremental API spend was $0 for these runs. Production hosting, staffing and capture cost were unmeasured. [Acceptance results](integration.md) · [Blind study form](ws3-rendering/rate.html)
