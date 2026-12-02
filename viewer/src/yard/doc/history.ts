// The op log, a cursor, undo and redo (spec 4.4). The document is fold(applyOp, base, ops[0..cursor]).
// A snapshot of the document is kept every SNAPSHOT_EVERY ops, so reaching any point applies at
// most SNAPSHOT_EVERY - 1 ops. One log, one cursor: options are tags on items (ADR 0029 D10).
import { applyOp } from "./apply.ts";
import type { Doc } from "./document.ts";

export const SNAPSHOT_EVERY = 50;
export type ApplyFn = (doc: Doc, op: unknown) => Doc;

/** Freeze a document and everything in it, so no consumer can change a snapshot in place. */
function deepFreeze<T>(value: T): T {
  if (typeof value === "object" && value !== null && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const child of Object.values(value)) deepFreeze(child);
  }
  return value;
}

export class History {
  readonly base: Doc;
  /** The whole log, including the redo tail after `cursor`. Frozen copies of the pushed ops. */
  private log: unknown[] = [];
  private at = 0;
  /** The document at the cursor. Frozen: apply an op to get a new one. */
  doc: Doc;
  private snapshots = new Map<number, Doc>();
  private readonly apply: ApplyFn;

  constructor(base: Doc, apply: ApplyFn = applyOp) {
    this.base = deepFreeze(structuredClone(base));
    this.doc = this.base;
    this.apply = apply;
    this.snapshots.set(0, this.base);
  }

  get ops(): readonly unknown[] {
    return this.log;
  }
  get cursor(): number {
    return this.at;
  }

  /** Replace the log and the cursor (a rebase after the server's log changed, M1-06). */
  reset(ops: readonly unknown[], cursor = ops.length): Doc {
    this.log = ops.map((op) => deepFreeze(structuredClone(op)));
    this.at = 0;
    this.doc = this.base;
    this.snapshots = new Map([[0, this.base]]);
    return this.moveTo(cursor);
  }

  get canUndo(): boolean {
    return this.at > 0;
  }
  get canRedo(): boolean {
    return this.at < this.log.length;
  }

  /** Apply an op after the cursor. The redo tail is dropped. A refused op throws and changes nothing. */
  push(op: unknown): Doc {
    const kept = deepFreeze(structuredClone(op)); // later edits to `op` cannot reach the log
    const next = deepFreeze(this.apply(this.doc, kept));
    this.log.length = this.at;
    for (const index of [...this.snapshots.keys()]) if (index > this.at) this.snapshots.delete(index);
    this.log.push(kept);
    this.at += 1;
    this.doc = next;
    if (this.at % SNAPSHOT_EVERY === 0) this.snapshots.set(this.at, next);
    return next;
  }

  undo(n = 1): Doc {
    return this.moveTo(this.at - n);
  }

  redo(n = 1): Doc {
    return this.moveTo(this.at + n);
  }

  /** Move the cursor to an index, clamped to the log. */
  moveTo(index: number): Doc {
    if (!Number.isInteger(index)) throw new RangeError(`${index} is not an op index`);
    const target = Math.max(0, Math.min(this.log.length, index));
    this.doc = this.docAt(target);
    this.at = target;
    return this.doc;
  }

  /** The document after the first `index` ops. */
  docAt(index: number): Doc {
    if (!Number.isInteger(index) || index < 0 || index > this.log.length) throw new RangeError(`no op ${index}`);
    let start = index - (index % SNAPSHOT_EVERY);
    // Going forward from the cursor is shorter than from a snapshot when it is close.
    let doc = this.snapshots.get(start);
    if (this.at <= index && this.at >= start) {
      start = this.at;
      doc = this.doc;
    }
    if (doc === undefined) throw new Error(`snapshot ${start} is missing`);
    for (let i = start; i < index; i += 1) {
      doc = deepFreeze(this.apply(doc, this.log[i]));
    }
    return doc;
  }
}
