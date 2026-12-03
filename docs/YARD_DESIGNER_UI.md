# Yard Designer: UI implementation guide

Status: accepted with ADR 0029 (2026-12-01). It implements the look and interactions of
[YARD_DESIGNER_SPEC.md](YARD_DESIGNER_SPEC.md) under [ADR 0029](adr/0029-yard-designer-stack-and-budgets.md).
Tasks that use it are in [YARD_DESIGNER_PLAN.md](YARD_DESIGNER_PLAN.md).

**Visual reference.** The approved mockups are in [`design/yard-designer/`](design/yard-designer/)
(Claude Design canvas sources, see its README). They are clickable prototypes of three moments:

| Mockup file | Moment | Spec section |
| --- | --- | --- |
| `Main.dc.html` | Shape: a level terrace cut into the slope, live dig/fill, walls, permit check, sun | §5 |
| `Build.dc.html` | Build and plant: catalogue, gold ghost, snap dots, place with a pop, growth years | §6 |
| `Compare.dc.html` | Compare A and B, side-by-side numbers, Make it real flow | §7 |

The mockups are drawn as SVG with sample numbers on a sample lot. The product renders the
same look in three.js from engine data. Where this guide and a mockup disagree, this guide
wins. §11 lists the known differences.

---

## 1. Design direction: storybook, true to scale

- **One bold thing: the cut-open diorama.** The yard floats as a small model. Its two
  camera-facing sides are cut open, so the slope, the soil and the dig/fill read like a
  picture-book cross-section. Everything else stays quiet.
- **Ink and paper.** A 1.5 px dark-pine ink line around every shape and UI surface, flat
  paper colours, a hard 3 px offset shadow on floating cards. No gradients, no blur
  shadows, no glass.
- **Truth is visible.** Every number shows how sure it is (badge, range, `~` while
  checking). Rules that are not confirmed say so in words.
- **Homeowner words.** "Soil dug out", not "cut volume". The engine names stay in code and
  in the Precise panel (§7).
- **Gold means "you are touching this".** Selection, ghosts, the active verb, the active
  option, and handles. Nothing else is gold.

---

## 2. Tokens

Put these in `viewer/src/yard/hud/tokens.css` as custom properties. Components use only
tokens, never raw values.

### 2.1 Colour

| Token | Hex | Role |
| --- | --- | --- |
| `--ink` | `#23352B` | Text, outlines, borders, active segmented control |
| `--ink-muted` | `#4B5D52` | Secondary text |
| `--page` | `#E9EFE6` | App background |
| `--card` | `#F8FAF4` | Panels, cards, chips, inactive buttons |
| `--sky` | `#D5E8E6` | Viewport background |
| `--rule` | `#C9D3C6` | Row dividers inside cards |
| `--gold` | `#E3A13A` | Active verb, active option, handles, primary call to fun ("Make it real") |
| `--gold-light` | `#F7E3BC` | Selected catalogue item, warning callouts, "your design" badge |
| `--gold-deep` | `#B86E00` | Ghost outline and snap dots |
| `--pine` | `#2F5D45` | Primary action buttons (Export, Place, Make the picture) |
| `--lake` | `#346F9E` | Focus ring, fill hatch, links in body text |
| `--lake-light` | `#D3E4F1` | "Measured" badge background, fill hatch background |
| `--pass` | `#2F7A4A` | Pass glyph disc (✓) |
| `--warn` | `#9A5B0E` | Warning glyph disc (!) |
| `--fail` | `#A9412C` | Fail glyph disc (✕) |
| `--unknown` | `#586770` | Unknown glyph disc (?), "not confirmed" dashed borders |

Measured contrast (WCAG): ink on card 12.4, ink on page 11.1, muted on card 6.7, muted on
page 6.0, card text on pine 7.2, ink on gold 5.8, measured badge 7.1, designed badge 6.4,
card glyph on pass 5.0, on warn 5.2, on unknown 5.6, on fail 5.7. All pass 4.5:1.
**The four status colours are close in lightness**, so status is never colour alone: each
always carries its glyph (✓ ! ✕ ?) and words.

### 2.2 Scene palette (3D materials, stylized tier)

