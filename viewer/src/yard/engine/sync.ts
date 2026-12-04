// Client sync (spec 4.4, ADR 0029 D11/D12, ADR 0030): optimistic apply through History, a 300 ms
// debounced post, a rebase on 409 stale_revision, a back-off on `busy`, and an offline queue in
// injected storage. The browser wiring into Studio is not part of M1.
import { History } from "../doc/history.ts";
import { canonicalJson } from "../doc/canonical.ts";
import type { Doc } from "../doc/document.ts";

export interface ServerDesign { revision: number; base: Doc; log: any[]; cursor: number }
export interface PostBody { expected_revision: number; base_cursor?: number; ops: unknown[] }
export interface PostResult { revision: number; cursor: number; engine_values: Record<string, unknown> }
export interface Transport {
  get(): Promise<ServerDesign>;
  post(body: PostBody): Promise<PostResult>;
}
export interface Clock {
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
}
export interface Storage { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }

/** An HTTP answer that is not a success. `current` is the server's revision on a stale write. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly current: number | undefined;
  constructor(status: number, code: string, current?: number) {
    super(`${status} ${code}`);
    this.status = status;
    this.code = code;
    this.current = current;
  }
}

export type Status = "saved" | "dirty" | "saving" | "retrying" | "offline";
export interface SyncOptions {
  transport: Transport;
  storage: Storage;
  clock: Clock;
  /** Storage key, one per project. */
  key: string;
  debounceMs?: number;
  /** Back-off steps after a busy or failed post, in ms. */
  backoffMs?: number[];
}

/** Server codes that mean "this op is wrong" (design_ops codes, origin, cursor). Anything else is retried. */
const REFUSALS = new Set([
  "unknown_id", "removed_id", "id_reused", "no_option", "not_a_param", "missing_geometry", "ungrounded_number",
  "not_supported", "not_implemented", "bed_in_use", "invalid", "origin", "cursor",
]);
/** The server accepts at most this many ops in one post. */
export const MAX_POST_OPS = 200;
const MAX_REBASES = 3;

const opId = (op: unknown): string => (op as { op_id: string }).op_id;
const same = (a: string[], b: string[]): boolean => a.length === b.length && a.every((id, i) => id === b[i]);

interface Stored { revision: number; confirmed: string[]; ops: unknown[] }

export class Sync {
  history: History;
  status: Status = "saved";
  lastRefusal: string | null = null;
  /** True when a rebase had to drop a local undo of ops the server still holds. */
  undoLost = false;
  engineValues: Record<string, unknown> = {};
  /** Called after the history, status or engine values changed without a caller asking (a rebase, a post). */
  onChange: (() => void) | null = null;
  private revision = 0;
  private confirmed: string[] = []; // op ids of the server's log as last known
  private timer: unknown = null;
  private timerIsBackoff = false;
  private flushing: Promise<void> | null = null;
  /** Id list the in-flight post will leave behind if it lands. Null when no post is waiting. */
  private inflightIds: string[] | null = null;
  private again = false;
  private attempts = 0;
  private rebases = 0;
  private readonly o: Required<SyncOptions>;

  constructor(options: SyncOptions) {
    this.o = { debounceMs: 300, backoffMs: [500, 1000, 2000, 5000], ...options };
    this.history = new History({} as Doc);
  }

  /** The ops the client wants the server's log to be: the log up to the cursor. */
  private desired(): unknown[] {
    return this.history.ops.slice(0, this.history.cursor);
  }

  /** Fetch the server's design, then restore the offline queue on top of it. */
  async load(): Promise<void> {
    const server = await this.o.transport.get();
    const stored = this.readStored();
    this.adopt(server);
    if (!stored) return;
    const serverIds = server.log.map(opId);
    if (stored.revision === server.revision && same(stored.confirmed, serverIds)) {
      this.replace(server.base, stored.ops); // nobody else wrote: the stored log, undo included, is exact
    } else {
      const known = new Set(serverIds);
      this.rebuildOn(server, stored.ops.filter((op) => !known.has(opId(op)) && !stored.confirmed.includes(opId(op))));
    }
    if (this.hasChanges()) this.changed(); // post what a reload left behind
  }

