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
  /** Draw `n` more frames, then idle (TRAA converges over several frames). Frames drawn for other reasons (a tween) count down too, so call it after the last change, tweens included. */
  settle(n: number): void;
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

/** Ambient motion stops requesting frames after this long without input (spec §8.1, M5-05). */
export const IDLE_MS = 10_000;
const MAX_AMBIENT_STEP_MS = 100;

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
  let settling = 0;

  const schedule = (at: number = clock.now()): void => {
    if (id === null && !disposed) {
      requestedAt = at;
      id = clock.request(frame);
    }
  };

  function frame(now: number): void {
    id = null;
    for (const step of [...tweens]) if (!step(now)) tweens.delete(step);
    // The wait since the frame was asked for, so idle time before a request never counts.
    const dt = now - Math.max(last, requestedAt);
    render(now, dt);
    // The wind clock moves only while awake (the previous frame was inside the idle window), so a
    // tween after 10 s idle cannot make plants sway and freeze in a new pose. Clamped so a hidden
    // tab or an input handler that runs after the frame stamp cannot jump or reverse it.
    if (ambient && last - lastInput < IDLE_MS) ambientMs += Math.min(Math.max(dt, 0), MAX_AMBIENT_STEP_MS);
    last = now;
    frames++;
    // A frame that follows on from this one starts at this frame's stamp, not after its render time.
    if (settling > 0) settling--;
    if (tweens.size > 0 || settling > 0 || (ambient && now - lastInput < IDLE_MS)) schedule(now);
  }

  return {
    invalidate: schedule,
    settle(n) {
      if (n <= 0) return;
      settling = Math.max(settling, n);
      schedule();
    },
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
