# 0017 Studio revisions and delivery

Accepted engine changes and the Studio state are published through a rollback journal. Studio takes a backup before native steps can change files. An interruption before the commit rename restores the backup. On restart, a commit rename with a pending state completes state publication. The engine's existing step hashes remain responsible for skipping unchanged stages. Check results carry their own inputs and outputs fingerprint. Draft, alternative-name, rule, surface and engine check version changes affect freshness. A previously checked document can remain available with its revision when the current inputs differ.

The Studio terrain preview is separate from the CLI pack. Alignment preview output uses a separate private directory. Stable accepted preview paths let the browser retain the last accepted output across job errors.

Deliveries run the existing engine exporters on isolated inputs selected for the requested formats and alternatives. Studio validates the accepted surface and derivative hashes and current checks before publication. The immutable ZIP and manifest carry file hashes, revision, CRS, vertical datum and byte count. The generated client view excludes capture controls and includes preliminary limitations. Studio blocks scan-derived delivery pending a sanitization review.
