# SlopePack Studio v0
## Product, UX & implementation specification
**Agent handoff · 27 November 2026 · Revision 3 (30 November 2026)**

**Mission:** Turn a Calgary property address into a defensible site model, visually editable landscape alternatives, and a client-ready feasibility pack — without using a terminal or QGIS in the normal workflow.

**Release decision:** Expand the existing CLI-first v0 into a local-first, desktop-browser studio. Preserve the Python computational engine and portable read-only pack. Do not build a hosted SaaS product in this release.

**Primary user:** Landscape, hardscape or retaining-wall contractor preparing a preliminary concept and quote. **Secondary user:** Homeowner reviewing a shared, read-only proposal. **Operator:** Founder or trained contractor handling optional scan controls, QA and source exceptions.

**Success:** A contractor can create a project from an address, inspect the site, optionally refine it, draw two alternatives, compare them and deliver a pack in no more than three hours of human effort per lot. Measure the time in real pilots; it is a target, not a demonstrated result.

### Agent operating contract
- Read `CLAUDE.md`, `docs/SPEC.md`, all relevant ADRs, schemas and tests before coding. Use the current main branch as source of truth for implemented contracts; record the checked commit SHA in the implementation plan.
- This specification supersedes the original v0 exclusions for an app and visual design editing only. Accuracy, provenance, CRS, datum, performance, privacy and test requirements remain binding.
- One scoped issue/PR per slice. Write exact-answer tests first; run existing CI and new browser tests. Seek approval for new dependencies as required by CLAUDE.md. Document schema, geodetic and security decisions in ADRs. Never silently change engineering algorithms to fit the UI.
- Do not treat sample figures or layouts in this document as measured site data, legal rules or finished engineering drawings. Where data are missing, use unknown, not a fabricated number.

### Reading map
| Section | Purpose |
|---|---|
| 1–2 | Scope, journey, navigation and interaction model |
| 3–7 | Screen requirements and wireframes: projects, site, capture, design, compare, deliver |
| 8–10 | Design system, architecture, API, state and safety |
| 11–12 | Delivery backlog, test and certification protocol |

**Baseline reference:** https://github.com/mepa1363/slopepack (main; last reviewed CI commit `7244bed45bb881879bcbe07e3c97f9ee0e84ab3d`). A repository review is not field certification.

<!-- PAGE -->
# 1. Scope and journey
## Product boundaries
| In v0 | Deferred |
|---|---|
| Local projects; address/parcel resolution; terrain acquisition; 3D, plan, section and measurement tools | Accounts, payments, hosted processing, collaboration and homeowner self-service ordering |
| Scan import, alignment, checkpoints and QA; manual terrain-aware terrace/wall editor; protected areas | Native phone capture, automated photogrammetry, AI-generated designs, furniture/plant libraries, photorealistic rendering |
| Option comparison, preliminary rule screening, takeoff and client presentation; PDF/DXF/GIS exports | Structural engineering, full stormwater simulation, construction approvals, detailed cost optimization, new cities |

## Journey and inputs/outputs
| Stage | User input/action | System result / next decision |
|---|---|---|
| J1 Create | Address or parcel ID; name; confirm parcel | Resolved site and coverage; start build or correct parcel |
| J2 Understand | Layer toggles, probe, measure, section | Terrain, source confidence, constraints and saved measurements |
| J3 Refine (optional) | Metric scan, metadata, ground controls, checkpoints or alternate DEM | Accepted or rejected alignment; candidate/fused surface; QA and uncertainty |
| J4 Design | Draw terraces, walls, keep areas; set grades; duplicate option | Validated option geometry and current design preview |
| J5 Evaluate | Recalculate; compare alternatives; inspect findings | Checks, volume ranges, takeoff, rule status and unresolved items |
| J6 Deliver | Select alternatives, client notes, export formats | Revision-specific client viewer, PDF, DXF, GIS and manifest |

## Nonlinear flow and recovery
Users can skip capture, return to any earlier stage and reopen the project after restart. Preserve the last successful artifact, mark it stale when dependencies change, and do not confuse it with current results. Errors appear in context with retry, fix input or return actions. Do not discard design alternatives when terrain is updated; revalidate them against the new surface and explicitly flag affected levels, checks and packs. A project can be useful as an existing-conditions-only pack without a design.

## Critical product constraints
- Site model is preliminary and not a legal survey. Building geometry derived from a footprint is schematic; no invented heights, foundations or trees presented as measured. No claim of permit approval, drainage certification or structural adequacy.
- Preserve metric units and working EPSG:2955 / CGVD2013 for Calgary. Use local origin for display, not as the persisted project coordinate system. Keep the explicit vertical datum guard and uncertainty model.
- Read-only client view is intentionally separate from authoring. Client sees assumptions and limitations, not credentials, local paths, raw scans or operator-only metadata.

