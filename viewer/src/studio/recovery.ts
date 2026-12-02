// Recovery of the 3D renderer after a lost context or device. No DOM, so Node can test it.
//
// WebGL 2 fires `webglcontextrestored` when the browser gives the context back. WebGPU has no such
// event, and three's WebGPURenderer never clears its lost flag (`_isDeviceLost` stays true), so a
// lost WebGPU device is recovered by building a new adapter right away. Both paths use this
// module: one attempt at a time, a bounded number of tries (shared across losses) with a growing wait, a disposed scene is
// never touched, and after the last failure it gives up once and stays given up.

export interface Recoverable {
  readonly backend: "webgpu" | "webgl2";
  dispose(options?: { releaseContext?: boolean }): Promise<void>;
}

export interface RecoveryOptions<A extends Recoverable> {
  /** Backend of the adapter that was lost, read when each recovery starts. */
  backend(): A["backend"];
  /** Builds a new adapter. A canvas that holds a WebGL 2 context must stay on WebGL. */
  create(choice: "auto" | "webgl"): Promise<A>;
  /** Called with the new adapter, only while the scene is alive. */
  adopt(adapter: A): void;
  /** Called once, after the last failed attempt. */
  onGiveUp(error: unknown): void;
  isDisposed(): boolean;
  wait(ms: number): Promise<void>;
  /** Attempts in all, across losses, until an adapter stays up for `stableMs`. */
  maxRetries?: number;
  baseDelayMs?: number;
  stableMs?: number;
  now?(): number;
}

export interface Recovery {
  /** Resolves true when a new adapter was adopted. Concurrent calls share one recovery. */
  recover(): Promise<boolean>;
}

export function createRecovery<A extends Recoverable>(options: RecoveryOptions<A>): Recovery {
  const { maxRetries = 3, baseDelayMs = 500, stableMs = 30_000, now = () => Date.now() } = options;
  let running: Promise<boolean> | null = null;
  let gaveUp = false;
  // Attempts spent, kept across losses: a scene that loses its device on every frame must stop.
  // The budget is refilled only when an adopted adapter has stayed up for `stableMs`.
  let used = 0;
  let adoptedAt: number | null = null;

  async function attempts(): Promise<boolean> {
    if (adoptedAt !== null && now() - adoptedAt >= stableMs) used = 0;
    let last: unknown = new Error("the recovery budget was already spent");
    while (used < maxRetries) {
      if (options.isDisposed()) return false;
      if (used > 0) await options.wait(baseDelayMs * 2 ** (used - 1));
      if (options.isDisposed()) return false;
      used++;
      try {
        const fresh = await options.create(options.backend() === "webgl2" ? "webgl" : "auto");
        if (options.isDisposed()) {
          await fresh.dispose({ releaseContext: false });
          return false;
        }
        options.adopt(fresh);
        adoptedAt = now();
        return true;
      } catch (error) {
        last = error;
      }
    }
    if (options.isDisposed()) return false;
    gaveUp = true;
    options.onGiveUp(last);
    return false;
  }

  return {
    recover() {
      if (gaveUp) return Promise.resolve(false);
      running ??= attempts().finally(() => { running = null; });
      return running;
    },
  };
}
