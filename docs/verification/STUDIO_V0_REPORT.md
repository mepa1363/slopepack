# SlopePack Studio v0 certification report

Verification date: 2026-11-27. Engine reference `7244bed45bb881879bcbe07e3c97f9ee0e84ab3d`. The Studio run uses the working tree based on `b8eb23afb564523acdf2de9f6c139420ca62e726` on `codex/backyard-exploration`. The Studio changes were uncommitted at verification. Code and test tree SHA-256 `22b7bb3ba3848e1f8cd8643af7ff812670703464303b805cdfb85da2cc4f43e4`.

| Release decision | Verdict | Evidence |
| --- | --- | --- |
| Synthetic internal demo | PASS | The browser created and built a synthetic Calgary lot, edited two alternatives, showed current and stale checks, and generated read-only and existing-only deliveries. The capture browser test exercised a private fit, source masks, fused activation and base recovery. |
| Software-ready for full v0 | BLOCKED | Comprehensive accessibility and representative hardware performance are outstanding. Several UI and failure-path requirements have partial evidence as listed below. |
| Field-validated | BLOCKED | The test data are synthetic. Three consented Calgary lots and independent field observations are unavailable for this run. |
| Commercially ready | BLOCKED | Field gates, a timed contractor pilot, interpretation of municipal rules and contractor takeoff confirmation remain open. |

## Repeatable verification

```sh
npm run build --prefix viewer
uv run ruff check .
uv run ruff format --check .
uv run pytest -q --ignore=tests/studio
uv run pytest -q tests/viewer tests/test_package.py tests/test_dxf.py tests/test_sheet.py \
  tests/test_golden_pack.py tests/test_rules.py tests/test_cli.py tests/test_resolve.py
STUDIO_EVIDENCE_DIR="$PWD/docs/verification/studio-v0" uv run pytest tests/studio -q -x
git diff --check
```

The Vite command typechecks Studio and the portable viewer, then builds both. Vite reports a Studio JavaScript chunk above its default 500 kB warning threshold. The baseline non-viewer run on the starting engine reported 462 passed and 23 deselected. The broad non-Studio regression run reported 484 passed and one viewer label failure. It was started before the permit text change, and the portable viewer was rebuilt while it was running. The final affected engine and portable-viewer suite reported 117 passed with no skips, including the previously failing label check. The Studio suite reported 10 passed with no skips. The separately rerun Letter landscape PDF suite reported 6 passed after adjusting the print font to stay under the existing 200 kB test limit. The fixture journey and independent export checks were rerun after that font change.

## Section 12 matrix

