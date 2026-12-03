# Yard Designer M8-02: reality view spike (verification)

| Check | Result |
| --- | --- |
| Alignment from four surveyed points (synthetic): RMS and sigma reported | **pass**: RMS 0.0100 m, sigma0 0.00707 m, 8 dof |
| Non-metric splat (scaled 0.8) | refused, `unknown` |
| Heading not observable | refused, `unknown` |
| Design document and terrain unchanged after a session | **pass**, as a regression guard: the session does not read them today and the backend never receives them (frozen document, sha256 before and after) |
| Reality module has no write path and no WebGPU import | **pass** (`tests/viewer/test_yard_reality.py`) |
| Studio and the packaged viewer never import the reality view; Studio build contains no Spark | pass |
| Spark 2.4.0 installed; synthetic splat rendered and aligned in a WebGL 2 browser | **pass** (smoke check, synthetic data; page chunk 136,100 B gzip, Spark chunk 954,780 B gzip) |
| Alignment accuracy on the owner's lot | **`unknown`**: no real splat or survey |
| Frame time, memory and load time on a phone or laptop | **`unknown`**: nothing was measured on hardware |

See `docs/research/m8-reality-view.md` for the finding, sizes and what the owner must supply, and
ADR 0029 D17 for the proposed Spark entry (accepted by the owner).
