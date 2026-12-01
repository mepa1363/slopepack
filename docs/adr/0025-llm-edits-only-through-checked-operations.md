# 0025. LLM edits only through checked operations

Status: accepted (owner decision, 2026-11-30). The provider is NOT chosen.

## Context

The owner wants to type a design idea ("a deck near the back door, a pergola over it") and
get a checked option. A language model can read that text. It cannot be a source of
numbers. CLAUDE.md requires every number to be traceable.

## Decision

- **Typed operations only.** The model returns one or more `EditOp` values from a closed
  schema (add object, move, resize, remove, change kind, set option). It never returns
  free geometry, files or code. Anything else is rejected.
- **Grounded numbers only.** Every number in an `EditOp` must appear in the user's text or
  in an engine-supplied table (for example a house width the engine reports). Otherwise
  the operation is rejected with `ungrounded_number`. The user text "a deck" with no size
  makes the engine propose a default, which is labelled as a default, not a model value.
- **Number matching is by value, after normalisation.** Parse the user text for numbers. Digits
  match by value, so `7.30` equals `7.3`. Number words are parsed by a fixed table for 0 to 20
  and tens ("seven" is 7); anything else ("a dozen", "about seven or eight") is not a grounded
  number. Fractions of the form `1/2` are parsed; vague words are not.
- **Units.** The engine works in metres. If the user text gives feet or inches, the engine
  converts with the exact factor (0.3048 m per foot) and the operation carries the original
  text and the conversion. A model-made conversion is never accepted. If the engine cannot
  parse the unit, the operation is refused.
- **Relative edits carry the delta as given.** "2 m wider" becomes a resize with
  `delta_width_m: 2`. The engine adds it to the current engine value. The model never computes
  the new total, so the sum is an engine value with its own provenance.
- **The engine checks the result.** An applied operation runs through the same validators
  and checks as a hand edit. The result carries `designed` status and the same
  pass, fail or unknown.
- **Recorded fixtures.** Tests use recorded prompts and responses under
  `tests/fixtures/`. Unit tests never touch the network.
- **Data sent to the provider (stated here, shown to the user before first use):** the
  user's message; the list of object kinds and parameters allowed; a table of engine
  facts (house footprint size, lot width and depth, available option slots). Not sent: the
  address, parcel ID, coordinates, terrain, scans, photos, or other lots.
- **Provider not chosen.** No SDK, no dependency, no key, no network call exists. Choosing
  one is an open decision in `docs/HOMEOWNER_PLAN.md`. A key will come only from an
  environment variable.
- **AI-restyled images** (if ever added) are labelled illustrative and never feed a check.
  Image providers stay frozen (ADR 0021).

## Consequences

- A wrong or hostile model reply cannot change a number outside the engine.
- Answers can be refused often at first. That is the intended failure mode.

## Test that would catch a wrong assumption

A fixture reply with `width_m: 7.3` where 7.3 is in neither the user text nor the engine
table must fail with `ungrounded_number`. A fixture reply with an unknown operation or an
extra field must be rejected. A test asserts the outbound payload contains none of the
fields listed as not sent.
