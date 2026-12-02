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

export function createLoop(
  render: (now: number, dt: number) => void,
  clock: FrameClock = browserClock(),
): FrameLoop {
  let id: number | null = null;
  let frames = 0;
  let last = clock.now();
  let requestedAt = last;
  let disposed = false;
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
    last = now;
    frames++;
    if (tweens.size > 0) schedule();
  }

  return {
    invalidate: schedule,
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
