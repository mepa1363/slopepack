# Yard Designer mockups

Clickable UI mockups for the homeowner Yard Designer, in the storybook direction approved on
2026-12-01. How to build them for real is in [YARD_DESIGNER_UI.md](../../YARD_DESIGNER_UI.md).

| File | Moment |
| --- | --- |
| `Main.dc.html` | Shape: a level terrace on the slope, with live dig/fill, walls, permit check and sun |
| `Build.dc.html` | Build and plant: catalogue, gold ghost, place with a pop, growth over the years |
| `Compare.dc.html` | Compare options A and B, the numbers side by side, and Make it real |
| `canvas.json` | Canvas layout (positions and sizes of the three artboards) |

These are Claude Design canvas sources (`.dc.html`). They need the canvas runtime
(`support.js`), so opening them straight from the repo shows unstyled markup. To click
through them, open the canvas in Claude: <https://claude.ai/artifact/Uj1GW7Kyaawbm7zp33LA3F>.
For reading, each file holds plain HTML for the layout, and a small script at the bottom
with the geometry: the projection, the sample terrain, and the cut/fill sums.

All data is sample data for a made-up lot. No real address, survey or photo is in these files.