| Surface | Hex | Notes |
| --- | --- | --- |
| Lawn on a terrace / level | `#AED487` | Brightest green, "made flat" |
| Lawn, gentle | `#97C173` | |
| Lawn, steep (≥ 15 %) | `#83AD63` | |
| Paving / patio | `#DCCDB4` | |
| Retaining wall face | `#D8CFC0` | Stone joints as darker ink lines at 1 px |
| Step tread / riser / side | `#E4DCCF` / `#C9BFB0` / `#B9AE9E` | |
| Section face (cut-open side) | `#C29470` | |
| Front face | `#A97C58` | Darker so the two sides read apart |
| Topsoil band (0.45 m) | `#86603F` / `#7A573C` | |
| Deck top / sides / boards | `#C9935F` / `#9C6A44` / `#7A5234` | |
| Timber frames (pergola, fence posts) | `#6B4A33` | 3 px ink-weight lines |
| House walls front / side | `#F3E8D6` / `#E8D9C2` | |
| Roof / doors and windows | `#6F8594` / `#4F6B7A` | |
| Canopy / highlight / hedge | `#6E9E50` / `#8DB86B` / `#5E8C4A` | |
| Blossom | `#C9A3D6` | Bloom months only |
| Sun disc | `#F2C35B` | |
| Clouds | `#F8FAF4` at 85 % | |
| Shadows | `#23352B` at 16 % | |
| Dig (cut) hatch | `#8A5A36` lines on `#EBD7C2`, dashed outline | 45°, 7 px pitch |
| Fill hatch | `#346F9E` lines on `#D3E4F1`, solid outline | −45°, 7 px pitch |
| Steepness classes | `#B9DB9A` flat < 5 % · `#F1D98A` 5–10 % · `#EDA65A` 10–20 % · `#D9705A` > 20 % | These also differ in lightness |

### 2.3 Type

| Role | Family | Size / line height | Weight |
| --- | --- | --- | --- |
| Display (inspector title, page title) | Young Serif | 28–32 px / 1.15 | 400 |
| Section heading in cards | Young Serif | 22 px / 1.2 | 400 |
| Wordmark | Young Serif | 23 px | 400 |
| Option letter | Young Serif | 20 px / 1 | 400 |
| Body | Atkinson Hyperlegible | 15 px / 1.45 | 400 |
| Labels, values | Atkinson Hyperlegible | 14–15 px | 700 for values |
| Small print (sources, hints) | Atkinson Hyperlegible | 12–13 px | 400 |

Numbers use `font-variant-numeric: tabular-nums`. Sentence case everywhere. No all-caps
labels. Both fonts are SIL OFL: self-host the woff2 files in `assets/fonts/<family>/` (with `OFL.txt`, listed in `assets/manifest.json`)
with their `OFL.txt`, and list them in `assets/manifest.json` (ADR 0029 §9). System
fallbacks: Georgia for Young Serif, `system-ui` for Atkinson.

### 2.4 Shape, space, depth

| Token | Value | Use |
| --- | --- | --- |
| `--line` | `1.5px solid var(--ink)` | Every panel, card, chip, button, viewport |
| `--radius-viewport` | 24 px | Viewport, option cards |
| `--radius-panel` | 18–22 px | Inspector, drawers |
| `--radius-chip` | 14 px | Truth chips, legend, badges 10 px |
| `--radius-pill` | 20–22 px | Buttons, toggles, segmented controls |
| `--lift` | `3px 3px 0 var(--ink)` | Floating cards over the viewport, selected catalogue item, the "Make it real" button |
| `--ring-active` | `0 0 0 4px var(--page), 0 0 0 5.5px var(--ink)` | Double ring on the active verb badge |
| Focus | `3px solid var(--lake)`, offset 2 px | All focusable elements, `:focus-visible` only |
| Spacing scale | 4, 6, 8, 10, 12, 14, 18, 20, 24 px | Gaps via flex/grid `gap`, never margins between siblings |
| Hit target | ≥ 44 × 44 px | All controls (40 px tall segmented items inside a 44 px group are allowed) |

---

## 3. The storybook renderer (three.js, TSL)

The mockups fake the look with SVG. Build it for real in `yard/render`:

1. **Banded shading.** `MeshToonNodeMaterial`-style banded diffuse with 3 bands from the
   SunCalc light, base colours from §2.2 via the `MaterialRegistry`. No specular in the
   stylized tier.
2. **Ink outlines.** A `RenderPipeline` pass that finds edges from the depth, normal and
   object-ID buffers and draws them in `--ink` at 1.5 CSS px (scale by DPR). Offset the
   sample position with low-frequency noise (amplitude 1–1.5 px, fixed seed) to get the
   hand-drawn wobble the mockup gets from `feDisplacementMap`. The wobble must be stable
   while the camera is still (seeded by screen position), so the image does not shimmer.
3. **The cut-open diorama.** Render the parcel plus margin as a solid slab 2.2 m deep:
   - Build two **section meshes** from the design raster along the two parcel edges that
     face the camera. Rebuild them when the camera crosses a quadrant and when a stamp commits.
   - Each section shows the soil face (`#C29470` or `#A97C58`), a 0.45 m topsoil band that
     follows the design profile, and, when "Show dig and fill" is on, the dig hatch
     (existing above design, dashed outline) and fill hatch (design above existing).
     Hatches are TSL stripe patterns in world space, so they do not swim.
   - Draw the existing ground line on the section as a dotted ink line.
   - Where the section crosses a terrace, the hatch is exactly the area between the existing
     and design profiles. It is the same data the engine uses for cut/fill.
4. **Vertical exaggeration.** The mockups exaggerate height 1.5×. The product shows
   **true scale by default**, with a "Make slopes easier to see" control (1×, 1.5×, 2×) in
   the view menu. Exaggeration is render-only: it scales the scene's up axis in the renderer
   adapter, never the data, and a small "heights × 1.5" tag shows in the viewport corner
   while it is on. Raycasts divide it back out.
5. **Sky.** Flat `--sky`, 2–3 cloud sprites (code-drawn rounded paths, `--card` at 85 %),
   and a sun disc that moves with the hour slider. No skybox in the stylized tier.
6. **Shadows.** One parcel-fitted shadow map (spec §8.4), drawn at 16 % ink.
7. **Ghosts.** A ghost is the object's normal geometry with a `--gold` fill at 28 %
   opacity and a `--gold-deep` dashed outline (6 on, 4 off) from the outline pass's ID
   channel. Snap targets are `--gold-deep` dots at 1.5 px radius, at 55 % opacity.
8. **Selection.** The selected object gets a 2.5 px `--gold` outline outside the ink line.
9. **Steepness overlay.** It replaces the ground colours with the four classes in §2.2,
   computed per cell from the design raster. The legend (§5.9) shows while it is on.

---

## 4. Layout

### 4.1 Desktop (≥ 1200 px wide)

```
┌ AppHeader ──────────────────────────────────────────────────────────────────────────┐
│ [logo] slopepack   My backyard          ┌A┐┌B┐┌New┐          (↶)(↷) [Export…]      │
│                    20 × 32 m, falls…     └─┘└─┘└───┘ ← OptionRibbons hang from header │
├────────┬──────────────────────────────────────────────────────────┬─────────────────┤
│ Verb   │ Stage (flex 999 1 560px)                                 │ Inspector       │
│ rail   │ ┌ viewport, radius 24, --sky ──────────────────────────┐ │ (flex 1 1 300px,│
│ 76px   │ │ [toggles]                          [camera switch]   │ │  max 380px)     │
│ ◉Shape │ │            truth chip ▢    gold handle ⬍             │ │ title           │
│ ○Build │ │                 3D diorama                           │ │ value control   │
│ ○Plant │ │ [legend]                                             │ │ facts table     │
│ ○Paint │ ├ TimeRibbon (sun / date) or GrowthRibbon (years) ─────┤ │ rule callout    │
│ ○Light │ └──────────────────────────────────────────────────────┘ │ badges          │
│ ○Comp. │ ┌ ToolDrawer / Catalogue ──────────────────────────────┐ │ source note     │
│        │ └──────────────────────────────────────────────────────┘ │                 │
└────────┴──────────────────────────────────────────────────────────┴─────────────────┘
```