<!-- PAGE -->
# 2. Workspace and navigation
## Global shell (desktop-first)
```text
+--------------------------------------------------------------------------+
| slopepack. / Hillside residence       Saved   [Recalculate] [Deliver]   |
| Projects | Site | Design | Compare | Deliver        [Advanced]       |
+-----------+-------------------------------------------+------------------+
| Context   |  3D / Plan / Section     [Fit] [North]     | Inspector        |
| layers or |                                           | Selected item    |
| tools     |           Spatial canvas                  | Values / units   |
|           |                                           | Evidence / QA    |
|           |                                           | Actions          |
+-----------+-------------------------------------------+------------------+
| Section drawer / job progress / validation message (when relevant)       |
+--------------------------------------------------------------------------+
```
**Layout:** At desktop widths around 1440 px, reserve about 220–260 px for the left rail and 280–340 px for the inspector; canvas flexes. Header 56 px, workspace tabs 44 px, toolbar 40 px, bottom status ~28 px. Use collapsible rails on smaller screens and a resizable section drawer; no fixed-size viewport assumptions. At 1024 px collapse one rail by default. Phone authoring is not required; read-only delivery must work at 375 px.

**Navigation:** Projects opens library; Site is the first workspace after a build. Capture, Design, Compare and Deliver are direct tabs; Compare is disabled with an explanation when there are no checked alternatives. A single checked option may be inspected without comparison. Show readiness, not fake percentages. Active project, active option, layer visibility and camera/selection persist locally as UI preferences; selected object survives view switches where possible.

**Revision 2 (30 November 2026), owner-approved deviation from the original section 2.** The workspace now follows a guided flow instead of six peer tabs.
- **Steps:** The tabs are Site, Design, Compare and Deliver. Projects is reached from the brand and **All projects**. Capture is no longer a tab.
- **Capture moved to Advanced:** Capture and QA is reached from an **Advanced** menu in the header as **Improve terrain (scan, checkpoints, City DEM)**. The same menu holds **Rebuild terrain from source**, **Load options file edited in QGIS** and, when needed, **Prepare for Studio**. This deviates from the original rule that Capture is a direct tab. The S03 content, gates and acceptance criteria are unchanged. Scan-refined terrain still cannot be shared.
- **One next action:** A single primary button names the next step (New project, Finish setup, Prepare for Studio, Start a design, Run checks, Create client pack, Download client pack). Compare and Deliver keep their disabled-with-reason behavior.
- **Reconnect:** A missing or lost launcher session shows **Reconnect to Studio**. It is never shown as an empty library.
- **Command-line lots:** They show **Prepare for Studio** ([ADR 0020](adr/0020-adopt-cli-lots.md)). Compare, Deliver and Improve terrain collapse secondary detail behind counted sections.
- Accuracy, provenance, datum and status rules are unchanged. Only navigation and wording changed.

**Revision 3 (30 November 2026), owner-approved addition: the homeowner track.** Decisions are in [ADR 0021](adr/0021-homeowner-track-and-unfrozen-scope.md) to [ADR 0027](adr/0027-photo-and-scan-reconstruction-boundary.md); the phases are in [HOMEOWNER_PLAN.md](HOMEOWNER_PLAN.md). Nothing below is built yet.
- **Primary users:** for this track the homeowner is a primary user, not only a secondary reader of a shared proposal. The contractor path is unchanged.
- **Deferrals lifted, in part:** the deferral of furniture and plant libraries is lifted for the parametric object library (ADR 0023). The deferral of AI-generated designs is lifted for structured operations only (ADR 0025): a model may propose typed edits, and the engine checks them. AI-generated images, photorealistic rendering and automated photogrammetry stay deferred.
- **House massing:** shown only when its height comes from the federal DSM minus DTM (ADR 0022). It is labelled `inferred`, with sigma and the acquisition date. This replaces "no invented heights" for that case only. A height with no such source stays unknown. Trees are candidates the user confirms.
- **Photos:** allowed for the overlay only (ADR 0026). The overlay is labelled illustrative. Photos never change terrain, never enter checks and never go into client packs.
- **No metric inference from photos.** Photo-only reconstruction has no metric scale (ADR 0027).
- **Desktop first.** Phone layouts for this track come after the desktop gates.
- Accuracy, provenance, datum and status rules are unchanged.

**Spatial controls:** 3D orbit, pan, zoom, reset/fit and north indicator; plan is orthographic north-up; section uses a user-drawn line and chainage/elevation axes. Shared selection, option and probe are synchronized across views. Do not exaggerate vertical scale by default; if enabled, label multiplier and keep all calculations true-scale. Scale bars must be derived from camera/plan scale, not decorative. Prefer event-driven render and reuse WebGL resources.

**Editing conventions:** Escape cancels current gesture, Enter completes valid drawing, Delete requires confirmation for destructive geometry deletion (or undoable deletion), Ctrl/Cmd+Z and Shift+Ctrl/Cmd+Z undo/redo. Keyboard shortcuts must not intercept text inputs. Show hover, selection handles, snap hints and invalid geometry visibly. Never rely on color alone. Autosave committed edits; show Saving / Saved / Save failed with retry. Do not save incomplete drawing gestures as valid options.

**Universal inspector:** Name, geometry, numeric value and units, provenance, source/date, status, uncertainty and reason. Details can expand to technical metadata. Job panel shows actual step, elapsed time, cancel/retry, recoverable error and last successful result.

