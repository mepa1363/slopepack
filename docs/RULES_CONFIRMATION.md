# Rule confirmation record

`src/slopepack/rules/calgary.yaml` holds every threshold the check engine uses. Each value has a `status`:

| Status | Meaning | Effect on checks |
| --- | --- | --- |
| `confirmed` | A person checked the value against the cited City document and recorded it here. | The check may return pass or fail. |
| `default` | A working value for preliminary screening. Applicability is not confirmed. | Results are labelled preliminary. |
| `placeholder` | Not known yet. | The check returns `unknown` and shows the would-be result as `indicative`. |

## Who may confirm

Only the project owner (the user) confirms a rule. An agent, script or CI job must never set `status: confirmed`, because a rule is a legal reading and needs a human decision. The loader cannot tell who edited the file, so review enforces this (see below).

## Fields

A `confirmed` value must carry all three fields. The loader refuses a confirmed value with any missing or blank field, or a `confirmed_on` date in the future, and refuses the fields on a `default` or `placeholder` value.

| Field | Content |
| --- | --- |
| `confirmed_on` | Date of the review, `YYYY-MM-DD`. |
| `confirmed_by` | Name of the person who confirmed it. |
| `citation` | The exact City document, section and version or retrieval date. |

Example:

```yaml
permit_height_m: {value: 1.2, status: confirmed, source: "City of Calgary Fences & Retaining Walls", confirmed_on: 2026-12-01  # the review date, never a future date, confirmed_by: "Name", citation: "Land Use Bylaw 1P2007 s.342, retrieved 2026-12-01"}
```

## How to record a confirmation

1. Read the City document and decide the value and its applicability (what counts, which permit class, which conditions).
2. Edit the value in `calgary.yaml`: set `status: confirmed` and add the three fields. Update `source` if needed.
3. Add the dotted rule name (for example `retaining_wall.permit_height_m`) to `tests/fixtures/confirmed_rules.json`. `tests/test_rules.py` compares the confirmed rules in the bundled pack with this list, so a confirmation cannot merge without a reviewable edit to it.
4. Open a pull request with only these changes. Describe the reading in the description, with a link to the document.
5. A second look: the reviewer checks the citation says what the value says. Merge only after the owner approves.
6. Run `uv run pytest tests/test_rules.py tests/test_rule_wording.py`. The wording tests fail if any surface uses compliance wording for a rule.

Confirming a rule does not change the engine's wording rules: Studio and the sheet still say "screening" and "preliminary" until the owner decides otherwise in a separate change.

## Current status (no rule is confirmed; `tests/fixtures/confirmed_rules.json` is an empty list)

| Rule | Value | Status | Open question |
| --- | --- | --- | --- |
| `retaining_wall.permit_height_m` | 1.2 m | default | Mapping of combinations, applicability and permit class. |
| `retaining_wall.combine_within_m` | 1.0 m | default | Whether the City means distance of 1 m or touching 1 m buffers (ADR 0007). |
| `foundation_drainage.zone_m` | 2.0 m | placeholder | The City gives different zones by condition. |
| `foundation_drainage.min_slope_pct` | 5 % | placeholder | The City gives different minima by condition (the tolerance chart gives 4% within 1.2 m under decks and cantilevers and 2% for some other conditions). |
| `foundation_drainage.foundation_offset_m` | not set | absent (drainage check returns `unknown`) | Roofline to foundation distance is not measured (ADR 0001). |
| `takeoff.block_course_m` | 0.15 m | default | Confirm with a contractor. |
| `takeoff.base_depth_m` | 0.15 m | default | Confirm with a contractor. |
| `takeoff.base_width_m` | 0.6 m | default | Not in the SPEC; confirm with a contractor. |
| `takeoff.drain_zone_m` | 0.3 m | default | Confirm with a contractor. |
| `deck.min_setback_m` | 1.5 m | placeholder | Setback of a deck from the lot line; applicability by deck height and lot. |
| `deck.rail_height_m` | 0.9 m | placeholder | Guard height, and when a guard is required at all (it depends on the drop). |
| `pergola.max_height_m` | 3.0 m | placeholder | Maximum height by lot and setback. |
| `fire_pit.min_clearance_to_house_m` | 3.0 m | placeholder | Clearance from a combustible wall. |
| `fire_pit.min_clearance_to_fence_m` | 3.0 m | placeholder | Clearance from a fence. |
| `fence.max_height_m` | 2.0 m | placeholder | Maximum fence height by yard and position. |
| `shed_pad.max_area_m2` | 10.0 m² | placeholder | Largest shed that needs no permit. |
| `shed_pad.min_setback_m` | 0.6 m | placeholder | Shed setback from the lot line. |

The eight object rules (homeowner P2, ADR 0023) hold working numbers only so a check can show an `indicative` result next to `unknown`. They are not City values. Until each has a citation, a date and a reviewer, a check that depends on one is always `unknown`, in Studio and in `checks.json`.

Candidate City sources are listed in [the Studio verification report](verification/STUDIO_V0_REPORT.md). They are candidates only, not confirmations.
