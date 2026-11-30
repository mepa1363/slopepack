# 0020. Adopt command-line lots into Studio

Status: accepted (owner approved the Studio UX plan, PR A).

## Context

Studio lists any folder under the library that has a `project.yaml`. A lot built
only with the command line has a pack but no `.studio/state.json`. Delivery
requires `state.surface_fingerprint` to equal the current accepted-surface
hash, so a command-line lot always fails with `stale_surface`. Only a Studio
build sets the fingerprint. A Studio build needs the network and the lot's
original DEM, and for a lot made from a City DEM outside the library it fails
with `dem_path`.

## Decision

- Add an explicit job `adopt` ("Prepare for Studio"). It never runs by itself.
- It makes no network call. It does not create or change source data.
- It requires the expected revision and a current accepted clip
  (`require_accepted_clip`). A missing or stale clip fails with the error code
  `stale_clip` and does not change the lot.
- Inside one transaction it runs `derive` (skipped when cached), refreshes the
  engine checks when `options.gpkg` exists, builds the site preview, and writes
  the same state keys as a Studio build: `surface = base`, `revision + 1`,
  `preview_id`, `surface_fingerprint = accepted_surface(lot, False)`, and no
  scan alignment or QA.
- Projects report `needs_adopt` when they have a pack but no Studio preview.
- Adopt is a valid re-fingerprint for any lot, not only command-line lots. Like
  a Studio build it resets scan alignment, fused-surface state and QA results
  (`candidate_fit`, `alignment_id`, `qa_base`, `qa_fused`) and keeps the
  project's other state. The Studio recovery map offers it for `stale_surface`.
- It publishes `dls` from `work/site.json`, so an `unknown` DLS status still
  shows after adopt. Refreshed engine checks are not confirmed: the check
  fingerprint is not set, so Studio reports checks as missing until the user
  runs them, and delivery of options fails with `stale_checks`.
- Any unreadable clip input (missing raw DEM, malformed or incomplete
  `dem_sources.json`, a changed datum) fails with `stale_clip` and changes
  nothing.
- Only the base surface is adopted. The datum and provenance rules do not
  change: the surface is the one the command line already clipped and derived.

## Test that would catch a wrong assumption

`tests/studio/test_studio.py::test_cli_lot_needs_adopt_and_adopt_runs_offline`
fails delivery before adopt, patches every network entry point to fail, runs
adopt, and then expects delivery to succeed. `test_adopt_refuses_stale_clip_and_wrong_revision`
covers the refusal paths.

## Consequences

- The adopted fingerprint trusts the command-line clip. The clip lock check is
  the guard. If the DEM changes later, the fingerprint changes and Studio
  reports `stale_surface` as before.
- Rebuilding from source for a lot with an outside DEM still needs the user to
  upload the same City files. The `dem_path` message now says so.
