# 0030. Yard Designer design op log, cursor and single revision

Status: accepted (2026-12-02), under the owner's delegation for M1. Builds on ADR 0029 D10 to D15.

## Context

Yard Designer edits a Draft v3 with design ops (`schema/design_ops.schema.json`). Undo, redo, autosave
and the chat path all need a durable log and a safe way for two writers to meet. Studio already has
one project revision (ADR 0017) and legacy writers that replace the draft whole (`PUT /draft`,
`/objects`, `/options`, chat).

## Decisions

1. **One log, one cursor.** The log is `.studio/design/oplog.jsonl` (one JSON op per line), replaced whole
   on every accepted post. The draft in `state.json` is always the result of the committed ops on
   `oplog_base`. The commit point is `state.json`: it holds `oplog_count` and `oplog_sha`, the hash of
   the committed file. A file with another hash (a crash between the file write and the state write,
   or a reader that met a write half-way) is not trusted: the log restarts from the stored draft,
   which is authoritative, and the client loses its undo history but never its design.
2. **The server log has no redo tail.** Undo is `POST .../design/ops` with `base_cursor` (the log is cut
   to it, then the new ops are appended; an empty list is a plain undo). Redo lives in the client
   (`History`) and is re-posted as ops. The cursor in a response is the log length.
3. **Legacy writers reset the log.** A legacy writer replaces `state.draft`. The log is trusted only
   while `oplog_head` equals the hash of the stored draft, so a replaced draft makes the next read
   start a new log with that draft as `base`. No legacy writer had to change.
4. **One revision.** The project revision is reused (D12). `POST` carries `expected_revision`; a stale
   value returns 409 `{code: "stale_revision", current: <n>}`. A 409 `busy` (the lot writer is held) is
   a different code and is retried without a rebase. An accepted post is revision + 1, however many
   ops it holds. A batch of ops applies all or none.
5. **Idempotence.** An op whose `op_id` is already in the log and is the same op is skipped and listed in `skipped`; the same `op_id` with a different op is refused `id_reused`. A network retry at the old revision gets 409 first, so this matters for a client that rebased (M1-06).
6. **Origins.** Only `hand` ops are accepted over HTTP in M1. Chat ops enter through `post_ops` with
   origin `chat` (M1-07), because the grounded-number rule (ADR 0025) is checked there.
7. **No checks on the edit path.** The response has `engine_values: {}` and `checks.status` `stale` (or
   `missing` when none ran). Recalculate stays the way to run them (D11). Stamps, plants and paint are
   not yet written to `options.gpkg`, so Recalculate refuses a draft that has them.
8. **Studio rules.** A post keeps the options-source rule (`external_options` 409), records `source_options_sha` and `protected_keeps` as `PUT /draft` does, and clears the older Studio redo list.
9. **Known limits.** The whole file is rewritten per post and GET returns the whole log, so a very long session slows down; compaction (moving `oplog_base` forward) is open work.
10. **Existing projects.** Drafts read as v3 change `check_signature`, so checks show `stale` once.

## Tests that would catch a wrong assumption

`tests/studio/test_design_ops_endpoint.py`: two clients with one `expected_revision` (the second gets
409 with `current`); a new server on the same root returns an equal design; `base_cursor` truncation;
an atomic refusal; a half-written line; a legacy writer resetting the log.

## Note (M6): issued ops

`.studio/design/issued.json` holds the sha256 of the `chat` batches the server proposed (last 50)
and nothing else. It is a record to authorize a post, not part of the log or the draft. A missing
or unreadable file means no chat batch is authorized.
