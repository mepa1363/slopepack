# Yard app core

The composition root that turns the Yard Designer building blocks into one running app. It mounts
in Studio at `?ui=yard` and loads lazily, so the contractor views never pay for it. Code:
`viewer/src/yard/app/`. Decisions: ADR 0029. Experience: `YARD_DESIGNER_SPEC.md` §2–§3.

```
studio/main.ts --?ui=yard--> import("../yard/app/mount")      (a lazy chunk)
mount.ts:  surfaces/*/index.ts (glob) -> registry
           project design -> Sync (client.ts) -> store
           viewport (adapter + frame loop + world) , <App/> (header, verb rail, panel)
           key and pointer routers -> global keys, then the active surface
```

`route.ts` (`isYardUi`) has no imports; it is the only app file Studio's entry imports statically.
The Studio build keeps `scene3d.ts` as the first-frame entry; `mount.ts` is a dynamic entry and
`tests/viewer/test_bundle_budget.py` fails if it joins the first-frame set.

## Add a surface (the contract)

A surface is everything one verb adds. Create **a folder** `viewer/src/yard/app/surfaces/<name>/`
with an `index.ts` whose default export is a `Surface`. No shared list is edited, so surface PRs
never conflict with each other. `surfaces/light/` is the working example; Light (M7) edits it in place.

```ts
interface Surface {
  verb: "shape" | "build" | "plant" | "paint" | "light" | "compare"; // one surface per verb
  Panel: Component<{ ctx: AppContext }>;           // the verb's panel (Solid). Strings from hud/copy.ts
  sceneLayer?(host: SceneHost, ctx: AppContext): () => void; // add objects to host.root; return the disposer
  tools?: Tool[];                                  // pointer tools: down / move / up / cancel
  keys?: Record<string, (ctx: AppContext) => void>; // keys that fire while this verb is active
}
interface AppContext { store: Store; host: SceneHost }   // host = { root: Group, invalidate() }
```

Rules the registry and tests enforce:

- One surface per verb; a second throws `surface for verb "x" is already registered`.
- Reserved keys `1`–`6`, `z`, `Z`, `Escape`, `p`/`P` (Precise panel) belong to the app; binding one throws. Letters match case-insensitively.
- Surfaces import the app's shared modules (`../../surface.ts`) and the yard building blocks, never
  another surface's folder, and never `scene3d.ts`. Studio code never imports the app.
- HUD text lives in `hud/copy.ts` (`test_hud_copy.py` scans `app/**/*.tsx`).
- A `sceneLayer` redraws from `ctx.store.subscribe`; it calls `host.invalidate()` after a change.
  `version` bumps on every selection, tool or look change too, so rebuild geometry only when
  `state.doc !== previous.doc` (documents are frozen, with a new identity per change).
- Surfaces are bundled into the one lazy `mount` chunk (200,000 B gzip budget). Load heavy
  dependencies (manifold, tree assets, Spark) with a dynamic `import()` inside the surface.
- A tool's `cancel` runs on Escape, on a verb change and on `pointercancel`. A tool that returns true
  from `down` owns that pointer until `up` or `cancel`; other pointers (a second finger) are the camera's.
- All edits go through `ctx.store.dispatch(op)` (a design op): optimistic apply, undo and the
  300 ms autosave come from Sync. A browser-side number is a labelled preview; the engine's value
  replaces it by id (`store.sync.engineValues`).

## Store

`createStore(sync, tier)` (`store.ts`, no three.js, no Solid). State: `ready`, `doc`, `version`, `active` (the option being edited), `saveStatus` (Sync's: saved, dirty,
saving, retrying, offline), `verb`, `selection` (pruned to live ids after every change, undo included), `tool`, `look`, `tier`.
Sync changes that nobody asked for (a rebase after a 409, a refused op, engine values) also update the
store (`Sync.onChange`), so a layer sees the engine's value replace a preview. Methods: `load`, `dispatch` (throws `design not loaded` before load), `undo`, `redo`, `refresh`,
`setVerb` and `setActive` (cancel and clear the tool; `setActive` also clears the selection), `disarm`, `select`, `setTool`, `setLook`, `subscribe`.

## Routing order

Typing in a field → ignored. Then: `1`–`6` verb; `z` undo, `Z` redo; `Escape` cancels the armed
tool; the active surface's `keys`. Pointer events go to the armed tool of the active verb.

## Not in this skeleton yet

Terrain, cameras, sun, post and labels in the viewport; Playwright journeys for undo/redo and the Light look. They follow in later APP PRs; the contract above
does not change for them.

## Loading flow

The app opens the project's design (`GET /design`) through Sync, then shows the option ribbons
(`options.ts`: create, duplicate, rename, delete and switch are `set_option` ops, so they undo and
autosave like any edit) and Sync's save status. A project with no options is normal: the engine offers
starters for A, and "New option" creates A.

Starters (`starters.ts`, M6-03): the engine proposes layouts as deterministic `template` ops for an empty
option (`GET /starters/<slot>`); applying one is one `batch`, so one undo removes it. The offer controller
asks only after the app's edits have reached the engine (status `saved`), ties a card to the document it was
made for (a slot that now exists, or another active option, drops it at once), ignores a late answer for an
option that is no longer active, and turns a refused starter into a message, never a thrown error. The
engine's label and reasons are shown as written. Op dates are the user's local calendar day (`localDay`).
