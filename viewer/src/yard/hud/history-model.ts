// The history scrubber (M6-05, UI guide §5.14): one dot per op, with an icon for who made it (a hand,
// a speech bubble for chat, a sparkle for a template). Scrubbing is a read: `scrubDoc` shows the
// document after the first k ops without moving the cursor; `commitScrub` moves the cursor with the
// log's own undo and redo, so nothing is rewritten. No DOM here.
import type { Doc } from "../doc/document.ts";
import type { History } from "../doc/history.ts";

export type Icon = "hand" | "bubble" | "sparkle" | "gear";
const ICONS: Record<string, Icon> = { hand: "hand", chat: "bubble", template: "sparkle", migration: "gear" };

export function originIcon(origin: string): Icon {
  const icon = ICONS[origin];
  if (icon === undefined) throw new RangeError(`unknown op origin ${origin}`);
  return icon;
}

export interface Dot { index: number; origin: string; icon: Icon; applied: boolean }

/** One dot per top-level op (a batch is one dot, one undo step). `index` is the cursor after it. */
export function timeline(history: History): Dot[] {
  return history.ops.map((op, i) => {
    const origin = (op as { origin: string }).origin;
    return { index: i + 1, origin, icon: originIcon(origin), applied: i < history.cursor };
  });
}

/** The document after the first k ops (0 is the base), whatever the cursor is. */
export function scrubDoc(history: History, k: number): Doc {
  return history.docAt(k);
}

/** Move the cursor to k through undo and redo. */
export function commitScrub(history: History, sync: { undo(n: number): void; redo(n: number): void }, k: number): void {
  if (!Number.isInteger(k) || k < 0 || k > history.ops.length) throw new RangeError(`no op ${k}`);
  const at = history.cursor;
  if (k < at) sync.undo(at - k);
  else if (k > at) sync.redo(k - at);
}
