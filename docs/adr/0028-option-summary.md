# 0028. The homeowner summary of an option

Status: proposed (built in homeowner P4; the owner confirms the definitions below).

## Context

The Compare screen needs three numbers per option that a homeowner can read: soil to add, usable
area and how many checks pass, fail or are unknown. They must come from the engine, carry
provenance and never show more precision than the data holds (CLAUDE.md).

## Decision

The check step writes `summary` on each option in `checks.json` (`OptionSummary`). The viewer only
formats it.

- **Soil to add** = the option's terrace fill plus the soil of each planting bed. The range is the
  sum of the lows and the sum of the highs (worst case; the parts are not assumed independent). If
  the fill or any bed's soil is unknown the soil is unknown with the same reason. A deck adds no soil (it stands on
  posts). This is a definition for the homeowner, not a rule.
- **Usable area** = the area of lawn and patio terraces plus deck and pergola footprints, counted
  once where they overlap, inside the parcel and outside the house outline. Planting beds, fire
  pits, fences, wall terraces and `bed` terraces are not counted. This is a definition, not a rule.
- **Check counts** tally every object check, conflict and publication finding, plus the drainage
  check when the option has a terrace. A wall's permit flag is a screening flag and is not counted.
  The count of unknowns that rest on a placeholder rule is reported separately. Counts are
  `count` quantities with provenance.
- Options can be created, copied, renamed and deleted only through the engine endpoints
  (`POST /options`, `PUT /options/<A|B|C>`, `DELETE /options/<A|B|C>`), so the checks and the
  summary are recomputed and published with the change. At most three options exist.
- **Wall totals (M6-02, Compare).** `wall_length_m` is the sum of the option's wall lengths and
  `wall_max_height_m` is the engine's own maximum-height quantity of the tallest wall, unchanged; if
  any wall's height is unknown it is unknown with that reason. With no walls both are 0.
  `wall_face_area_m2` is the sum of each measured wall's height times its plan length. The range
  adds each wall's height range times its length, end to end (a shared ground offset can move every
  wall). If any wall's height or length is unknown, the area is unknown with that reason and no
  partial total is given. With no walls the area is 0.
- **Steps.** Each steps line is one entry on the option: riser count, riser height and status
  (`pass`, `fail` or `unknown`), from `grading.steps_report`. The rise is the design-raster height
  at the two ends; no sigma is added. A placeholder riser rule stays `unknown`. An option with no
  steps has an empty list, which is not a pass.
- **Stamps (M3-11a, owner decision 2026-12-03).** A Shape stamp's pad is level ground and counts in usable area, labelled "surface not chosen yet" on its check; without it Compare would show an option with a big new terrace as having less usable area. Once paint lands (M5), cells painted as mulch or bare soil are left out. Soil to add comes from the whole rasterised design (pads, batters, then concept brushes, whose cells are excluded and reported as `concept_area_m2`).
- `STEP_VERSION` of the check step is 10 (9 before wall face area and steps; 8 before the stamps; 7 before the wall totals). The parcel is cited in `provenance` for the usable area.

## Consequences

- Soil to add for a design with no terrace is the sum of its beds (0 with a range of 0 when none).
- Whether usable area should count a deck is the owner's call; it follows the mock.

## Test that would catch a wrong assumption

`tests/test_option_summary.py` gives exact answers: a bed of 1.08 m³ (0.9 to 1.26) added to a fill
of 80 m³ (54.7 to 105.3) gives 81.08 (55.6 to 106.56); a pergola over a deck counts once (17.28 m²);
the golden pack's two 80 m² terraces give 160 m² and one unknown check.