<!-- PAGE -->
# 3. Projects and site acquisition
## S01 — Project library / create
```text
+--------------------------------------------------------------------------+
| slopepack.                               [New project]                  |
| Projects   [Search projects...]                                          |
| Hillside residence | Calgary | Site ready | 2 options | [Open]           |
| West yard          | Calgary | Build failed          | [Retry]          |
+--------------------------------------------------------------------------+
| NEW PROJECT                                                              |
| Project name (optional)    [____________________]                        |
| Address / parcel ID        [____________________] [Find]                 |
| Matching parcels           [candidate list]   [map + boundary preview]  |
| Terrain coverage           [resolution | date | source | limitations]   |
| [Cancel]                                          [Build site model]    |
+--------------------------------------------------------------------------+
```
**Inputs:** Address or parcel ID, optional name, explicit candidate selection. Support typed full addresses and disambiguation; do not require autocomplete service. Use current Calgary source adapter. Parcel preview is vector map with building outline; a basemap is optional and must have appropriate licence/attribution. Allow a parcel override, not arbitrary survey boundary editing. If parcel resolution returns no candidates, preserve input and offer correction/retry.

**Behavior:** Resolve before building. Display coverage when available, source name, resolution, acquisition date, coverage gaps and licence attribution. Confirm the correct property, then start DEM download, clip, derive and base pack. Show each step and cached/complete/error states. Permit optional manual City 20 cm DEM import with explicit datum/CRS metadata and source confirmation. Never silently substitute DEMs or mix vertical datums.

**Output:** Existing lot directory and `project.yaml`, `work/site.json`, `raw/dem/`, `work/dem_sources.json`, clipped DEM/mask/provenance, derived terrain and base pack data. Project library uses a local index or safe directory discovery; persist stable opaque IDs and timestamps. Reopen existing CLI projects. Import/rebuild without losing existing artifacts. Archive/delete only with explicit confirmation; no arbitrary directory deletion.

## Acceptance criteria (S01)
- The first screen of a new project is one address box ("Home address", button **Find my yard**, "Calgary addresses only for now"); the project name is an optional collapsed field. Validation and error states are unchanged. (P1b)
- A fixture-backed address resolves, the user confirms the parcel and reaches Site without CLI steps. Ambiguous addresses require selection; no-match and unavailable coverage show actionable errors.
- Cancel or interrupt a job, restart the app, then retry without corrupting last accepted artifacts. Reopening the same project restores its state and skips unchanged steps using existing hashes.
- Unsupported or mismatched datum blocks the affected build with clear explanation; a missing optional Township key is explained and does not invent a DLS identifier. Where the existing engine requires the key, expose remediation rather than silently bypassing it.
- Project library contains no public real-address fixtures or credentials. New projects are stored under the configured local root.

<!-- PAGE -->
# 4. Site intelligence and field capture
## S02 — Site workspace
```text
+-----------+------------------------------------------+-------------------+
| Layers    | 3D [Plan] [Section]    [Fit] [North]      | Site summary      |
| Terrain   |                                          | Elevation range   |
| Contours  |      true-scale terrain + boundaries     | Slope / lot area  |
| Flow      |      probe point + section line          | Source + date     |
| Parcel    |                                          | Estimated sigma   |
| Building  |                                          | Inferred areas    |
| Spots     |                                          | [View evidence]   |
+-----------+------------------------------------------+-------------------+
| [Measure distance] [Measure area] [Elevation difference] [Draw section] |
+--------------------------------------------------------------------------+
```
**Inputs/outputs:** Base or explicitly accepted fused surface; layers, clicked points and saved section endpoints. Show elevation range, slope summary and parcel area only if derived from a documented method; clearly label coverage/exclusions. Probe elevation, slope, source, date, status and uncertainty. Measure plan distance/area and vertical difference separately; show units, point references and uncertainty (or unknown). Save named measurements/sections as project annotations, never survey observations. Flow arrows represent modeled terrain flow, not certified drainage or flood predictions.

**Visualization:** Retain current Three.js heightfield, contours, slope shading, flow, outlines and spots. Homeowner track (P1b, built): house, tree and fence massing in 3D, from `pack.structures` only (see SPEC.md). Estimated items are hatched and labelled with value ± sigma and the acquisition date; the Site inspector has a House and trees card with the stale note and a "confirm your eave height" field; the layer panel has House, Trees and Fences toggles. When heights are unknown only the outline and the reason are drawn. Schematic house massing is labeled illustrative. Display measured vs inferred ground distinctly, dashed inferred contours and source legend. Unsupported cells remain gaps; do not draw invented surfaces. Section draws existing and optional design grade with correct chainage, gaps and source status. Support visible-layer toggles and accessible legends.

## S03 — Capture and QA workspace
```text
+--------------------------------------------------------------------------+
| Refine site model       [Import scan] [Import DEM] [Add checkpoints]      |
| Scan metadata & confirmed controls     | Base / fused comparison         |
| [Scan preview]          [Map preview]  | Fit RMS, overlap, QA residuals   |
| Pair 1  / Pair 2 / Pair 3 ...           | Field QA: not verified          |
| [Auto fit] [Manual pairs] [Run QA]      | [Accept surface] [Keep base]    |
+--------------------------------------------------------------------------+
```
**Workflow:** Select supported metric scan file and metadata (units m, gravity aligned, Y/Z-up, acquisition, source, horizontal/vertical sigma, ground-only flag); require classified ground input for non-ground scans. Collect confirmed hard-ground polygons and optional independently confirmed wall planes, GPS seed or manual point pairs. Reuse the ADR 0012/0013 fit and preview; do not allow scale or tilt. For manual fit require ≥3 distinct, spatially spread pairs; reject RMS above 0.10 m or unobservable pose. Registration quality is separate from absolute QA. Accept surface only after existing fusion gates pass; show base/scan/feathered/inferred masks and preserve base raster.