Page padding is 20 px top and 24 px sides, with 20 px gaps. The viewport height is
`clamp(340px, 50vw, 640px)`. The row is `flex-wrap: wrap`, so the inspector drops below
the stage when space runs out.

### 4.2 Tablet (900–1199 px)

The inspector becomes a bottom sheet over the drawer, collapsed to its title and first
fact, and expands on tap. The verb rail stays.

### 4.3 Phone (< 900 px)

This is spec §2.4. The verb rail moves to a 2 × 3 thumb grid at the bottom. Option ribbons
become a compact A/B/C pill row in the header. The inspector is a bottom sheet. Truth chips
shrink to one line ("Dig 18 m³ ✓") and expand on tap. The time ribbon stays inside the viewport.

---

## 5. Components

Solid 2 components live in `viewer/src/yard/hud/`. Each reads derived signals from
`yard/doc` and acts only through `dispatch(op[])` or the camera API.

### 5.1 AppHeader
- Wordmark: the stepped-slope glyph plus "slopepack".
- Project title and one fact line (lot size, total fall). Both are engine values.
- Undo and redo (44 px round icon buttons with `aria-label`) and Export for a contractor (pine).
- Mockup: top of all three files.

### 5.2 OptionRibbons
- Bookmark tabs hanging from the header's bottom edge: the letter in Young Serif plus the
  option name. Active: `--gold`, with 4 px more height. Inactive: `--card`. "New option":
  dashed `--unknown` border.
- Uses the existing P4 `/options` API (create, copy, rename, delete). The context menu
  offers rename, duplicate and delete. Delete can be undone.
- `nav` with `aria-label="Design options"`. The active tab has `aria-current="page"`.

### 5.3 VerbRail
- Six 56 px round badges with an icon and a label: Shape, Build, Plant, Paint, Light,
  Compare. Active: `--gold` fill plus `--ring-active`, bold label. Hover: `--gold-light`.
- Keys 1–6 switch verbs.
- Icons are inline stroke SVG at 1.8 px (paths in the mockup files).

### 5.4 Stage and viewport
- The canvas sits inside a 24 px-radius frame with `--line`. HUD overlays are absolutely
  positioned HTML over the canvas, never drawn into WebGL.
- The viewport's `aria-label` describes the scene in one sentence and is updated from the
  document ("Your backyard model. A level lawn terrace…").

### 5.5 StageToggles
- Pill checkboxes over the top-left: "Show how steep" (steepness overlay) and "Show dig and
  fill" (section hatches). Real `<input type="checkbox">` inside a `<label>`.
- M9-02: one more pill, "Realistic look", unchecked by default (Stylized is the default look). It sits
  above the time bar in Studio until the HUD shell takes it. While the realistic assets load it shows
  "Loading the realistic look…"; if they fail it unticks itself and says so.

### 5.6 CameraSwitch
- Segmented control: "Look around" (orbit), "From above" (orthographic plan), "Walk".
  The active item is filled `--ink` with `--card` text (`[data-on="1"]`).
- Calls the camera API. Transitions take 400 ms (§8).

### 5.7 TruthChip
- A floating card anchored to an object (CSS2DRenderer, spec §8.5). Card colour, `--line`,
  `--lift`, radius 14, minimum width 196 px.
- Content: the object name and a state ("checking…" or "checked"), up to two key numbers,
  and one rule line with its glyph disc.
- While a preview is shown, every number is prefixed `~` and the state reads "checking…".
  When the engine value arrives, the chip settles (opacity 0.45 → 1 over 350 ms) and the
  state reads "checked".
- Mockup: `Main.dc.html`, the "Lawn terrace" chip.

### 5.8 HeightHandle
- A gold pill (44 × 72) anchored to the front-right corner of a stamp, with an up and a
  down button. Drag it to change height. Hold Shift to snap to 0.05 m; the default step is
  0.10 m. Each button press is one `update` op. A drag is coalesced into one undo step.
- `role="group"`, buttons labelled "Raise the terrace 10 cm" and "Lower the terrace 10 cm".
  Arrow keys work when focused.

### 5.9 SlopeLegend
- Shown only with "Show how steep". Bottom-left card with four swatches and their words
  (§2.2).

