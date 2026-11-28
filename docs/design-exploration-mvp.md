# Backyard design exploration MVP

## Product promise

Explore several versions of the same backyard using the property's real dimensions, slopes
and existing features. Every concept is editable geometry placed in the same metric frame as
the existing site pack. The owner's first decision is which idea to keep exploring.

## First homeowner session

1. **Brief.** Ask what the yard should make easier. Let the owner mark where they watch from,
   where a deck could start, what should stay and where they want to spend time. Confirm doors
   and fences separately from the City roof outline and parcel boundary.
2. **Explore.** Show Today, Extended deck, Garden slope and Short deck + garden in a fixed 3D
   view. Offer Plan and Section. Hold the starting edge and elevation when adjusting deck
   depth. Show proposed width, depth and nominal separation from ground at the section line.
   For a garden, show the route and play location on the current grade.
3. **Review.** Keep a favourite and a note. Let the owner revisit the same camera and compare
   it with Today. Show open questions about access, open edges, visibility and lower-ground
   conditions. A concept has no structural or child-safety approval.

## Build sequence

| Milestone | Deliverable | How to tell it works |
| --- | --- | --- |
| Concept comparison | Curated objects on the owner's existing pack and a phone-first journey | The owner can locate the play area, trace the route to it and see where a level platform ends. |
| Editable concepts | Save owner-confirmed anchors and a small typed set of objects. Reuse the viewer's loader, sampling and scene. | Moving the deck edge changes its dimensions and ground separation while Today, the terrain and the camera remain stable. |
| Assisted suggestions | Turn a brief into alternative arrangements of the same typed objects after the editing workflow is understood. | Each suggestion opens in the same comparison view with editable dimensions and visible check results. |

## Geometry and acceptance

- Keep the original heightfield immutable and preserve EPSG:2955 plan metres and CGVD2013
  heights. The 3D view retains scale and Section uses equal scales on both axes.
- Represent a deck as a separate level surface. Represent planting and routes on the sampled
  grade. An explicit grading concept uses the existing terrace representation and earthwork
  checks.
- Keep confirmed anchors, inferred features and proposed geometry distinct. A design proposal
  has its own source and dimensions. Missing ground or prerequisite evidence produces
  `unknown` with the reason.
- On a synthetic slope of 0.25 m per metre, a deck at the starting elevation has nominal
  ground separation of 0 m, 1 m and 2 m at horizontal distances of 0 m, 4 m and 8 m.
  Test that idea switching and dimension edits leave terrain bytes, camera and baseline
  profile unchanged. Include missing samples and out-of-parcel edits.
- Keep initial layouts curated, with owner feedback on placement and comparison before adding
  layout generation. Field validation, structural decisions and construction-level details
  remain outside the exploration mockup.

## Running the offline explorer

Build with Node 24 using `cd viewer && npm ci && npm run build`. The Explore tab appears
when packaging a lot with an `exploration.json` at the lot root. The offline HTML includes
its layout alongside the existing terrain. Use the same packaging command you already
use for the lot. For a pack without a layout, the original viewer tabs are available.

The layout fields are `source` (draft attribution), `date` (ISO date), `deck_start`
(local point), `direction` (unit vector pointing out from the deck start), `width_m`,
`extended_depth_m`, `hybrid_depth_m`, `planting` and `play` (bounds in
west, south, east, north order), and `route` (ordered local points). The sample layout
in `tests/viewer/test_viewer.py` uses a synthetic lot. The two depth limits use
half-metre increments and must leave room for the other hybrid features. Project conventions
for these local coordinates are in ADR 0014.

The UI uses Solid 2 and UI SDK's Solid adapter for idea and view selection and the depth
slider. Favourites and notes stay in browser storage for this pack. Browsers that block
local storage still support saving and reopening a favourite until the page closes.