**QA:** Import existing supported absolute checkpoint CSV or relative tape data with measured anchors/bearings. Show signed bias, RMS, 95th percentile, number and class of observations. For independent scan validation require at least five held-out scan-measured points and p95 ≤0.10 m; existing QA gates apply. No auto calibration: explicit consent, separate evidence and no reused validation points. Failed/unknown field QA remains visible on downstream results. Photos may be attached as reference only; no metric inference from photos in v0.

**Acceptance:** Probe and section match Python fixtures; invalid scan metadata, flat/ambiguous fits, poor residuals and missing checkpoints surface meaningful statuses. Failed fusion never overwrites accepted base or silently replaces active surface.

<!-- PAGE -->
# 5. Visual design studio
## S04 — Author alternatives (core addition)
```text
+--------------------------------------------------------------------------+
| Existing | Option A | Option B | [+ New] [Duplicate] [Undo] [Redo]        |
+----------+-------------------------------------------+-------------------+
| Select   | Plan / 3D / Section      Snap: On         | Lawn terrace      |
| Terrace  |  +---------------- HOUSE -------------+  | Surface: Lawn     |
| Wall     |  +------------------------------------+  | Level: 1121.80 m  |
| Keep     |       PATIO                               | Area: 64 m2       |
| Measure  |  o======== selected TERRACE =========o   | Wall: calculated  |
| Section  |  o===================================o   | [Delete] [Apply]   |
+----------+-------------------------------------------+-------------------+
| A–A' section: existing dashed / design solid / cut & fill shading        |
| Draft saved • Checks stale                        [Recalculate checks]  |
+--------------------------------------------------------------------------+
```
**Model:** A/B/C or uniquely named option IDs supported by current schema; explicit active alternative. New creates empty draft, duplicate creates a deep copy with stable new IDs, rename/delete affects only selected option. Existing terrain is immutable. Keep areas are global where supported by current contract; if per-option keep areas are needed later, require an explicit schema ADR. Empty options can persist as UI drafts but cannot be passed off as valid engine input.

**Drawing:** Author geometry in north-up plan, with live 3D/section preview. Click vertices, close polygon, drag handles, insert/delete vertices; line drawing for walls. Snap to parcel/terrace vertices and segments with screen-space tolerance and projected coordinates. Show snap target, dimensions, invalid geometry and out-of-parcel warning; require review of out-of-bound designs, never imply a setback check. Keep areas use house/deck/tree/other types. Terrace surface enum lawn/patio/bed. Wall type block/boulder/timber. No stairs, plant/furniture library or arbitrary sloped surface tools in v0; schematic stairs in early concepts are not implemented objects.

**Levels:** Show absolute CGVD2013 elevation, and optional relative offset from an explicitly selected known reference. Store only absolute levels in GPKG. Provide typed numeric input, increment controls and pick existing height as seed (with source/uncertainty). Display wall heights as derived read-only; do not accept invented height overrides. Preview is draft, not a fresh check result. Design calculations use Python as authority; reuse viewer designHeightAt for visual preview only and test parity.

**Validation:** Server validates CRS EPSG:2955, valid 2D geometries, nonempty features, same-option terrace overlap ≤0.01 m2, walls ≥0.25 m length and within 0.25 m of same-option terrace boundary. Never silently repair geometry or shift levels. Refuse unsaved external QGIS edits (`-wal`). Return all issues with layer, feature ID and fix hint; highlight them in canvas. Preserve invalid draft locally separately from the last validated engine input.

**Commit:** Atomic validated GeoPackage writer; map UI stable IDs to feature IDs. Recalculate using current accepted surface and rules; check revisions must match. Undo/redo applies to committed edit commands; restore dirty state after restart. Cancel incomplete gestures safely. Show stale values only with prominent revision label and prevent their export as current.

**Objects (homeowner P2, built; ADR 0023):** The Design left rail has a Place panel with the five objects (Deck, Pergola, Fire pit, Planting, Fence). With an option chosen, pick one and click the 3D yard to place it (a fence: press where it starts and drag to where it ends; a short drag is a click). Drag an object to move it; drag the round handle at its long end, or use Turn left and Turn right, to turn it; Delete removes it. There are no typed numbers: every size is an engine default and the card says so. Placed objects are opaque and labelled "designed by you", unlike the hatched inferred items. Each edit is one job (`POST/PUT/DELETE /projects/p/objects`) that rewrites the design, runs the checks and prepares the preview in one transaction, so the Placed objects card in the inspector always shows engine values (value with sigma or range) and every check as pass, fail or unknown with its reason. A check on a placeholder rule shows `unknown`, the word "placeholder" and the indicative result. Studio computes none of these numbers. Escape stops placing. On a phone the library is in the tools drawer.

**Acceptance:** Create two alternatives visually with no terminal/QGIS; edit a polygon and grade, duplicate, undo/redo, reopen; invalid overlap and wall placement blocked. Exact synthetic cut/fill and wall checks equal engine output, independent of UI camera or display scaling.