### 5.10 TimeRibbon and GrowthRibbon
- The bar fixed to the bottom of the viewport. **Light** and **Shape** show the sun: a sun
  glyph, "Sun at 16:00", a range slider (06:00–21:00, 30-minute steps) and a date select
  (21 June, 21 September, 21 December, and a custom date in Precise).
- **Plant** and **Build** show growth: "See the plants" with a segmented control (Now,
  In 3 years, In 10 years, In 20 years) and one line explaining that measured trees stay
  as they are.
- Changes update uniforms only (spec §7.2). No ops.

### 5.11 ToolDrawer and Catalogue
- **Shape:** a pill row: Level terrace, Retaining wall, Steps, Path, Mound or swale, and
  Rough sketch (idea only), which has a dashed border because it is `concept`. The right
  side shows "N changes, undo any time".
- **Build:** item buttons in a wrapping row: a 40 px icon, a name and the default size.
  The selected item is `--gold-light` with `--lift` (`.item[data-on="1"]`).
- **Plant:** a "Planting bed" card first (the P2 `planting` object: an area with soil;
  plants dropped inside it get its `bed_id`), then species cards in
  `repeat(auto-fit, minmax(min(190px,100%),1fr))`: the common
  name, the Latin name in italic, mature size with years, and sun need. A footer states the
  list is starter data under review.
- Thumbnails are rendered at build time from the real builders (spec, plan M4-01).

