// The op log, a cursor, undo and redo (spec 4.4). The document is fold(applyOp, base, ops[0..cursor]).
// A snapshot of the document is kept every SNAPSHOT_EVERY ops, so reaching any point applies at
// most SNAPSHOT_EVERY - 1 ops. One log, one cursor: options are tags on items (ADR 0029 D10).
import { applyOp } from "./apply.ts";
import type { Doc } from "./document.ts";

export const SNAPSHOT_EVERY = 50;
export type ApplyFn = (doc: Doc, op: unknown) => Doc;

export class History {
  readonly base: Doc;
  /** The whole log, including the redo tail after `cursor`. */
  ops: unknown[] = [];
  cursor = 0;
  doc: Doc;
  private snapshots = new Map<number, Doc>();
  private readonly apply: ApplyFn;

  constructor(base: Doc, apply: ApplyFn = applyOp) {
    this.base = base;
    this.doc = base;
    this.apply = apply;
    this.snapshots.set(0, base);
  }

  get canUndo(): boolean {
    return this.cursor > 0;
  }
  get canRedo(): boolean {
    return this.cursor < this.ops.length;
  }

  /** Apply an op after the cursor. The redo tail is dropped. A refused op throws and changes nothing. */
  push(op: unknown): Doc {
    const next = this.apply(this.doc, op);
    this.ops.length = this.cursor;
    for (const index of [...this.snapshots.keys()]) if (index > this.cursor) this.snapshots.delete(index);
    this.ops.push(op);
    this.cursor += 1;
    this.doc = next;
    if (this.cursor % SNAPSHOT_EVERY === 0) this.snapshots.set(this.cursor, next);
    return next;
  }

  undo(n = 1): Doc {
    return this.moveTo(this.cursor - n);
  }

  redo(n = 1): Doc {
    return this.moveTo(this.cursor + n);
  }

  /** Move the cursor to an index, clamped to the log. */
  moveTo(index: number): Doc {
    const target = Math.max(0, Math.min(this.ops.length, index));
    this.doc = this.docAt(target);
    this.cursor = target;
    return this.doc;
  }

  /** The document after the first `index` ops. */
  docAt(index: number): Doc {
    if (index < 0 || index > this.ops.length) throw new RangeError(`no op ${index}`);
    let start = index - (index % SNAPSHOT_EVERY);
    // Going forward from the cursor is shorter than from a snapshot when it is close.
    let doc = this.snapshots.get(start);
    if (this.cursor <= index && this.cursor >= start) {
      start = this.cursor;
      doc = this.doc;
    }
    if (doc === undefined) throw new Error(`snapshot ${start} is missing`);
    for (let i = start; i < index; i += 1) {
      doc = this.apply(doc, this.ops[i]);
      if ((i + 1) % SNAPSHOT_EVERY === 0) this.snapshots.set(i + 1, doc);
    }
    return doc;
  }
}