<!-- PAGE -->
# 6. Analyze and compare
## S05 — Feasibility workspace
```text
+--------------------------------------------------------------------------+
| Compare alternatives     [A] [B]     [Recalculate]    Results: Current    |
|       OPTION A                    OPTION B                               |
|       [3D thumbnail]              [3D thumbnail]                         |
| Metric                 A                    B                            |
| Cut (bank)             value [low–high]      value [low–high]             |
| Fill (bank)            value [low–high]      value [low–high]             |
| Wall height / length   value + uncertainty  value + uncertainty          |
| Permit screening       Review / reason      Review / reason              |
| Drainage               Unknown / reason     Unknown / reason             |
| [Select option A]       [Inspect finding]    [Select option B]            |
+--------------------------------------------------------------------------+
```
**Inputs:** Accepted surface revision, validated alternative geometry and rule pack. Call check once per relevant revision, reuse `checks.json` and normalized `options.json`. Show single-option inspection when only one valid alternative. Use consistent comparison basis (same accepted terrain, rules and method); if not, block comparison or rebuild.

**Results:** Usable terrace area by surface (define net of keep areas, not all lot area), bank cut/fill volumes and low/high ranges, total retaining-wall length and max retained height, combined wall screening, material takeoff (block courses, base gravel, backfill when supported), drainage finding and explicit not-checked items. Use existing Quantity schema, no separate browser formulas for engineering results. Show unknown values as unknown with reason, never zero. Render units and rounding based on uncertainty, retaining original values internally. Volume ranges are not procurement guarantees; swell/compaction and contractor-specific assumptions are not included by default.

**Interaction:** Sort/select options, inspect each metric and its evidence; clicking a wall or drainage finding highlights relevant geometry if location exists. If backend provides only aggregate result, explain that location is unavailable instead of fabricating a marker. Show actual rule source/status: confirmed, default, placeholder. A default threshold may support a preliminary warning, not a verified compliance pass. Distinguish pass/fail/unknown engine states from visual “review required” label. Explain combined walls may trigger screening even if each is below a threshold.

**Decision summary:** Deterministic comparison of current results only (e.g. less cut, more terrace area), with uncertainty overlap caveat. No recommendation of a safe or compliant design from incomplete data. No AI dependency, no invented dollar costs. Optional user-entered note is not engineering evidence.

**Acceptance:** Values agree with engine JSON, ranges and status remain visible, missing data and stale results cannot masquerade as pass. Verify fixture of two walls close enough to combine, uncertain drainage and cut/fill overlap. Click finding and verify exact associated feature or honest unavailable state. No universal compliance badge.

<!-- PAGE -->
# 7. Deliver and homeowner presentation
## S06 — Delivery workspace
```text
+--------------------------------------------------------------------------+
| Project delivery                          Revision R12 / Checks current |
| [Client presentation preview]        | Alternatives: [A] [B]             |
|   Hero: 3D proposed concept          | Selected: B                        |
|   Site facts / comparison / section  | Contractor name + optional notes  |
|   Assumptions and limitations        | [x] Interactive viewer             |
|                                      | [x] PDF [x] DXF [x] GIS            |
|                                      | [Generate pack] [Open folder]      |
+--------------------------------------------------------------------------+
```
**Inputs:** Selected current alternatives or existing-only pack, optional contractor name/logo and client-facing note, selected formats. Preview before export; no arbitrary removal of essential limitations, provenance or uncertainty. Check export dependencies and refuse stale data; if an option is invalid, offer correction or explicit existing-only export. Unknown feasibility is allowed in preliminary exports, with clear warning and acknowledgement, not hidden or relabeled as approval.

**Outputs:** Existing `pack/index.html` and binary sidecar, `sheet.pdf` (letter landscape), `site.dxf` (real project CRS), GeoJSON EPSG:4326, GeoPackage EPSG:2955, CSV and other existing data exports. Add a revision manifest with source/option/rule fingerprints, generated date, QA state, files and hashes. Create an immutable delivery snapshot (never mutate a published pack), export to user-selected safe location or zip, show size and status. Existing pack targets remain ≤2 MB without scan and ≤15 MB with scan; measure the actual artifact and flag oversize.

**Client mode:** Read-only, mobile responsive, no edit or alignment controls, no operator job logs. First view is the selected concept in 3D with Existing / alternatives toggle; plan and section accessible; concise comparison, key quantities with ranges, explanation of assumptions and preliminary limitations. Simple controls for orbit/zoom/reset, accessible touch targets. No login in v0. Keep source dates, confidence and necessary data attribution visible. Schematic terrain/structure styling not a photorealistic promise. Do not include original scans, private checkpoint coordinates or other unnecessary sensitive content in a shared bundle; verify exact export contents. If a scan-derived surface cannot be sanitized, disable sharing of that variant pending review.

**Delivery transport:** Local export is mandatory. Existing spec proposes manual S3/CloudFront signed links; keep optional and operator-managed, not automated hosting in v0. Serve HTML and sidecars via a local preview or approved static host; do not assume file:// works with fetch. Private sharing requires a real access-control/expiry strategy for all assets; no public upload by default.

**Acceptance:** Generate same-revision PDF, DXF and GIS; inspect PDF print at letter landscape; open DXF in CAD/QGIS at correct coordinates; round-trip GIS CRS and key attributes. Open mobile client preview at 375 px; verify no editing, no raw scan/local path leakage, no console errors, data/limitations visible and alternatives work. Test stale/rejected export and existing-only delivery.

