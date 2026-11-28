# Studio v0 repository gap analysis and backlog

Engine reference is main at `7244bed45bb881879bcbe07e3c97f9ee0e84ab3d`. The working branch starts at `b8eb23afb564523acdf2de9f6c139420ca62e726` and also contains the backyard exploration prototype. The approved scope is [STUDIO_V0.md](../STUDIO_V0.md).

| Slice | Baseline and gap | Evidence required |
| --- | --- | --- |
| M5.1 | `LotPaths`, `ProjectConfig` and step hashes exist. `project.lock` is a cache record. Studio needs a loopback launcher, safe discovery, job persistence, writer coordination and recoverable publication. | Create and reopen, cancel and retry, restart, unsafe path and origin rejection, CLI regression. T08, T10 |
| M5.2 | Calgary lookup resolves a single address hit for CLI. Studio needs explicit selection across address/parcel results, footprint and terrain preview, then asynchronous build. | Fixture-backed S01, ambiguity, no match, coverage, datum and missing-key states. T01, T02 |
| M5.3 | Portable viewer already decodes packed heights, probes, profiles and renders terrain. Its DOM controller is tied to the portable page. | Reuse numerical and rendering modules, verify site tools against analytic terrain and exercise portable viewer. T03, T11 |
| M6.1 | Options loader validates projected 2D GeoPackage layers and rejects WAL, overlap and short/off-edge walls. There is no draft or visual editor. | Numeric and drawn geometry, float64 projected round trip, validation before replacing GeoPackage. T04 |
| M6.2 | Engine has fixed option slots A/B/C and generated IDs. Studio needs stable authoring IDs mapped to engine IDs, saved history, alternative editing and freshness checks. | Two alternatives, reopen, undo/redo and exact check parity. T01, T04, T05, T08 |
| M7 | Canonical checks include quantities, references, unknown states and rule evidence. Studio needs a comparison across the same revision and finding selection. | Current, stale, unknown and combined-wall cases with exact JSON parity. T05 |
| M8.1 | Engine emits portable HTML, PDF, DXF and GIS. Its output folder is mutable and its authoring alignment pack can contain scan vertices. | Allowlisted, immutable delivery with hashes, stale refusal, existing-only export and mobile privacy/layout checks. T09–T11 |
| M8.2 | Existing fusion uses four parameters and QA has independent checkpoint and calibration rules. Portable manual alignment exports a seed. Studio needs upload, candidate isolation, QA and explicit active surface acceptance. | Valid/rejected fit, base recovery, independent QA, checks invalidation and scan-sharing restrictions. T06, T07 |
| M9 | Synthetic and recorded tests establish engine behavior. Private lot evidence, representative hardware, contractor pilot and confirmed rules still need release evidence. | Section 12 report with separate software, field and commercial verdicts. T12 and field gates |

All slices follow the dependency order above. Internal fixture results belong in the certification matrix with the exact evidence and its limits.

Implementation evidence and open release gates are recorded in the [certification report](STUDIO_V0_REPORT.md).