### 5.12 GhostActionBar
- A card anchored above the ghost: the item name, a primary button (verb plus noun: "Place
  pergola", "Plant it") and Cancel, plus a hint: "Press R to turn it 15°. Hold Alt to place
  freely."
- Enter places it and Esc cancels.
- On place: one `add` op, the ghost is replaced by the object with a 180 ms pop (scale
  0.6 → 1.06 → 1, from the base), and the inspector state changes to "In your design".

### 5.13 Inspector
Order, top to bottom:
1. **State line** (small, muted): "Placing", "In your design" or "Planted".
2. **Title** in Young Serif, and a **one-sentence description** of what it is and why it
   is shaped that way ("It stands on the lawn terrace, so all four posts start at the same height.").
3. **Main value control**, when the object has one. For a terrace that is the height:
   − slider + with the value at the right, and a hint line.
4. **Facts table:** rows of label and value, with the value bold and tabular. Ranges sit
   under the value: "likely 15.8 to 20.2 m³".
5. **Balance line** for grading: "Balanced: the soil you dig out fills the low side, so
   nothing is trucked away." or "About X m³ of extra soil to truck away."
6. **Rule callout:** a glyph disc and plain words. Pass has a `#E2EFE0` background, and a
   warning or a rule that is not confirmed has `--gold-light`.
7. **Checks list** for objects (glyph disc and sentence per check).
8. **Provenance badges** (§6.2).
9. **Source note:** one or two muted sentences naming the data source and its accuracy,
   and any rule that is not confirmed.
- A "Precise" disclosure at the bottom shows engine names, absolute CGVD2013 levels,
  sigma, and the provenance record (spec §11). It opens with `P`.

### 5.14 History
- Undo and redo are in the header. The Shape drawer shows the change count. The full
  history scrubber (plan M6-05) is a strip above the drawer, one dot per op. The dot icon
  shows the origin: a hand, a speech bubble for chat, or a sparkle for a template.

### 5.15 CompareCard and SideBySideTable
- Two cards in `repeat(auto-fit, minmax(min(420px,100%),1fr))`. Each card has a letter
  badge, a title and subtitle, a mini viewport (synced camera), and a footer with one
  sentence and "Choose A" / "Chosen". The chosen card gets a 3 px ink border and a gold badge.
- Table: a real `<table>` with `scope` headers and an `overflow-x: auto` wrapper. The rows
  come from spec §7.1. A footnote explains the ranges and "not confirmed".
- The page title is a plain sentence ("Two ways to tame the slope"). There is no winner
  badge: the engine names no winner.

### 5.16 MakeItRealPanel (state machine)

```
idle ──Make it real──► confirm ──Make the picture──► making ──result──► done
  ▲                       │ Not now                    │ error               │ Try another picture
  └───────────────────────┘                            ▼                     ▼
                                                  error (reason + retry)   confirm
```

- **idle:** a dashed frame, an image glyph, one sentence ("See option A as a finished
  garden. It is a picture for ideas, not a plan to build from."), and a gold button with
  `--lift`.
- **confirm:** a `--gold-light` panel stating what is sent and what stays on the computer,
  and how many pictures are left. This text comes from the image adapter's data list.
- **making:** `role="status"`: "Painting option A…".
- **done:** the image is revealed left to right (900 ms clip). It always carries the ink
  pill "AI impression, not to scale". Then come the caption and "Save to option A".
- **error:** what went wrong and what to do ("The picture service did not answer. Nothing
  was charged. Try again.").
- The option picker (A/B) resets to idle.

### 5.17 ChatPanel (not in the mockups)
- A drawer from the right edge, or a sheet on a phone. It keeps the P4 behaviour and
  wording. A proposed edit shows as gold ghosts plus a summary card with Accept and
  Reject. A refusal is shown in words with the reason code's plain-language text. It uses
  the same TruthChip and ghost styles as hand edits.

---

## 6. Numbers, status and provenance on screen

### 6.1 Formatting

| Quantity | Format | Example |
| --- | --- | --- |
| Volume | 1 decimal, m³, with a range line | `18.0 m³`, "likely 15.8 to 20.2 m³" |
| Height, wall, clearance | 2 decimals in the inspector, 1 in chips | `0.60 m`, chip `0.6 m` |
| Length, size | 1 decimal | `5.0 × 4.0 m` |
| Area | integer m² | `120 m²` |
| Slope | integer % | `20%` |
| Time | 24 h | `16:00` |
| Preview (not yet checked) | `~` prefix, state "checking…" | `~18.4 m³` |
| Unknown | the word, never a dash or zero | "Not known: the City rule is not confirmed yet" |

Ranges come from the engine's low and high values. The mockup's ±12 % is sample data.

### 6.2 Badges and glyphs

| Engine value | Badge words | Style |
| --- | --- | --- |
| `measured` | Measured | `--lake-light` / `#1F4A6E` |
| `user-confirmed` | You confirmed | `--lake-light` / `#1F4A6E`, plus a check glyph |
| `inferred` | Estimated | `#E3E8E4` / `#3E4C44` |
| `designed` | Your design | `--gold-light` / `#6B4A12` |
| rule `default` or `placeholder` | Not confirmed | transparent, 1 px dashed `--unknown` |
| `concept` role | Idea only | transparent, 1 px dashed `--unknown`, italic |
| `decorative` role / AI image | AI impression, not to scale | ink pill, card text |

| Check result | Glyph | Disc |
| --- | --- | --- |
| pass | ✓ | `--pass` |
| warning (pass but near a limit, or a soft advisory) | ! | `--warn` |
| fail | ✕ | `--fail` |
| unknown | ? | `--unknown` |

---

## 7. Copy

Put all user-facing strings in `viewer/src/yard/hud/copy.ts`, keyed, so tests can find
them and wording stays consistent. Vocabulary:

| Engine / spec term | On screen |
| --- | --- |
| cut / fill | Soil dug out / Soil filled in; chip: Dig / Fill |
| net haul | Balanced… / About X m³ of extra soil to truck away / …to bring in |
| terrace stamp | Level terrace (tool), Lawn terrace (object) |
| batter | Gentle slope edge |
| berm / swale | Mound or swale |
| concept brush | Rough sketch (idea only) |
| level_m | Height (above the lowest corner of the lot); absolute level in Precise |
| slope heat-map | Show how steep |
| section hatches | Show dig and fill |
| orbit / plan / walk | Look around / From above / Walk |
| `permit_height_m` | "the height where Calgary usually asks for a permit" |
| option | Option A, B, C (with a name) |
| EditOp / op | change (in History) |
| Make it real | Make it real; button in confirm: Make the picture |

Rules for strings: sentence case, active verbs, and a button keeps its name through the
flow ("Place pergola" → toast "Pergola placed"). Errors say what happened and what to do,
without apologising.

---

## 8. Motion

| Moment | Duration / easing | Reduced motion |
| --- | --- | --- |
| Place an object | 180 ms pop, scale 0.6 → 1.06 → 1, ease-out, from the base | Instant |
| Plant grows in | 600 ms scale from the nursery size | Instant |
| Ground eases to a new level | 250 ms ease-out | Instant |
| Chip settles after a check | 350 ms opacity 0.45 → 1 | None |
| Camera mode change, "focus on" | 400 ms ease-in-out | Cut |
| Make it real reveal | 900 ms clip left to right | Instant |
| Idle wind | Continuous while focused, stops after 10 s idle | Off |

Sounds (spec R-GF3): one short sound per verb action, muted by default on first visit
until the user turns them on; the setting is persisted.

---

## 9. Accessibility

- Real `<button>`, `<a href>`, `<input>` and `<label>` everywhere. No click handlers on divs.
- `aria-label` on icon-only buttons, `aria-current` on the active option, `aria-pressed`
  on the verb and segmented toggles, `role="status"` for checking and making.
- Every number in a chip also appears in the inspector as text. Glyphs and words carry
  status, never colour alone.
- The keyboard map is spec §12. A focused ghost moves with the arrow keys by one snap step.
- `tests/studio/test_accessibility.py` covers the new workspace (plan M4-01).

---

## 10. Implementation notes

- **Rendering HUD over WebGL.** Chips and handles are Solid components mounted into
  `CSS2DObject` elements, so their position updates on the render frame while their
  contents update from signals. Do not re-render Solid trees per frame.
- **State.** The HUD reads `yard/doc` signals: the selected id, the preview/engine values
  per id, and the option list. UI-only state (drawer tab, toggle states, time, years)
  lives in a small Solid store and is not part of the draft.
- **Fonts.** Load them with `@font-face` from the bundled woff2 files, using
  `font-display: swap`. Preload the two weights used above the fold.
- **Tests.**
  - Playwright screenshots of the three moments at 1440 × 1000 and 390 × 844, on both
    `?renderer=webgpu` and `?renderer=webgl`. Commit the goldens and review diffs in the PR.
  - A unit test per formatter in §6.1.
  - A test that every string rendered by the HUD comes from `copy.ts`.

### 10.1 Where the UI tasks sit in the plan

| UI work | Plan task |
| --- | --- |
| Tokens, fonts, AppHeader, VerbRail, OptionRibbons shell | M2-10 |
| Storybook renderer (banded shading, ink outline, cut-open diorama, exaggeration) | M2-11 |
| TruthChip, formatters, badges, copy module | M2-07, M2-12 |
| TimeRibbon | M2-05 |
| StageToggles, SlopeLegend, HeightHandle, ToolDrawer, Inspector for stamps | M3-10, M3-11 |
| Catalogue, GhostActionBar, Inspector for objects, GrowthRibbon | M4-01, M4-02, M4-05, M4-09 |
| OptionRibbons behaviour, CompareCard, SideBySideTable, ChatPanel | M6-01, M6-02, M6-04 |
| MakeItRealPanel | M7-02 |
| Phone and tablet layouts | Each task's screenshots at 390 × 844; the M2 gate |

---

## 11. Mockups vs the product

| In the mockups | In the product |
| --- | --- |
| SVG drawing with a 1.5× height exaggeration | three.js at true scale by default; exaggeration is an optional, labelled view setting (§3.4, ADR 0029 D3) |
| No planting beds in the Plant catalogue | "Planting bed" is the first Plant card (§5.11, ADR 0029 D2) |
| Sample lot (20 × 32 m, falling 3.1 m) and sample numbers | Engine values for the user's lot |
| Dig/fill ranges at ±12 % | The engine low/high from sigma |
| Sun hours, check results and the 1.2 m permit status are sample text | Engine checks; the permit height is `default` status in `calgary.yaml` and shows "Not confirmed" |
| Paint, Redo, New option and the shape tools other than the terrace do nothing | All work, per the plan |
| The "Make it real" image is a hand-drawn stand-in | The image adapter's result (spec §7.5), with the same frame, watermark and caption |
| Clicking B in the header opens Compare | B switches the option; Compare is its own verb |
| No chat panel | §5.17 |
