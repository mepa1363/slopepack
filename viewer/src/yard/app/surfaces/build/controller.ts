// Build controller (SURF-build): the ghost, the handles and the Precise edits as plain TypeScript,
// so node can test them. Every change to the design goes through `store.dispatch`; nothing here
// touches three.js or the DOM. The ground (house frame, snap segments) comes in as `SiteInfo`.
import type { Store } from "../../store.ts";
import { OBJECT_KINDS, type ObjectKind } from "../../../catalog/kinds.ts";
import { createGhost } from "../../../interact/ghost.ts";
import { Gesture, handlesFor, type Handle, type MoveOptions } from "../../../interact/handles.ts";
import type { HouseFrame, Pt } from "../../../interact/snap.ts";
import { preciseEditOp } from "../../../hud/precise-model.ts";

/** What the ground gives the controller: the house frame and the edges placement snaps to (EPSG:2955). */
export interface SiteInfo { frame: HouseFrame | null; segments: [Pt, Pt][] }
export interface BuildDeps {
  store: Store;
  mint: () => string;
  today: () => string;
  site: SiteInfo;
}
type Slot = "A" | "B" | "C";

/** The option being edited: the app's `active` when it has one, else A. */
export function activeOption(store: Store): Slot {
  const a = (store.state as unknown as { active?: Slot }).active;
  if (a) return a;
  const first = (["A", "B", "C"] as const).find((k) => Object.hasOwn(store.state.doc.options, k));
  return first ?? "A";
}
/** A design with no option yet gets option A, so the first placement works. Returns the slot to use. */
export function ensureOption(store: Store, mint: () => string, at: string): Slot {
  const slot = activeOption(store);
  if (!Object.hasOwn(store.state.doc.options, slot)) {
    store.dispatch({ op: "set_option", op_id: mint(), origin: "hand", at, action: "create", slot, name: `Option ${slot}` });
  }
  return slot;
}

export function createBuildController(deps: BuildDeps) {
  const { store, mint, today, site } = deps;
  let ghost: ReturnType<typeof createGhost> | null = null;
  let picked: ObjectKind | null = null;
  let moved = false;
  const gesture = new Gesture();
  let gesturing = false;
  const meta = () => ({ opId: mint(), at: today() });
  const find = (id: string) => {
    const o = store.state.doc.objects.find((x) => x.id === id);
    if (!o) throw new Error("That object is not in this design.");
    return o;
  };

  return {
    pick(kind: string): void {
      if (!(OBJECT_KINDS as readonly string[]).includes(kind)) throw new Error(`\`${kind}\` is not something that can be built.`);
      picked = kind as ObjectKind;
      moved = false;
      ghost = createGhost({ kind: picked, frame: site.frame, segments: site.segments });
    },
    picked: (): ObjectKind | null => picked,
    hasGhost: (): boolean => ghost !== null && moved,
    move(p: Pt, o: { alt: boolean }): Pt | null {
      if (!ghost) return null;
      moved = true;
      return ghost.move(p, o);
    },
    nudge(dx: number, dy: number): void { if (ghost && moved) ghost.nudge(dx, dy); },
    rotate(): void { ghost?.rotate(); },
    ghostCentre: (): Pt | null => (ghost && moved ? ghost.centre() : null),
    ghostFootprint: (): Pt[] | null => (ghost && moved ? ghost.footprint() : null),
    /** Commit the ghost as one `add` op, select the new object and return its id. The ghost stays armed. */
    place(): string {
      if (!ghost || !moved) throw new Error("Move the pointer over the yard before placing.");
      const id = mint();
      const option = ensureOption(store, mint, today());
      const op = ghost.commit({ option, at: today(), id, opId: mint() });
      store.dispatch(op);
      store.select([id]);
      return id;
    },
    /** Drop the ghost without an op. */
    cancel(): void { ghost = null; picked = null; moved = false; },

    handles: (id: string): Handle[] => handlesFor(find(id)),
    beginHandle(id: string, which: Handle | Handle["type"], grabDeg = 0): void {
      const o = find(id);
      const h = typeof which === "string" ? handlesFor(o).find((x) => x.type === which) : which;
      if (!h) throw new Error("This object has no such handle.");
      gesture.begin(o, h, grabDeg);
      gesturing = true;
    },
    dragHandle(value: number, opts: MoveOptions = {}): void { if (gesturing) gesture.move(value, opts); },
    /** One `update` op for the whole drag, or none when the snapped change is zero. */
    endHandle(): boolean {
      if (!gesturing) return false;
      gesturing = false;
      const op = gesture.end(meta());
      if (!op) return false;
      store.dispatch(op);
      return true;
    },
    /** Drop a drag without an op (Escape, or the browser took the pointer). */
    abortHandle(): void {
      if (!gesturing) return;
      gesturing = false;
      gesture.end(meta());
    },
    remove(id: string): void {
      find(id);
      store.dispatch({ op: "remove", op_id: mint(), origin: "hand", at: today(), id });
    },
    /** A typed number in the Precise panel: one `update`, src "user". */
    precise(id: string, name: string, value: number): void {
      store.dispatch(preciseEditOp(find(id), name, value, meta()));
    },
  };
}
export type BuildController = ReturnType<typeof createBuildController>;
