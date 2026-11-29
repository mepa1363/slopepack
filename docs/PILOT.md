# Contractor pilot kit

Use this for MVP Gate 3 (see [MVP.md](MVP.md)). One contractor runs the journey from [STUDIO_V0.md](STUDIO_V0.md) on a real or realistic lot while you observe. The target is three hours of human effort per lot. This is a target, not a result, until measured.

Keep the log private (`lots/<id>/private/pilot/`). Use no real names or addresses in anything committed.

## Active-time log

Record minutes of active human work only. Do not count machine waiting time.

| Stage | Active minutes | Machine wait (min) | Blockers or confusion |
| --- | --- | --- | --- |
| J1 Create from address | | | |
| J2 Understand the site | | | |
| J3 Refine with scan (optional) | | | |
| J4 Design two alternatives | | | |
| J5 Evaluate and compare | | | |
| J6 Deliver the pack | | | |
| **Total** | | | |

## Blocker log

| # | Stage | What happened | Severity (stopper / slow / cosmetic) | Fix idea |
| --- | --- | --- | --- | --- |

## Takeoff defaults to confirm

These are the current defaults in `src/slopepack/rules/calgary.yaml`. For each, the contractor marks **confirm** or gives a replacement value and a basis.

| Parameter | Current default | Confirm / replace | Basis |
| --- | --- | --- | --- |
| `block_course_m` (course height) | 0.15 m | | |
| `base_depth_m` (gravel base depth) | 0.15 m | | |
| `base_width_m` (gravel base width) | 0.6 m | | |
| `drain_zone_m` (drain gravel zone) | 0.3 m | | |
| Swell, shrink and compaction | not included | | |

Record a confirmation with the process in [RULES_CONFIRMATION.md](RULES_CONFIRMATION.md) (arrives with the rule-record PR). An agent cannot set a rule to `confirmed`.

## After the session

- Total active minutes against the three-hour target.
- The three biggest blockers, and whether each stops a real quote.
- Whether the contractor would send the pack to a homeowner as is.
