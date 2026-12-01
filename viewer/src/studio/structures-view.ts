// Pure helpers for showing structures (no three.js, so the panel code can load without it).
import type { PackBuilding, Structures } from "../pack.ts";

export type Format = (value: number, sigma: number) => string;

/** Never a bare number: a value is shown only with its sigma. */
export function heightText(value: number, sigma: number | null | undefined, format: Format): string {
  if (sigma == null || !Number.isFinite(sigma) || !(sigma > 0) || !Number.isFinite(value)) {
    return "unknown (no uncertainty recorded)";
  }
  return format(value, sigma);
}

/** The building the panel talks about and the confirm field edits: the largest with an estimate. */
export function primaryBuilding(structures: Structures, areas: (number | null)[]): PackBuilding | null {
  let best: PackBuilding | null = null;
  for (const b of structures.buildings) {
    if (b.status !== "inferred") continue;
    if (!best || (areas[b.footprint] ?? 0) > (areas[best.footprint] ?? 0)) best = b;
  }
  return best;
}

/** The eave the screen shows for a building: the confirmed one if there is one, else the estimate. */
export function eaveOf(b: PackBuilding): { value: number; sigma: number; confirmed: boolean } | null {
  if (b.eave) return { value: b.eave.value_m, sigma: b.eave.sigma_v_m, confirmed: true };
  if (b.status === "inferred" && b.lower_roof_m != null && b.sigma_v_m != null) {
    return { value: b.lower_roof_m, sigma: b.sigma_v_m, confirmed: false };
  }
  return null;
}


/** The Fences layer toggle: with no fence to show it is off and disabled, and says what to do. */
export const NO_FENCES_TEXT = "No fences found. Draw one to add it.";
export function fenceLayerState(structures: Structures | null | undefined): { disabled: boolean; message: string | null } {
  const none = structures != null && structures.fences.length === 0;
  return { disabled: none, message: none ? NO_FENCES_TEXT : null };
}
