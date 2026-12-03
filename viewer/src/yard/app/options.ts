// Option actions for the ribbons (APP-02): each is a `set_option` op through the store, so it is
// undoable and autosaved like any edit (ADR 0029 D10). No DOM here.
import {
  createOptionOp, deleteOptionOp, duplicateOptionOp, renameOptionOp, type Meta, type Slot,
} from "../hud/options-model.ts";
import type { Store } from "./store.ts";

/** Today in the user's own calendar (YYYY-MM-DD). Not `toISOString`: after 17:00 in Calgary that is already tomorrow in UTC. */
export const localDay = (d: Date = new Date()): string =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export interface OptionDeps {
  /** A fresh 32-hex id. */
  mint(): string;
  /** Today as YYYY-MM-DD. */
  now(): string;
}

export interface Options {
  create(): void;
  duplicate(slot: Slot): void;
  rename(slot: Slot, name: string): void;
  remove(slot: Slot): void;
  pick(slot: Slot): void;
}

export function createOptions(store: Store, deps: OptionDeps): Options {
  const meta = (): Meta => ({ op_id: deps.mint(), origin: "hand", at: deps.now() });
  return {
    create() {
      const { slot, op } = createOptionOp(store.state.doc, meta());
      store.dispatch(op);
      store.setActive(slot);
    },
    duplicate(slot) {
      const made = duplicateOptionOp(store.state.doc, slot, deps.mint, meta());
      store.dispatch(made.op);
      store.setActive(made.slot);
    },
    rename(slot, name) {
      store.dispatch(renameOptionOp(slot, name, meta())); // refuses a blank name before anything changes
    },
    remove(slot) {
      store.dispatch(deleteOptionOp(slot, meta()));
    },
    pick(slot) {
      store.setActive(slot);
    },
  };
}
