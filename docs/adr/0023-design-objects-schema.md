# 0023. Design objects schema

Status: accepted (owner decision, 2026-11-30). Schema only in P0; code in P2.

## Context

Design today is terraces, walls and keep areas (ADR 0016). A homeowner designs with
things: a deck, a pergola, a fire pit, a planting bed, a fence. The engine must check
them. The three.js chunk is near its ceiling (526 kB of 540 kB), so objects are drawn in
code, instanced, with no GLTF assets.

## Decision

Draft version 2 adds `objects`. Each object has:

| Field | Meaning |
| --- | --- |
| `id` | Stable draft id |
| `kind` | `deck`, `pergola`, `fire_pit`, `planting`, `fence` |
| `option` | `A`, `B` or `C` |
| `geometry_projected` | Polygon (line for `fence`) in EPSG:2955, metres, double precision |
| `heading_deg` | Direction of the long side, degrees clockwise from north |
| `params` | Per-kind numbers (below). Each is user-set or a default, and says which |
| `status` | Always `designed` |
| `provenance` | Source `studio`, method, date, `sigma_v_m` of the ground under it |

Per-kind params: `deck` has `top_m_above_ground` and `rail`; `pergola` has `height_m` and
`post_spacing_m`; `fire_pit` has `diameter_m`; `planting` has `species_class` and
`mature_height_m`; `fence` has `height_m`.

**Migration.** A v1 draft opens as v2 with `objects: []`. Nothing else changes. A v2 draft
read by an old build is refused with a clear error, not read as v1: `Draft.version` is
`Literal[1]` today, so an old build already rejects `2`. The migration bumps `version` and has a
test.

**Placeholder rules.** Clearance and setback numbers for these kinds are not confirmed by
the City or a professional. Each is marked PLACEHOLDER in the rules file, shown as
"placeholder" in every screen and file, and never reported as a pass. A rule leaves PLACEHOLDER
only with a citation, a date and a reviewer, as for every other rule
(`docs/RULES_CONFIRMATION.md`). Until then, checks that depend on them return `unknown` with a reason:

- `deck.min_setback_m`: PLACEHOLDER
- `deck.rail_height_m`: PLACEHOLDER
- `pergola.max_height_m`: PLACEHOLDER
- `fire_pit.min_clearance_to_house_m`: PLACEHOLDER
- `fire_pit.min_clearance_to_fence_m`: PLACEHOLDER

## Consequences

- Objects use the same GeoPackage and engine path as terraces. Studio does not compute
  its own numbers.
- A footprint, area or ground height under an object is an engine value with provenance.

## Test that would catch a wrong assumption

P2 adds a migration test (v1 file opens as v2 with the same terraces and walls, compared
feature by feature on geometry and fields, since GeoPackage bytes can differ), a refusal test (v2 read by v1 code fails loudly), and a rule test
that every placeholder-dependent check returns `unknown`, never `pass`.

## Implementation notes (P2, 2026-12-01)

What the code does where this ADR left a choice:

- The layer holds polygons and lines, so it has no single geometry type; `gdalcli.list_layers` reports it as `Unknown`.
- `params` also carry the footprint size, because a footprint is rebuilt from them: `length_m` and `width_m` for deck, pergola and planting, `rail_height_m` for a deck, and `diameter_m` for a fire pit (as in the ADR). Each is `{value, source}` with `source` `default` or `user-set`; today every one is `default` (no typed numbers).
- `provenance.sigma_v_m` is null when no ground data lie under the object.
- A design of only objects has no `terraces` layer. The loader accepts that; a file with neither layer is still refused.
- The version 2 refusal by version 1 code is tested with `DraftV1`, the version 1 model kept in `studio/design.py`. A real old build is not run. An old build would ignore an `objects` layer in `options.gpkg` rather than refuse it: the loader of that build does not know the layer.
- Soil to add applies to a planting bed (default depth 0.30 m, range plus or minus 0.05 m, both assumed). Deck, pergola, fire pit and fence add none.
