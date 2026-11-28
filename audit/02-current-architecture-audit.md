# Architecture at the audited revisions

The supplied detached commit ends at scan alignment. On current main, the new homeowner UI and the portable rendering toolkit coexist. The local Studio service is based on a third source tree and has different input and delivery paths. Treating these as a single deployed application would produce a false certification. A separate build of the supplied commit passed 25 golden-pack and browser tests. Its customer surface is the legacy viewer. [Supplied-checkout run](evidence/tests-supplied-checkout.log)

The source inventory identifies every tracked path at the audited SHA and fingerprints the isolated Studio inputs. The GitHub index covers 51 issues and 45 PRs including states and discussion-record hashes. [Inventory](evidence/baseline.json) · [Issue and PR index](evidence/github-inventory.json)

## Execution paths

```mermaid
flowchart TD
    A[Address or parcel selection] --> R[Python resolve: Calgary address / assessment parcel / roof polygons]
    R --> D[DEM selection: STAC and COG window or manual City DEM]
    D --> C[Clip, convert where declared, mask, stamp provenance]
    C --> F[Optional constrained scan registration and accepted fusion]
    C --> T[Accepted surface]
    F --> T
    T --> G[Derive contours, slope, aspect, modeled flow]
    T --> K[Check selected GPKG terraces, walls, keeps and quantities]
    G --> P[Package local heightfield, layers, provenance, options]
    K --> P
    L[Optional curated exploration.json] --> P
    P --> V[Pack HTML: Three.js and Solid Explore]
    P --> X[DXF, GIS data, optional PDF]
    T --> S[Separate CLI scene compiler]
    K --> S
    L --> S
    S --> M[Versioned ENU manifest, hashed geometry, cameras, GLB]
    M --> B[Three browser adapter or Blender executable]
    B --> H[Aligned RGB, clay, depth, IDs, validity, edges]
    H --> I[Separate offline or authorized image experiment]
    I --> J[Registered 2D candidate, ledger and review]
```

The viewer decodes the pack and constructs editable overlays. It does not open the portable manifest on the customer path. The renderer harness does. A rendered result has one source scene, revision and camera digest. The image harness selects particular passes. There is no edge from the returned candidate to accepted geometry, nor a Generate button connecting Explore to the provider. [CLI](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/src/slopepack/cli.py) · [Pack](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/src/slopepack/steps/package.py) · [Viewer entry](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/viewer/src/main.ts) · [Scene compiler](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/src/slopepack/steps/scene.py) · [Image harness](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/src/slopepack/image_experiments.py)

```mermaid
flowchart LR
    U[Local Studio browser] --> API[Loopback Python service]
    API --> JOB[Project jobs and revisions]
    JOB --> SITE[Live source adapters or recorded sources in browser tests]
    SITE --> ENGINE[Terrain, scan and check engine]
    U --> EDIT[Draw, inspect, duplicate and acknowledge boundaries]
    EDIT --> DRAFT[Revisioned projected vertices and feature IDs]
    DRAFT --> GPKG[Convert draft into GPKG]
    GPKG --> ENGINE
    ENGINE --> COMP[Compare, unknowns and stale evidence]
    COMP --> ZIP[Selected alternatives, immutable delivery snapshot and ZIP]
```

Studio source landmarks are `src/slopepack/studio/{server,core,engine,design,capture,delivery}.py` and `viewer/src/studio/{main,spatial,workspaces,evaluate,capture}.ts` in the fingerprinted local snapshot. Studio writes project-local state and calls the engine. Its authoring flow is distinct from packaged Explore, and from the separately merged image tools. The captured delivery contains selected options, hashes and output formats. [Studio manifest](evidence/studio/sample-manifest.json) · [Browser tests](evidence/tests-studio.log)

## Intended, implemented and deferred

| Intent | Execution evidence | State at this baseline |
|---|---|---|
| CLI-first reproducible feasibility pack | Hash-based step locking, GDAL/PROJ/rasterio, Whitebox flow, NumPy/SciPy/Shapely design, ezdxf, Playwright PDF | Implemented and exercised. Older survey and recognition ambitions still lack field data. |
| Curated homeowner alternatives before layout generation | Optional layout with deck start, axis, width, two depth limits, rectangular play/plant areas and line route | Implemented. Free-text brief and favourite persist locally. The geometry family stays fixed. |
| A portable spatial foundation and renderer comparison | A1–A3 and B1–B3, sidecars and exact effective geometry, verified matched render passes | Implemented for supported objects. Both authoring interfaces still have separate representations. |
| Optional visualization research | C1/C2 adapters, C3 direct preflight, fal live archives | Working research harness. Only the two fal Gemini endpoints supplied live evidence. |
| Visualization Studio, bounded AI alternatives, optimization and contractor trials | Issues #77–83 open, plus a distinct local manual Studio | Partially overlapping foundation. No integrated spatial AI product observed. |

The original v0 specification explicitly excluded AI-proposed layouts. The design exploration document deliberately starts with curated ideas. The roadmap gates renderer and provider experiments ahead of product integration. Those choices explain what the implementation does. They do not waive the founder’s product requirements. [v0 specification](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/docs/SPEC.md) · [Explorer intent](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/docs/design-exploration-mvp.md) · [Spatial roadmap](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/docs/SPATIAL_AI_ROADMAP.md)

## Material approximations

One metre source samples and bilinear warping smooth discontinuities. The roof buffer and vertical sigma additions encode assumptions. A curated deck uses a single starting elevation, a route is a line, the house is a draped outline and the keep is a protected perimeter. In the render harness, backend palettes, fixed lighting, shadow bias, sample counts and line rasterization affect appearance. In provider comparisons, one fixed relighting prompt and one square view stand in for the world. Mock transports, self-reported costs and synthetic layouts have narrower evidential value than live data. Each of these assumptions is tested or bounded in reports 03–10. [Clip constants](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/src/slopepack/steps/clip.py) · [Overlay implementation](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/viewer/src/exploration-geometry.ts) · [C3 matrix](https://github.com/mepa1363/slopepack/blob/6a5d7c406593f9524a8841197a843784495a06d9/tests/image_bakeoff.py)
