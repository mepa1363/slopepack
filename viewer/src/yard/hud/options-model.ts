// Option ribbons (M6-01, UI guide §5.2): the tabs and the ops behind rename, duplicate and delete.
// Options are tags on items and one op log (ADR 0029 D10), so every change here is a `set_option` op
// the caller dispatches. Undo is the log's own undo: deleting B and undoing brings B back with the
// same ids. No DOM here.
import { copyOptionOp } from "../doc/branches.ts";
import type { Doc, DesignOp } from "../doc/document.ts";
import * as copy from "./copy.ts";

export type Slot = "A" | "B" | "C";
export const SLOTS: readonly Slot[] = ["A", "B", "C"];

export interface Meta { op_id: string; origin: string; at: string; note?: string }
export type Mint = () => string;

export interface Tab { letter: Slot; name: string; active: boolean }

/** The tabs in A, B, C order for the options that exist. */
export function ribbonTabs(doc: Doc, active: Slot | null): Tab[] {
  return SLOTS.filter((s) => doc.options[s] !== undefined).map((s) => ({ letter: s, name: doc.options[s]!, active: s === active }));
}

export function freeSlot(doc: Doc): Slot | null {
  return SLOTS.find((s) => doc.options[s] === undefined) ?? null;
}

/** The schema allows 256 characters (code points). */
const clip = (name: string): string => Array.from(name).slice(0, 256).join("");

const leaf = (meta: Meta, fields: Record<string, unknown>): DesignOp => ({ op: "set_option", ...meta, ...fields }) as DesignOp;

/** A new empty option in the first free slot. Refused (throws) when A, B and C all exist. */
export function createOptionOp(doc: Doc, meta: Meta, name?: string): { slot: Slot; op: DesignOp } {
  const slot = freeSlot(doc);
  if (slot === null) throw new RangeError(copy.optionNoFreeSlot);
  return { slot, op: leaf(meta, { action: "create", slot, name: clip(name?.trim() || copy.optionName(slot)) }) };
}

export function renameOptionOp(slot: Slot, name: string, meta: Meta): DesignOp {
  if (!name.trim()) throw new RangeError(copy.optionNeedsName);
  return leaf(meta, { action: "rename", slot, name: clip(name.trim()) });
}

export function deleteOptionOp(slot: Slot, meta: Meta): DesignOp {
  return leaf(meta, { action: "delete", slot });
}

/** Copy `from` into the first free slot, every copied item with a new id. */
export function duplicateOptionOp(doc: Doc, from: Slot, mint: Mint, meta: Meta): { slot: Slot; op: DesignOp } {
  const slot = freeSlot(doc);
  if (slot === null) throw new RangeError(copy.optionNoFreeSlot);
  const name = copy.optionCopyName(doc.options[from] ?? copy.optionName(from));
  return { slot, op: copyOptionOp(doc, from, slot, mint, meta, name) };
}

/** Which option is active after a change: the same one, or the first that is left (null if none). */
export function activeAfter(doc: Doc, active: Slot | null): Slot | null {
  if (active !== null && doc.options[active] !== undefined) return active;
  return SLOTS.find((s) => doc.options[s] !== undefined) ?? null;
}
