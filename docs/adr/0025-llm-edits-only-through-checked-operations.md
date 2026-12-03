# 0025. LLM edits only through checked operations

Status: accepted (owner decision, 2026-11-30). Provider chosen 2026-11-30: Anthropic Sonnet through the `anthropic` Python SDK. Built in homeowner P4.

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
- **Recorded fixtures.** Tests use fixtures under `tests/fixtures/chat/` in the shape of a Messages
  API response, returned by a fake provider. Unit tests never touch the network or need a key. The
  fixtures are hand-written to the response shape, not recorded from the live service.
- **Choices made in P4 (owner to confirm).** One chat message is all or nothing: if any operation
  is refused, nothing is applied. A number with no unit is refused (`unit_missing`); feet plus
  inches together (`6 ft 4 in`) is refused (`compound_unit`); a hedged or ranged number ("about
  seven or eight") is refused. Resizing a fence's length is refused (a fence has no length
  parameter; ADR 0023); a hand-drawn shape cannot be resized by name (`not_parametric`). A
  rule question about a placeholder rule gets "I do not have that rule" with status `unknown`. The
  operations "change kind" and "set option" are not built; option changes use the option
  endpoints. "North" means grid north of EPSG:2955. An engine fact (house or lot size) is accepted only when the message points at it (house or lot, width or depth). **Known risks, not blocked:** the model chooses which grounded number goes to which parameter and the sign of a relative change ("2 m wider" returned as -2 is applied as -2, and the reply shows it); one written number can fill several parameters ("a 4 m deck" can become 4 by 4). The reply always states the result, and one undo reverses it. The provider call runs while the lot's write lock is held (30 s timeout, one retry), so other edits to the lot wait or report busy meanwhile.
- **Data sent to the provider (shown to the user, with a consent box, before first use):** exactly
  one request body, built by `build_payload` in `src/slopepack/studio/chat.py`, with these parts:
  the system prompt (fixed text); one tool definition (the JSON schema of the closed operations);
  and one user message holding the user's message, the allowed object kinds and their resizable
  parameter names, a facts table, the active option slot, and the refs and kinds of the objects in
  that option (for example `deck-1`, `deck`). The facts table is: lot width and depth and house
  width and depth, each rounded to 0.1 m, and the free option slots. **Not sent:** the address,
  parcel ID or roll number, project name or id, coordinates (not even in the facts), terrain,
  scans, photos, other lots, other options, earlier messages, or any file path. A test asserts the
  exact set of keys and that none of the listed private values appears in the body.
- **Provider and model (owner decision, 2026-11-30).** Anthropic, through the `anthropic` Python SDK
  (a new dependency, approved by the owner and recorded here), model id `claude-sonnet-5-5`, one
  request with forced tool use (`tool_choice` is the `edit_ops` tool). The model's own text is never
  shown: every sentence the homeowner reads is built by the engine from the engine's values.
- **Key handling.** The key is read from the `ANTHROPIC_API_KEY` environment variable only: not
  from `.env`, not from a file, not from the browser. It is never logged, never in an error or job
  message (errors carry the HTTP status or the exception class name, never the request or the
  client), never stored in the lot folder, and never in the repository or tests (a test scans the
  source, tests, fixtures and docs). The SDK is imported only when a real client is built, and the
  client is built inside the job. With no key, chat reports itself off and nothing else changes.
- **Consent.** The panel shows what is sent and what is not, and the server refuses a chat request
  unless the homeowner ticked "Send my message to Anthropic to read it" (`chat_consent`).
- **Chat log.** The user's messages and the engine's replies are kept locally in
  `.studio/chat.json` (last 50). They are not part of any delivered pack.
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

## Amendment (M6-04): proposals and accept

`POST /chat` with `propose: true` runs the same read, grounding and compile steps, applies the
batch to a copy to prove it is valid, and returns it as `outcome: "proposed"` with the `batch`.
It publishes nothing: the revision, the log and the draft are unchanged. The server records the
hash of the batch (`.studio/design/issued.json`, last 50). `POST /design/ops` accepts a `chat`
origin only for a batch whose hash was issued, so the client cannot post a chat op the model
never emitted, and a batch edited after it was issued is refused. Accept posts that one batch
(one `batch` in the log, `origin: "chat"`); Reject posts nothing. An accepted batch leaves the
checks stale; the proposal text says "Not checked yet". The apply-at-once path of P4 is unchanged.