  /** Apply an op now (optimistic), persist it, and post after the debounce. Throws if refused. */
  dispatch(op: unknown): void {
    this.history.push(op);
    this.changed();
  }
  undo(n = 1): void { this.history.undo(n); this.changed(); }
  redo(n = 1): void { this.history.redo(n); this.changed(); }

  /** Post now (a commit, such as the end of a drag). */
  flush(): void {
    this.cancelTimer();
    void this.run();
  }

  /** Resolves when no post is in flight. A pending back-off timer does not hold it. */
  async whenIdle(): Promise<void> {
    await Promise.resolve();
    while (this.flushing) await this.flushing;
  }

  private changed(): void {
    this.persist();
    // confirmed is still the last answer while a post is in flight, so a redo that
    // restores that list has not reached the server. Leave the status at saving, but
    // still tell listeners: a history scrub calls redo directly and would otherwise
    // keep drawing the undone document until the post returns.
    if (this.flushing === null || this.hasChanges()) this.mark(this.hasChanges() ? "dirty" : "saved");
    else this.onChange?.();
    if (this.timerIsBackoff) return; // a back-off in progress is not shortened by an edit
    this.cancelTimer();
    this.timer = this.o.clock.setTimeout(() => { this.timer = null; void this.run(); }, this.o.debounceMs);
  }

  private hasChanges(): boolean {
    return !same(this.desired().map(opId), this.confirmed);
  }

  private mark(status: Status): void { this.status = status; this.onChange?.(); }
  private cancelTimer(): void {
    if (this.timer !== null) this.o.clock.clearTimeout(this.timer);
    this.timer = null;
    this.timerIsBackoff = false;
  }

  private run(): Promise<void> {
    if (this.flushing) { this.again = true; return this.flushing; }
    this.flushing = this.send().finally(() => { this.flushing = null; });
    return this.flushing;
  }

  private async send(): Promise<void> {
    do {
      this.again = false;
      if (!this.hasChanges()) { this.mark("saved"); continue; }
      const ids = this.desired().map(opId);
      let common = 0;
      while (common < this.confirmed.length && common < ids.length && this.confirmed[common] === ids[common]) common += 1;
      const chunk = this.desired().slice(common, common + MAX_POST_OPS);
      const body: PostBody = { expected_revision: this.revision, ops: chunk };
      if (common < this.confirmed.length) body.base_cursor = common;
      const landed = ids.slice(0, common + chunk.length);
      this.inflightIds = landed;
      this.mark("saving");
      try {
        const done = await this.o.transport.post(body);
        if (done.cursor !== landed.length) throw new ApiError(409, "stale_revision"); // the logs have drifted
        this.revision = done.revision;
        this.confirmed = landed;
        this.inflightIds = null;
        this.engineValues = { ...this.engineValues, ...done.engine_values };
        this.onChange?.();
        this.attempts = 0;
        this.rebases = 0;
        this.lastRefusal = null;
        this.persist();
        this.mark(this.hasChanges() ? "dirty" : "saved");
        if (this.hasChanges()) this.again = true; // the next chunk
      } catch (err) {
        this.inflightIds = null;
        await this.failed(err);
      } finally {
        this.inflightIds = null;
      }
    } while (this.again);
  }

  private async failed(err: unknown): Promise<void> {
    try {
      if (err instanceof ApiError && err.code === "stale_revision") {
        this.rebases += 1;
        if (this.rebases > MAX_REBASES) return this.retryLater("retrying");
        await this.resync(false); // GET, rebuild, replay what the server does not have
        this.again = true;
      } else if (err instanceof ApiError && err.code === "busy") {
        this.retryLater("retrying");
      } else if (err instanceof ApiError && REFUSALS.has(err.code)) {
        this.lastRefusal = err.code; // the server refused the ops: they are wrong, not late
        await this.resync(true);
        this.persist();
        this.mark("saved");
      } else {
        this.retryLater("offline"); // a transport failure or an answer that says nothing about the ops
      }
    } catch {
      this.retryLater("offline"); // the GET failed, or the server's log would not apply here
    }
  }

