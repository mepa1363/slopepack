// Client sync (spec 4.4, ADR 0029 D11/D12, ADR 0030): optimistic apply through History, a 300 ms
// debounced post, a rebase on 409 stale_revision, a back-off on `busy`, and an offline queue in
// injected storage. The browser wiring into Studio is not part of M1.
import { History } from "../doc/history.ts";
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

const opId = (op: unknown): string => (op as { op_id: string }).op_id;

export class Sync {
  history: History;
  status: Status = "saved";
  lastRefusal: string | null = null;
  engineValues: Record<string, unknown> = {};
  private revision = 0;
  private confirmed: string[] = []; // op ids of the server's log as last known
  private timer: unknown = null;
  private flushing: Promise<void> | null = null;
  private again = false;
  private attempts = 0;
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
    if (stored) {
      // Same revision: nobody else wrote, so the stored log (undo included) is exact.
      // Otherwise keep the server's log and replay only the stored ops it does not have.
      const same = stored.revision === server.revision;
      this.rebuild(same ? stored.ops : [...server.log, ...stored.ops.filter((op) => !this.confirmed.includes(opId(op)))]);
      if (this.hasChanges()) this.mark("dirty");
    }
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
    this.mark(this.hasChanges() ? "dirty" : "saved");
    this.cancelTimer();
    this.timer = this.o.clock.setTimeout(() => { this.timer = null; void this.run(); }, this.o.debounceMs);
  }

  private hasChanges(): boolean {
    const want = this.desired().map(opId);
    return want.length !== this.confirmed.length || want.some((id, i) => id !== this.confirmed[i]);
  }

  private mark(status: Status): void { this.status = status; }
  private cancelTimer(): void {
    if (this.timer !== null) this.o.clock.clearTimeout(this.timer);
    this.timer = null;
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
      const want = this.desired();
      const ids = want.map(opId);
      let common = 0;
      while (common < this.confirmed.length && common < ids.length && this.confirmed[common] === ids[common]) common += 1;
      const body: PostBody = { expected_revision: this.revision, ops: want.slice(common) };
      if (common < this.confirmed.length) body.base_cursor = common;
      this.mark("saving");
      try {
        const done = await this.o.transport.post(body);
        this.revision = done.revision;
        this.confirmed = ids;
        this.engineValues = { ...this.engineValues, ...done.engine_values };
        this.attempts = 0;
        this.lastRefusal = null;
        this.persist();
        this.mark(this.hasChanges() ? "dirty" : "saved");
      } catch (err) {
        await this.failed(err);
      }
    } while (this.again);
  }

  private async failed(err: unknown): Promise<void> {
    if (err instanceof ApiError && err.code === "stale_revision") {
      await this.resync(); // GET, rebuild, replay what the server does not have
      this.again = true;
    } else if (err instanceof ApiError && err.code === "busy") {
      this.retryLater("retrying");
    } else if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
      this.lastRefusal = err.code; // the server refused: the client's idea of the document was wrong
      await this.resync(true);
      this.persist();
      this.mark("saved");
    } else {
      this.retryLater("offline");
    }
  }

  private retryLater(status: Status): void {
    this.mark(status);
    const steps = this.o.backoffMs;
    const wait = steps[Math.min(this.attempts, steps.length - 1)];
    this.attempts += 1;
    this.cancelTimer();
    this.timer = this.o.clock.setTimeout(() => { this.timer = null; void this.run(); }, wait);
  }

  /** Take the server's log, then replay the ops it does not have. `discard` drops them instead. */
  private async resync(discard = false): Promise<void> {
    const mine = this.desired();
    const server = await this.o.transport.get();
    this.adopt(server);
    const known = new Set(server.log.map(opId));
    this.rebuild(discard ? server.log : [...server.log, ...mine.filter((op) => !known.has(opId(op)))]);
    this.persist();
  }

  private adopt(server: ServerDesign): void {
    this.revision = server.revision;
    this.confirmed = server.log.map(opId);
    this.history = new History(server.base);
    this.history.reset(server.log);
  }

  /** Make the history hold `ops`, dropping any op the document refuses. */
  private rebuild(ops: unknown[]): void {
    const base = this.history.base;
    this.history = new History(base);
    for (const op of ops) {
      try { this.history.push(op); } catch (err) { this.lastRefusal ??= (err as { code?: string }).code ?? "invalid"; }
    }
  }

  private persist(): void {
    try {
      const ops = this.desired();
      if (!this.hasChanges()) this.o.storage.removeItem(this.o.key);
      else this.o.storage.setItem(this.o.key, JSON.stringify({ revision: this.revision, ops }));
    } catch { /* storage can be blocked or full; syncing still works without it */ }
  }

  private readStored(): { revision: number; ops: unknown[] } | null {
    try {
      const text = this.o.storage.getItem(this.o.key);
      return text ? (JSON.parse(text) as { revision: number; ops: unknown[] }) : null;
    } catch {
      return null;
    }
  }
}