<!-- PAGE -->
# 8. Visual design and component system
## Direction: professional spatial studio
Use restrained architectural styling, spacious canvas and compact technical controls. The interface should feel like a practical drawing workspace rather than a consumer inspiration gallery. Screen mockups in sections 2–7 define layout and hierarchy, not pixel-perfect final assets.

| Token | Value | Use |
|---|---|---|
| Forest | #244B3D | Primary actions, active workspace |
| Canvas | #F4F5F0 | Application background |
| Ink | #29332F | Primary text |
| Terrain | #8FAF83 | Neutral natural ground |
| Stone | #D9C6A2 | Patio / hardscape |
| Proposed | #33775B | Proposed grade line / selected design |
| Cut | #BD855F | Excavation (pattern + legend) |
| Fill | #7297AD | Fill (pattern + legend) |
| Inferred | #9CA39D | Uncertain/inferred ground (hatch/dash) |
| Review / fail | #D4A34B / #BD4D45 | Warning / failed check with icon and label |

**Typography:** Geist or Inter if available and licensed, system sans fallback. Body 14–15 px, controls 13–14 px, labels 12 px, headings 20–24 px, tabular figures for measurements. 4 px spacing base, 8/12/16/24 px standard rhythm, 6–8 px corner radii, subtle separators, no excessive cards. Use darker semantic text colors as necessary for contrast; swatches are not guaranteed text contrast pairs.

**Reusable components:** AppShell, WorkspaceTabs, ProjectCard, JobProgress, SpatialViewport, ViewSwitcher, MapToolbar, LayerPanel, Legend, ProvenancePopover, QuantityValue, Inspector, GeometryEditor, SectionPlot, OptionSwitcher, FindingList, ComparisonTable, ExportPanel, ClientViewer, ErrorBoundary and EmptyState. Component names are proposals, not current repository exports.

**Accessibility:** WCAG 2.2 AA target for controls and text; keyboard navigation, visible focus, descriptive accessible names, non-color encoding, screen-reader-friendly tables and numeric alternatives to canvas. Minimum 44 px touch controls on client view. Provide keyboard-accessible numeric editing and a feature/coordinate list as an alternative to precise pointer drawing. Use reduced-motion preference. Do not rely on hover on touch devices.

**Visual quality gates:** Review 1440×900 desktop, 1024×768 compact desktop and 375×812 client screenshots. Check contrast, clipping, readable legends, no overlapping panels, no scroll traps, obvious active option, units and uncertainty. Test missing/long addresses, long rule reasons, high-DPI and WebGL context loss. Use one consistent synthetic demo lot throughout screenshot tests; never ship real addresses or invented data disguised as evidence.

<!-- PAGE -->
# 9. Technical architecture and contracts
## Local-first architecture
```text
Browser Studio (TypeScript / Vite / Three.js)
   | JSON API / bounded file upload / job status
Local Python service (proposed FastAPI, approval required)
   | project-scoped orchestration / safe paths / revision checks
Existing slopepack Python modules and CLI entry points
   | resolve -> dem -> clip -> [fuse] -> derive -> check -> package
Local lots/ storage + existing work/ raw/ pack/ project.lock
   | immutable revision snapshot / sanitized client pack
Read-only browser viewer + PDF / DXF / GeoPackage / GeoJSON / CSV
```
**Implementation approach:** Add a `studio/` authoring frontend or separate entry point; keep `viewer/` portable. Extract reusable rendering/probe/section/alignment modules with tests before changing behavior. Prefer existing Vite/TS/Three.js to a new framework unless justified. Proposed `src/slopepack/studio/` API and `slopepack studio` launcher; preserve existing CLI behavior and documented dependency approval. Start on loopback by default, open browser locally, use a random session credential and origin/host validation for state-changing calls. No hosted server or external auth required. Use same-origin production serving; dev proxy only. Do not expose secrets to UI, logs or pack.

**Repository integration:** `project.py` paths and hashes; `sources/` for network data; `steps/resolve.py`, `dem.py`, `clip.py`, `derive.py`, `fuse.py`, `qa.py`, `check.py`, `package.py`, `exports.py`, `dxf.py`, `sheet.py`; `options.py` / `design.py` / `checkschema.py` / `packschema.py` / `provenance.py` / `rules_model.py`. Actual function signatures must be checked before implementation. `viewer/src/main.ts`, `scene.ts`, `pack.ts`, `probe.ts`, `options.ts`, `alignment.ts` are reuse candidates; avoid duplicating existing domain logic.

## Proposed persistence / revision model
| Record | Fields / invariant |
|---|---|
| Project | Opaque id, name, local lot ref, timestamps, active surface and revision; original project.yaml remains canonical engine config |
| Draft | Versioned design JSON, stable option/feature IDs, units, EPSG:2955, explicit vdatum, revision, edit history; not an engine-ready file |
| Validated design | Atomic options.gpkg + ID mapping, revision/hash; only successful validation can replace engine input |
| Surface | Base/fused identity, raster/mask/provenance hashes, source metadata, acceptance and QA state |
| Checks / pack | Surface + geometry + rule + relevant code/config fingerprints; current/stale status, timestamp, artifact references |
| UI state | View, camera, active option, panel widths, saved measurements/sections, selected layer visibility; not authoritative calculations |

**Geometry transfer:** API JSON uses GeoJSON geometry structures with explicitly declared projected EPSG:2955 coordinates (not RFC 7946 interchange GeoJSON). Prefer named `geometry_projected` plus `crs`/`vertical_datum`. Convert only at the UI local-origin boundary, once, in float64; export RFC 7946 GeoJSON only as WGS84 per existing engine. Never treat local float32 display geometry as persisted absolute coordinates.

