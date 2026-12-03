// Sun-hours map and plant sun-fit (M4-10, spec §13.2). Lazy: the worker and the kernel client load only
// when the person asks for the map. Hours are `inferred` (a model of the sun), never `measured`.
import type { SunGrid, House, Crown, SunHoursResult } from "../../../kernel/sunhours.ts";
import { sunFit, type FitStatus } from "../../../kernel/sunhours.ts";
import type { Species } from "../../../catalog/species.ts";

/** What the ground must give the map; absent inputs mean the map says "not known" instead of guessing. */
export interface SunInputs { grid: SunGrid; houses: House[]; crowns: Crown[]; lat: number; lon: number }
export interface SunMap { grid: SunGrid; result: SunHoursResult }

const DAY_MS = 24 * 3600e3;

/** Run the model for one local solar day of `day` (`YYYY-MM-DD`): from local mean solar midnight, `lon / 15` hours off UTC midnight. Spawns the worker lazily and ends it after. */
export async function runSunMap(inputs: SunInputs, day: string): Promise<SunMap> {
  const [{ KernelClient }, { unpackHours }] = await Promise.all([import("../../../kernel/client.ts"), import("../../../kernel/sunhours.ts")]);
  const worker = new Worker(new URL("../../../worker/sunhours.worker.ts", import.meta.url), { type: "module" });
  try {
    const client = new KernelClient(worker as unknown as ConstructorParameters<typeof KernelClient>[0]);
    const start = Date.parse(`${day}T00:00:00Z`) - (inputs.lon / 15) * 3600e3;
    const dead = new Promise<never>((_, reject) => { worker.onerror = (e) => { reject(new Error(e.message || "the sun worker did not start")); }; });
    const packed = await Promise.race([client.sunHours({ ...inputs, startMs: start, endMs: start + DAY_MS }), dead]);
    return { grid: inputs.grid, result: unpackHours(packed as Float32Array) };
  } finally {
    worker.terminate();
  }
}

/** The fit of `species` at local (x, y): the low-high hours and whether they suit the plant. */
export function fitAt(map: SunMap, x: number, y: number, species: Pick<Species, "sun">): { status: FitStatus; low: number | null; high: number | null } {
  const { grid: g, result } = map;
  const c = Math.floor((x - g.x0) / g.cell), r = Math.floor((g.yTop - y) / g.cell);
  if (c < 0 || r < 0 || c >= g.nx || r >= g.ny) return { status: "unknown", low: null, high: null };
  const i = r * g.nx + c;
  return sunFit(result.low[i], result.high[i], species.sun);
}
