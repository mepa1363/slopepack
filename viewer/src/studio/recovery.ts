// Recovery of the 3D renderer after a lost context or device. No DOM, so Node can test it.
//
// WebGL 2 fires `webglcontextrestored` when the browser gives the context back. WebGPU has no such
// event, and three's WebGPURenderer never clears its lost flag (`_isDeviceLost` stays true), so a
// lost WebGPU device is recovered by building a new adapter right away. Both paths use this
// module: one attempt at a time, a bounded number of tries with a growing wait, a disposed scene is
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
  maxRetries?: number;
  baseDelayMs?: number;
}

export interface Recovery {
  /** Resolves true when a new adapter was adopted. Concurrent calls share one recovery. */
  recover(): Promise<boolean>;
}

export function createRecovery<A extends Recoverable>(options: RecoveryOptions<A>): Recovery {
  const { maxRetries = 3, baseDelayMs = 500 } = options;
  let running: Promise<boolean> | null = null;
  let gaveUp = false;

  async function attempts(): Promise<boolean> {
    let last: unknown;
    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      if (options.isDisposed()) return false;
      try {
        const fresh = await options.create(options.backend() === "webgl2" ? "webgl" : "auto");
        if (options.isDisposed()) {
          await fresh.dispose({ releaseContext: false });
          return false;
        }
        options.adopt(fresh);
        return true;
      } catch (error) {
        last = error;
        if (attempt < maxRetries) await options.wait(baseDelayMs * 2 ** (attempt - 1));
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