| ID | Verdict | Evidence and scope |
| --- | --- | --- |
| T01 | PASS | Playwright completed address, parcel confirmation, base, Design A/B, Compare and a downloadable client pack through the UI. |
| T02 | PASS | Browser coverage includes no match, correction, mocked connection failure, ambiguous parcels requiring explicit selection, unavailable HRDEM coverage, optional missing Township key, and rejection of an unsupported datum. The paired City grid and projection then built with explicit CGVD28 to CGVD2013 conversion. |
| T03 | PASS | The browser probe showed 1000.0 ± 0.2 m on the flat fixture. The entered section measured 20.00 m with equal endpoint elevations. The browser also checked the plan scale against its projected transform. The pointer section was checked within 0.15 m of 20 m. Studio round-tripped exact projected draft coordinates through the engine. The portable viewer compares nonplanar bilinear samples with Python to 1 mm. |
| T04 | PASS | Pointer drawing, projected edits, duplicate, undo/redo and reopen were exercised. Exact GeoPackage coordinates, overlap rejection, out-of-bound walls and WAL refusal are covered by the Studio writer test and existing option-loader tests. |
| T05 | PASS | The synthetic delivery reproduced 40 m³ cut and 80 m³ fill for A and 100 m³ fill for B. Retained heights were 1.50 m and 1.75 m. Drainage stayed unknown. Existing analytic, golden and combined-wall tests cover the numerical engine and uncertainty. Browser findings link to the exact saved wall. The comparison rounds interval endpoints outward. |
| T06 | PASS | Existing engine tests exercise recovery within 0.02 m and 0.2°, flat and weakly observable surfaces, and scan metadata. Portable tests exercise point pairs and bad RMS. The Studio browser tests exercise invalid units and mixed-scan rejection, private alignment, a synthetic known pose, source inspection, activation and base recovery. |
| T07 | PASS | The browser measured five fixture points with bias −0.250 m, RMS 0.306 m and p95 0.500 m. Explicit calibration changed the DEM sigma, retained unknown status for reused evidence, and made old checks stale. Existing engine tests cover held-out scan gates. |
| T08 | PASS | Studio tests exercise safe cancellation, rollback of work and calibration, recovery of an interrupted journal, retry, and prevention of lost external GeoPackage edits. The browser verified stale checks and immutable historical deliveries. Power-loss fault injection and third-party writers acting during an engine call remain outside this run. |
| T09 | PASS | The browser downloaded its ZIP and emulated 375 px mobile viewing. Automated checks verified file hashes, PDF Letter landscape page size, DXF coordinates through ezdxf and GeoPackage EPSG:2955 through GDAL. Existing golden tests round-trip GeoJSON and CSV. Poppler rendered the one-page sheet for visual inspection. QGIS 4.2.3 opened the DXF and GeoPackage. The DXF needed the manifest CRS assigned to its QGIS layer. Its coordinates matched the GeoPackage extent. [QGIS check](studio-v0/qgis-export-check.json) · [Print rendering](studio-v0/delivery-sheet-letter.png) |
| T10 | PASS | Tests exercise loopback Host, session and Origin enforcement, scoped artifact paths, format and datum validation, exact manifest contents and absence of project paths and scan payloads. Private alignment leaves the previous CLI HTML and PDF byte-identical. Fused sharing is disabled. |
| T11 | BLOCKED | Screenshots cover all workspaces, two desktop sizes and mobile. Browsers exercised pointer and numeric paths. The client smoke test selected an alternative by keyboard and measured a minimum 44 px height for the sampled controls. The four sampled Studio text color pairs met 4.5:1. A formal WCAG 2.2 AA audit, a full keyboard-only authoring journey, and the complete long-content, high-DPI and WebGL-loss matrix remain open. [Accessibility smoke evidence](studio-v0/accessibility-smoke.json) |
| T12 | BLOCKED | Synthetic headless measurements are recorded below. Physical phone, representative laptop, field lots, sustained orbit FPS and verified authoring latency under load remain open. |

## Screenshots and deliverables

| Workspace | Evidence |
| --- | --- |
| Projects | [Parcel confirmation](studio-v0/projects-confirm-1440.png) · [No match](studio-v0/projects-no-match-1440.png) · [Ambiguity and coverage](studio-v0/projects-ambiguous-coverage-1440.png) · [Invalid datum](studio-v0/projects-invalid-datum-1440.png) |
| Site | [3D](studio-v0/site-3d-1440.png) · [Exact section](studio-v0/site-section-1440.png) |
| Design | [1440 × 900](studio-v0/design-plan-1440.png) · [1024 × 768](studio-v0/design-plan-1024.png) · [Rejected wall geometry](studio-v0/design-invalid-wall-1440.png) |
| Compare | [Unknown drainage](studio-v0/compare-unknown-1440.png) · [Stale revision](studio-v0/compare-stale-1440.png) |
| Capture | [Unverified](studio-v0/capture-unverified-1440.png) · [Missing input](studio-v0/capture-missing-input-1440.png) · [Checkpoints](studio-v0/capture-checkpoints-1440.png) · [Fused source mask](studio-v0/capture-fused-mask-1440.png) |
| Deliver | [Local delivery preview](studio-v0/deliver-1440.png) · [375 × 812 client](studio-v0/client-375.png) |

The sample delivery includes portable HTML, its terrain and metadata sidecars, letter landscape PDF, projected DXF, GeoPackage, WGS 84 GeoJSON and CSV. The Playwright test checks each manifest hash, both alternative quantities and DXF wall coordinates at easting 705012 m from northing 5659022 to 5659030 m. Reports and screenshots use synthetic inputs. [Sample pack manifest](studio-v0/sample-manifest.json)