  private retryLater(status: Status): void {
    this.mark(status);
    const steps = this.o.backoffMs;
    const wait = steps[Math.min(this.attempts, steps.length - 1)];
    this.attempts += 1;
    this.cancelTimer();
    this.timerIsBackoff = true;
    this.timer = this.o.clock.setTimeout(() => { this.timer = null; this.timerIsBackoff = false; void this.run(); }, wait);
  }

  /**
   * Take the server's log, then replay only the local ops that never reached it. Ops the server
   * dropped (another client's undo) stay dropped, and a local undo of ops the server still holds
   * is given up (`undoLost`). `discard` drops the local ops too.
   */
  private async resync(discard: boolean): Promise<void> {
    const server = await this.o.transport.get();
    const unconfirmed = this.desired().filter((op) => !this.confirmed.includes(opId(op))); // after the await: no op is lost
    const serverIds = server.log.map(opId);
    const untouched = same(serverIds, this.confirmed) && canonicalJson(server.base) === canonicalJson(this.history.base);
    if (untouched && !discard) { // only the revision moved: keep the history, undo included
      this.revision = server.revision;
      return;
    }
    const pendingUndo = this.confirmed.some((id, i) => this.desired().map(opId)[i] !== id) && !untouched;
    this.adopt(server);
    const known = new Set(serverIds);
    this.rebuildOn(server, discard ? [] : unconfirmed.filter((op) => !known.has(opId(op))));
    if (pendingUndo) this.undoLost = true;
  }

  /** The history of the server's log (it must apply: a refusal throws), then local ops on top. */
  private rebuildOn(server: ServerDesign, local: unknown[]): void {
    this.adopt(server);
    for (const op of local) {
      try { this.history.push(op); } catch (err) { this.lastRefusal ??= (err as { code?: string }).code ?? "invalid"; }
    }
    this.persist();
    this.onChange?.();
  }

  private adopt(server: ServerDesign): void {
    const next = new History(server.base);
    next.reset(server.log); // throws when the client cannot apply the server's own log
    this.history = next;
    this.onChange?.();
    this.revision = server.revision;
    this.confirmed = server.log.map(opId);
  }

  /** A history of exactly `ops` on `base`, dropping any op the document refuses. */
  private replace(base: Doc, ops: unknown[]): void {
    this.history = new History(base);
    for (const op of ops) {
      try { this.history.push(op); } catch (err) { this.lastRefusal ??= (err as { code?: string }).code ?? "invalid"; }
    }
  }

  /**
   * The in-flight post will shorten the log, and a redo has restored the last known ids.
   * Queue the full log under that shorter id list so a reload replays the tail.
   */
  private parkedRedo(): string[] | null {
    const inflight = this.inflightIds;
    if (!inflight || !same(this.desired().map(opId), this.confirmed)) return null;
    if (inflight.length >= this.confirmed.length) return null;
    if (!inflight.every((op, i) => op === this.confirmed[i])) return null;
    return inflight;
  }

  private persist(): void {
    try {
      const parked = this.parkedRedo();
      if (parked) {
        this.o.storage.setItem(this.o.key, JSON.stringify({ revision: this.revision, confirmed: parked, ops: this.desired() }));
        return;
      }
      if (!this.hasChanges()) this.o.storage.removeItem(this.o.key);
      else this.o.storage.setItem(this.o.key, JSON.stringify({ revision: this.revision, confirmed: this.confirmed, ops: this.desired() }));
    } catch { /* storage can be blocked or full; syncing still works without it */ }
  }

  private readStored(): Stored | null {
    try {
      const text = this.o.storage.getItem(this.o.key);
      return text ? (JSON.parse(text) as Stored) : null;
    } catch {
      return null;
    }
  }
}