<!-- PAGE -->
# 10. API, jobs, state and safeguards
## Proposed versioned API (implementation contract)
All routes below are proposed, under `/api/v1`; use project id `p` and job id `j`. Use explicit JSON schemas, typed models and safe artifact IDs; return 201 for created resources and 202 for queued jobs. Adapt exact field names to existing schemas with tests.

| Endpoint | Purpose / key payload |
|---|---|
| GET /projects; POST /projects | List; create name/address or parcel ID; return project id and revision |
| GET /projects/p | Project, step status, revisions, artifact descriptors and QA |
| POST /projects/p/resolve | Resolve candidates, then confirm selected parcel; return candidate/coverage or job |
| POST /projects/p/jobs | Start allowed type: build, derive, fuse, qa, check, package; typed parameters and expected revision |
| GET /jobs/j; POST /jobs/j/cancel | State, step, messages, result/error; request cancellation |
| POST /projects/p/uploads | Allowed file role, safe server file ID, size/hash; metadata or scan files |
| GET /projects/p/surfaces; PUT /projects/p/active-surface | Inspect base/candidate; explicit acceptance of eligible surface and expected revision |
| GET /projects/p/draft; PUT /projects/p/draft | Versioned geometry and IDs; optimistic revision check; autosave draft |
| GET /projects/p/design; POST /projects/p/design/ops | Yard Designer op log (ADR 0030): the base draft, the committed ops and a cursor; append design ops at an expected revision (409 `stale_revision` with `current`), `base_cursor` for undo and redo. Does not run checks (they report `stale`) |
| POST /projects/p/objects; PUT, DELETE /projects/p/objects/o | Add, move or turn, delete a design object by a point (EPSG:2955); expected revision; returns a job |
| PUT /projects/p/trees | Confirm or remove a tree candidate by fingerprint; expected revision; returns a job |
| POST /projects/p/validate-design | Return all issues; commit valid GPKG when requested and matching revision |
| GET /projects/p/checks | Canonical checks, normalized options and input fingerprints, freshness |
| GET /projects/p/artifacts/id | Authorized project-scoped asset read; allowlisted types; no raw arbitrary paths |
| POST /projects/p/deliveries; GET /projects/p/deliveries | Queue immutable pack generation; list snapshots with manifest |

**Responses:** Errors include code, human message, field/feature ID if relevant, retryable flag and safe remediation. Use 400/422 invalid input, 404 missing, 409 stale revision/conflicting writer, 413 oversized upload, 500 unexpected failure with safe log ID. Job states: queued/running/succeeded/failed/cancel_requested/cancelled/interrupted. Poll initially (e.g. 0.5–1 s while running); SSE optional. Report actual completed/skipped/current steps, not invented progress percentages.

**Concurrency and invalidation:** Serialize mutations per lot and prevent concurrent CLI/UI writes via a project lock or fail-closed coordination. Snapshot inputs at job start. Publish results only if fingerprints still match; otherwise retain as historical, never current. Build/clip/fuse changes invalidate derive/check/pack; design or rule changes invalidate check/pack; delivery branding changes invalidate delivery only; UI preference changes invalidate nothing. QA calibration may change sigma and invalidate derivatives. Cancel at safe stage boundaries and clean temporary files; do not claim immediate interruption of native computations. Recover interrupted jobs on restart. Use atomic writes and retain last good results; guard against external file edits via hash and revision checks.

**Security:** Resolve paths within configured root, reject traversal, symlinks escaping root, executable uploads and unrestricted subprocess arguments. Use typed allowlisted commands, bounded uploads (document configurable limits), disk-space check, timeouts and no shell interpolation. Restrict CORS, CSRF/origin and Host; bind loopback, never auto-open LAN access. Real lots and scans remain gitignored; no telemetry or remote upload by default. Sanitize client metadata, filenames and HTML; use text rendering rather than unsafe interpolation. Never publish raw scans by default.

<!-- PAGE -->
# 11. Implementation sequence and PR gates
Deliver vertical slices, not a big-bang rewrite. Before M5, inspect and pin baseline, run current CI locally where supported, inventory schema mismatches, and create a synthetic demo lot. Preserve original M0–M4 engine gates and do not claim them field-validated from code presence alone.

| Slice | Work / dependencies | Exit gate |
|---|---|---|
| M5.1 | Local launcher/API, project registry, safe artifact paths, job state; baseline engine adapters | Create/open fixture project, start/cancel/retry build, no CLI regression |
| M5.2 | App shell, project library, address resolution, confirmation, progress | S01 end-to-end; failure and restart tested |
| M5.3 | Extract shared viewer modules; Site workspace, inspector and sections | S02 visual and numeric parity; no portable viewer regression |
| M6.1 | Draft model, projected coordinate adapter, geometry tools, validation and atomic writer | S04 draw/modify/invalid geometry; exact coordinate round trip |
| M6.2 | Alternatives, levels, undo/redo, stale checks and recalc | Two alternatives persist and recalc using engine, no QGIS |
| M7 | Compare, finding links, uncertainty and rule evidence | S05 current/unknown/stale states; exact JSON parity |
| M8.1 | Delivery preview, immutable manifest, PDF/DXF/GIS and mobile client mode | S06 exports open and match revision; privacy tests |
| M8.2 | Capture controls, scan import, alignment, QA and surface acceptance | S03 valid/invalid fits; base recovery; checks invalidation |
| M9 | Real properties, contractor usability, performance and rule verification | Certification evidence; release gate decision |

