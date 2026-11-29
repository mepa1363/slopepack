# 0019. Performance budget tolerance and what counts as a frame

Status: accepted for the T12 harness (proposal; the user may change the numbers).

## Context

The orbit budget is 60 fps on a laptop and 30 fps on a phone. A 60 Hz panel
shows 59.9 fps for a healthy run, so a strict `>= 60` check gives a false
`fail`. Also, the page's `requestAnimationFrame` count is not the number of
frames the viewer drew: the viewer draws only when the camera changes.

## Decision

- The sustained orbit budget passes at 0.95 x the target (57 fps for 60, 28.5
  for 30). `BudgetResult.limit` stays the spec value. `pass_threshold` records
  the value used. The constant is `FPS_TOLERANCE` in `scripts/measure_perf.py`.
- FPS counts frames the viewer drew: a frame is a `requestAnimationFrame` tick
  in which WebGL `clear()` ran. Idle ticks do not count.
- If the viewer drew fewer than 0.9 x the ticks the page counted
  (`MIN_DRAWN_SHARE`), the drag did not drive rendering at the refresh rate
  (for example the browser was too slow to deliver input). The orbit FPS is then
  `unknown`, never a pass or a fail.
- A headless browser, an emulated phone, CI and software WebGL make every
  hardware budget `unknown`.
- Input latency has no approved budget. 100 ms at p95 is proposed and every
  verdict that uses it is `provisional`. A provisional verdict is not
  certification evidence.

## Consequences

A real laptop at 59 fps passes. A run where input could not keep up with the
display reports `unknown`, which is conservative. Tests: `test_measure_perf.py`
(`test_fps_tolerance_is_95_percent_of_the_target`,
`test_orbit_run_that_drew_too_few_frames_is_unknown`).
