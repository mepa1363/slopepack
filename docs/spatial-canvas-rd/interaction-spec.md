# Drawing on the yard

Open the focused site view with ink available. The current fixture labels its synthetic ground and locked house. Use top, oblique, reverse or eye-level views to orient. The map and infinite board have independent navigation. [Recorded homeowner journey](../../research/spatial-canvas/editor/evidence/workflow.webm)

| Gesture | Preview and confirmation | Recovery or limit |
|---|---|---|
| Draw an open stroke | Raycast pointer samples into eligible surfaces. On release, retain ink, add an instruction or confirm a path. | Crossing a wall or a miss prevents terrain conversion. A wall mark can remain an anchored note. |
| Close a loop | Offer deck or planting area, show the outline and preserve raw samples. Simplify in local metres; optional grid snap is visible. | Self-crossing, missing support and house overlap are rejected. Undo the completed gesture as one transaction. |
| Draw in the sky | Keep visibly unresolved screen ink or an instruction. | An explicit work-plane note records the chosen plane. It does not acquire measured terrain status. |
| Edit an object | Select/drag, change elevation, rotate, resize, duplicate, lock, change material or delete a proposal. | A below-ground deck is rejected. Boundary and house checks run before commit. Engineering support and field accuracy remain unknown. |
| Use geographic ink | Draft deck/path/area, inspect or refine numeric dimensions, then attach to terrain. | At pitch, choose ray-projected terrain or explicit horizontal intent. Touch tracing uses the tested tap-vertices fallback when the freehand drag fails. |
| Place a bench | Preview the footprint and confirm. The seating rule produces a reviewable proposal. | Bench is the one library asset in the integrated workflow. The textual deck tool is a separate bounded replay. |
| Organize variants | Branch the revision, pan/zoom the board and open a focused design. | A board wheel gesture leaves model geometry unchanged. Screenshot thumbnails avoid a live context for each card. |
| Review appearance | Toggle point, mesh, splat and hybrid views. Correct or reject a candidate class. | Report a failed registration. Use mesh when a removal exposes unseen content. Render again after edits; old views retain their revision identity. |

Raw input, proposal and accepted state have different lifetimes. Escape, pointer cancellation or a second finger releases a pending drawing transaction. Persist accepted marks and revisions with stable IDs. Use accessible labelled buttons and clear selection feedback. The scripts exercise keyboard controls and two contact points through Chromium device emulation. Screen-reader task completion, trackpad ergonomics and pen pressure have no participant evidence. [Gesture tests](../../research/spatial-canvas/editor/engine.test.js) · [Mobile smoke](../../research/spatial-canvas/editor/evidence/touch.jpg)

The arrow-plus-text case is represented by drawing and adding a note. Scribble-to-remove recognition, true 3D work-plane object authoring, full vertex/edge/house-face constraint editing and a general natural-language batch planner need further implementation and trials. Production grading and structural edits need their own validated commands with source-support checks. [Backlog](implementation-backlog.md)

The separate Nose Hill study lets a user click an actual digest-verified public terrain mesh. The local preview reports the covered area and datum-labelled level, then withholds the deck where its footprint crosses the dataset edge. It does not persist a residential design or infer physical support from gaps. [Park evidence](../../research/spatial-canvas/editor/evidence/park.json) · [Withheld preview](../../research/spatial-canvas/editor/evidence/park-withheld.jpg)
