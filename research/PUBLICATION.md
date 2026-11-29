# Calgary research evidence in the public repository

> **Status: frozen research, outside the MVP gates.** See [MVP.md](../docs/MVP.md). Do not extend this before MVP Gate 2 (field validation).

The two study windows are in Riley Park and Nose Hill Park. The federal surface pairs, clipped point returns, municipal ground and independent roof layers, synthetic retaining-step fixture, aggregate comparisons and replay scripts accompany the research report. These experiments establish source agreement and software behaviour. Residential accuracy still requires independent field measurements.

The historical checksum manifest describes the complete local study. Eight Riley artifacts listed there are held locally pending clarification of redistribution rights for Calgary’s municipal 3D building attachment. The local research Word document embeds the complete study and is also held locally. The published implementation roadmap embeds its own two runnable public park examples. [Source inventory and rights assessment](calgary-fusion/SOURCES.md) · [Implementation roadmap](../docs/SlopePack-Digital-Twin-Roadmap.docx)

| Local-only artifact under calgary-fusion | Content |
|---|---|
| inputs/riley/building-faces.json | Native municipal building faces |
| scenes/riley/05-buildings.glb, 06-canopy.glb, 09-semantic.glb | Municipal geometry or vegetation clipped against it |
| scenes/riley/aligned.npz | Includes the rasterized municipal roof surface |
| evidence/riley-views.png, riley-differences.png, riley-returns.png | Comparisons showing municipal building geometry or its derived roof outline |

To verify the shipped research files on GNU/Linux, run `sha256sum --ignore-missing -c evidence/SHA256SUMS` from `research/calgary-fusion`. The eight listed omissions explain missing local links and prevent a complete frozen Riley replay from this public snapshot alone. The historical audit manifest is under `audit/evidence`. Several model-comparison artifacts remain local as explained in [the audit publication note](../audit/PUBLICATION.md).
