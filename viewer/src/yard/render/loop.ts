// On-demand frame loop (spec §8.1). Draws only when something asked for a frame; idle means
// nothing is scheduled. No imports from three or the DOM, so Node can test it with a fake clock.

export interface FrameClock {
  now(): number;
  request(cb: (t: number) => void): number;
  cancel(id: number): void;
}

export interface FrameLoop {
  /** Ask for a frame. Any number of calls before the next frame draw once. */
  invalidate(): void;
  /** Run `step(now)` every frame until it returns false. Returns a canceller. */
  tween(step: (now: number) => boolean): () => void;
  /** Keep drawing every frame for ambient motion (wind) until IDLE_MS passes with no `input()`. */
  setAmbient(on: boolean): void;
  /** The user did something (pointer, wheel, key). Restarts the idle window; wakes ambient motion. */
  input(): void;
  /** Milliseconds of drawn-frame time while ambient was on: the clock the wind reads. Frozen when idle. */
  readonly ambientMs: number;
  readonly frames: number;
  readonly pending: boolean;
  dispose(): void;
}

function browserClock(): FrameClock {
  return {
    now: () => performance.now(),
    request: (cb) => requestAnimationFrame(cb),
    cancel: (id) => cancelAnimationFrame(id),
  };
}

/** Ambient motion stops requesting frames after this long without input (spec §9, M5-05). */
export const IDLE_MS = 10_000;

export function createLoop(
  render: (now: number, dt: number) => void,
  clock: FrameClock = browserClock(),
): FrameLoop {
  let id: number | null = null;
  let frames = 0;
  let last = clock.now();
  let requestedAt = last;
  let disposed = false;
  let ambient = false;
  let lastInput = last;
  let ambientMs = 0;
  const tweens = new Set<(now: number) => boolean>();

  const schedule = (): void => {
    if (id === null && !disposed) {
      requestedAt = clock.now();
      id = clock.request(frame);
    }
  };

  function frame(now: number): void {
    id = null;
    for (const step of [...tweens]) if (!step(now)) tweens.delete(step);
    // The wait since the frame was asked for, so idle time before a request never counts.
    render(now, now - Math.max(last, requestedAt));
    if (ambient) ambientMs += now - Math.max(last, requestedAt);
    last = now;
    frames++;
    if (tweens.size > 0 || (ambient && now - lastInput < IDLE_MS)) schedule();
  }

  return {
    invalidate: schedule,
    setAmbient(on) {
      ambient = on;
      if (on) {
        lastInput = clock.now();
        schedule();
      }
    },
    input() {
      lastInput = clock.now();
      if (ambient) schedule();
    },
    get ambientMs() {
      return ambientMs;
    },
    tween(step) {
      tweens.add(step);
      schedule();
      return () => void tweens.delete(step);
    },
    get frames() {
      return frames;
    },
    get pending() {
      return id !== null;
    },
    dispose() {
      disposed = true;
      tweens.clear();
      if (id !== null) clock.cancel(id);
      id = null;
    },
  };
}