Capture may be implemented earlier if it unblocks field work, but base-to-design-to-delivery must be independently usable without a scan. M8.2 is mandatory for full v0, not a prerequisite to the first base-surface demo.

## Required repository updates
- Update `docs/SPEC.md` scope and milestones; add this document as `docs/STUDIO_V0.md` (Markdown companion). Add ADRs for local service security, draft/GeoPackage commit, shared UI, revisions and delivery snapshots. Keep old CLI examples and add local setup/launch/runbook.
- Update schemas only deliberately with compatibility plan and migration tests; maintain portable viewer tests. Add frontend typecheck/build, unit tests, Playwright authoring E2E and screenshots to CI. Use synthetic/recorded fixtures, not live network, for deterministic CI; separate opt-in live tests.
- Each PR states screen IDs / requirements addressed, affected files, input/output behavior, tests and screenshots, unresolved assumptions, rollback. Do not mark an item complete until acceptance evidence exists. For new dependencies, follow CLAUDE.md approval policy.

## Non-negotiable engine invariants
Preserve source/method/acquisition/status/sigma on numeric evidence; single explicit vertical datum; no silent resampling/datum changes; contour interval ≥2× applicable sigma; inferred cells remain identified; cut/fill intervals with bank-volume semantics; four-parameter scan fit only; independent QA; pass/fail/unknown; default/placeholder rules clearly labeled. Never generate a verified-compliance label for unconfirmed rules.

<!-- PAGE -->
# 12. Certification and definition of done
## Automated test matrix (minimum)
| ID | Test | Required evidence |
|---|---|---|
| T01 | Full fixture journey address → base → A/B → compare → delivery | Playwright recording/screens, manifest, no CLI/QGIS user steps |
| T02 | Ambiguous/missing address, network error, missing key, invalid datum | Correct error, retry or blocked state; no fake model |
| T03 | Coordinates, probe, sections, distances and plan scale | Exact synthetic plane answers; projected/local round-trip tests |
| T04 | Geometry editor valid/invalid, undo/redo, reopen | GPKG loads with engine; overlap, wall distance and WAL failures |
| T05 | Checks and uncertainty parity | Existing golden, analytic cut/fill (within 1%), walls/combined rules, missing drainage |
| T06 | Fusion metadata, four-DOF, flat/ambiguous fit, manual pairs | Existing recovery tolerances (2 cm / 0.2°), >0.10 m manual RMS rejected |
| T07 | QA, calibration independence and invalidation | Held-out evidence; rejects stale or reused calibration; base preserved |
| T08 | Revision races, cancel, interrupted job, external changes | No stale result published as current; retry and atomic recovery |
| T09 | PDF/DXF/GIS/client pack | Real CRS/datum, format validation, manifest hashes, mobile rendering |
| T10 | Security and privacy | Path traversal, bad upload, CSRF/origin, local-only bind, no secrets/raw scans |
| T11 | Accessibility and layout | Keyboard path, contrast audit, 1440/1024 desktop and 375 mobile screenshots |
| T12 | Performance | Measured actual package size, pipeline duration, first render and FPS |

**Performance budget (existing spec):** base/fused run ≤2/10 min; pack ≤2/15 MB; laptop first render ≤2/3 s; recent phone ≤3/5 s; orbit 60/30 fps on laptop/phone. Test representative hardware, cache cold/warm separately, record browser/device and dataset; do not claim pass based only on CI software rendering. Authoring target: responsive pan/orbit and drawing, no blocking long computations on UI thread; measure input latency and set a documented budget before certification.

## Field and commercial release gates
Use at least three representative Calgary lots if available (simple slope, steep/terraced lot, obstructed/uncertain site). Record data vintage, coverage, field measurements and consent; keep them private. Verify accuracy against independent checkpoints; for scan validation meet existing ≥5 held-out points and 95th-percentile absolute residual ≤0.10 m. If not possible, label scan accuracy unverified and withhold field-certified claims. Verify municipal rule sources, footprint/foundation assumptions and contractor takeoff defaults; do not treat default/placeholder rules as confirmed. Run at least one contractor through the full journey, track active time and usability blockers. Do not imply construction approval even if all available checks pass.

## Agent certification report
Deliver `docs/verification/STUDIO_V0_REPORT.md` with commit SHA, test commands and results, screenshot paths for each workspace (including failure/unknown), sample pack manifest and export checks, performance hardware/results, privacy/security evidence, field QA status, known limitations and requirement-by-requirement PASS / FAIL / BLOCKED. No skipped test is a pass. Include separate verdicts for software-ready, field-validated and commercially ready. Block full release on failed essential gates; allow a clearly labeled internal demo with synthetic or unverified data. Record the user's review decisions rather than silently relaxing acceptance criteria.

**Final instruction to agent:** Implement the smallest coherent local-first experience that meets these requirements. Accuracy and traceability take precedence over visual polish; visual polish must not obscure uncertainty. Keep the contractor workflow simple and the client experience compelling, while preserving the existing engine as the single source of computational truth.
