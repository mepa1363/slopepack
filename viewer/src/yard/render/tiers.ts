// Quality tiers and adaptive pixel ratio (spec §9.2). Pure logic, no DOM, so Node tests it.
// The per-tier numbers are provisional: M0-05 measures them on real devices and locks them in ADR 0029.

export type Tier = "low" | "medium" | "high";

export interface TierSettings {
  shadowMap: number;
  gtao: boolean;
  grassBlades: number;
  plantLodBias: number;
  terrainCells: number;
}

export const TIERS: Record<Tier, TierSettings> = {
  low: { shadowMap: 1024, gtao: false, grassBlades: 10_000, plantLodBias: 1.5, terrainCells: 128 },
  medium: { shadowMap: 2048, gtao: true, grassBlades: 50_000, plantLodBias: 1, terrainCells: 256 },
  high: { shadowMap: 4096, gtao: true, grassBlades: 300_000, plantLodBias: 0.75, terrainCells: 512 },
};

export interface TierInput {
  backend: "webgpu" | "webgl2";
  /** navigator.deviceMemory, in GB, where the browser offers it. */
  deviceMemory: number | undefined;
  /** Time of the two-second start-up micro-benchmark, per frame, in ms. */
  microBenchMs: number | undefined;
  phone: boolean;
}

export function chooseTier(input: TierInput): Tier {
  if (input.deviceMemory !== undefined && input.deviceMemory < 4) return "low";
  // Not measured yet (M0-05 adds the benchmark): never better than medium.
  const bench = input.microBenchMs;
  if (bench !== undefined && bench > 30) return "low";
  if (bench !== undefined && input.backend === "webgpu" && !input.phone && bench <= 15) return "high";
  return "medium";
}

export interface DprRange {
  min: number;
  max: number;
  step: number;
  /** Starting ratio, normally min(devicePixelRatio, max). Defaults to max. */
  start?: number;
}

export const PHONE_DPR: DprRange = { min: 1, max: 1.75, step: 0.25 };
export const LAPTOP_DPR: DprRange = { min: 1, max: 2, step: 0.25 };

const DOWN_WINDOW = 30; // frames
const DOWN_ABOVE_MS = 1000 / 30; // slower than 30 fps on average
const UP_WINDOW = 120; // frames
const UP_BELOW_MS = 20; // comfortably faster than 30 fps, well clear of the down threshold
const HOLD_START_MS = 10_000; // after a step up is undone by a step down, no step up for this long
const HOLD_MAX_MS = 300_000; // doubling on each repeat, up to this

export interface DprController {
  readonly dpr: number;
  /** Feed one frame time in ms. May change `dpr` by one step. */
  push(frameMs: number): void;
}

/**
 * Pass the real frame time (the wait from request to frame, see loop.ts), not the input cadence.
 * Steps down after 30 frames averaging slower than 30 fps, and up after 120 frames averaging under
 * 20 ms. The gap between the two thresholds is the hysteresis band; after any step the matching
 * window must refill before the next one, so a step can never be undone by the frames that caused it.
 */
export function createDprController(range: DprRange): DprController {
  let dpr = Math.min(range.max, Math.max(range.min, range.start ?? range.max));
  const frames: number[] = [];
  let sinceChange = 0;
  let elapsedMs = 0;
  let lastStep: "up" | "down" | null = null;
  let holdMs = HOLD_START_MS;
  let blockUpUntil = 0;
  const mean = (n: number): number => {
    let sum = 0;
    for (let i = frames.length - n; i < frames.length; i++) sum += frames[i];
    return sum / n;
  };
  return {
    get dpr() {
      return dpr;
    },
    push(frameMs) {
      frames.push(frameMs);
      elapsedMs += frameMs;
      if (frames.length > UP_WINDOW) frames.shift();
      sinceChange++;
      if (sinceChange >= DOWN_WINDOW && frames.length >= DOWN_WINDOW && mean(DOWN_WINDOW) > DOWN_ABOVE_MS && dpr > range.min) {
        // A step down right after a step up means the higher ratio does not fit: stop trying it
        // for a while, and for twice as long the next time. This ends any limit cycle (a frame
        // time that jumps by a whole vsync when the ratio goes up one step).
        if (lastStep === "up") {
          blockUpUntil = elapsedMs + holdMs;
          holdMs = Math.min(HOLD_MAX_MS, holdMs * 2);
        }
        dpr = Math.max(range.min, dpr - range.step);
        sinceChange = 0;
        lastStep = "down";
      } else if (sinceChange >= UP_WINDOW && frames.length >= UP_WINDOW && mean(UP_WINDOW) < UP_BELOW_MS && dpr < range.max
        && elapsedMs >= blockUpUntil) {
        dpr = Math.min(range.max, dpr + range.step);
        sinceChange = 0;
        lastStep = "up";
      }
    },
  };
}

/** Near-field grass radius around the camera target, in metres (spec §8.3, M5-04). */
export const grassRadiusM = (phone: boolean): number => (phone ? 8 : 15);