## Performance evidence

Host: Apple M1, 16 GB, macOS 27.2.1, GDAL 3.13.0, Node 24.15.0, Chromium 159.0.8154.6 through Playwright. Tests use a compact synthetic lot with local raster and fixture-backed source calls. The phone viewport is emulated on this host. The synchronized frame timing is a headless rendering indicator. Certification requires actual cold and warm runs with representative lots and devices. The fixture built in 4.36 s and refreshed from cache in 0.82 s. The client first rendered in 109.3 ms and the plan probe reached a second animation frame in 18.7 ms. The pack files totalled 688,747 bytes. A synthetic registered fit took 0.09 s and fused activation, including derivative generation, took 7.65 s. The proposed authoring budget is p95 input-to-next-painted-update ≤100 ms during normal viewport and drawing actions, pending representative measurement. [Raw synthetic timings](studio-v0/synthetic-timings.json)

## Rule and field evidence

- The City publishes the 1.2 m retained-height threshold and 1 m proximity criterion. Its public material distinguishes development and safety approval, and the bylaw specifies same-parcel spacing. Studio continues to show the engine values as preliminary screening defaults pending a reviewed mapping of combinations, applicability and permit class. [City home building guidance](https://www.calgary.ca/development/home-building/fences.html) · [Land Use Bylaw section 342](https://www.calgary.ca/planning/land-use/online-land-use-bylaw.html?sec=342) · [Retaining wall permit checklist](https://www.calgary.ca/content/dam/www/pda/pd/documents/permit-checklists/retaining-wall-permit-checklist.pdf)
- The City lot grading material describes different minima by condition. A homeowner guide describes 5–10% near the foundation as preferred. The construction tolerance chart specifies 4% within 1.2 m under decks and cantilevers and 2% for some other conditions. The engine's 5% over 2 m remains a placeholder. The assessment roof footprint supplies no measured foundation offset. [Lot grading tolerance guidelines](https://www.calgary.ca/water/stormwater/lot-grading-tolerance-guidelines.html) · [Guide to Lot Drainage](https://www.calgary.ca/content/dam/www/uep/water/documents/water-documents/guide-to-lot-drainage.pdf) · [Homeowner drainage guidelines](https://www-prd.calgary.ca/content/dam/www/uep/water/documents/water-documents/guidelines-for-homeowners-resolving-a-lot-drainage-issue.pdf)
- No contractor confirmed takeoff defaults or completed the timed usability pilot. The three-hour target remains unmeasured.
- No consented real-lot observations or independent scan checkpoints were supplied for this run. Software tests establish registration behavior on synthetic controls. The field gate still requires at least five held-out scan-measured checkpoints and p95 absolute residual no greater than 0.10 m.

## Known scope limits and review decisions

- Project annotations and view preferences persist in the browser profile. Studio has a compact rail toggle. The section is a workspace view. A resizable section drawer is outstanding.
- Draft vertex editing supports single-ring polygons and lines. Valid legacy multi-ring or multipart geometry is imported, rendered and preserved, with a reduced visual editing path. Validation messages preserve the engine findings. Geometry issues that identify a feature highlight it in the plan. File-wide validation issues appear in the job message.
- Client branding includes contractor text and notes. Logo upload and photo reference attachments remain outstanding. Scan-derived client sharing is disabled.
- The implementation reuses Three.js and the portable probe/profile modules and adds a projected plan editor. No new dependency was approved or added. The research identified OpenLayers as the option to evaluate if plan editing maintenance grows. [Spatial editing findings](../research/studio-spatial-editing-tools.md)
- The independent reviewer identified canonical pack privacy, legacy geometry preservation, calibration and revision risks. Fixes isolated alignment output, added an external options guard, applied calibrated sigma through clip, validated preview references and bound delivery to an accepted terrain fingerprint. The acceptance gates in the approved specification remain in force. No field or commercial sign-off decision was recorded.
