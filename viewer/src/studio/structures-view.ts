// Pure helpers for showing structures (no three.js, so the panel code can load without it).
import type { PackBuilding, PackTree, Structures } from "../pack.ts";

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
export function fenceLayerState(
  structures: Structures | null | undefined, designedFences = 0,
): { disabled: boolean; message: string | null } {
  const none = structures != null && structures.fences.length === 0;
  if (!none) return { disabled: false, message: null };
  if (designedFences > 0) {
    const plural = designedFences === 1;
    return { disabled: true,
      message: `No fences found in the data. ${designedFences} fence${plural ? "" : "s"} you designed ${plural ? "is" : "are"} in Design.` };
  }
  return { disabled: true, message: NO_FENCES_TEXT };
}

/** How many sigma of the parcel line's position a tree must be off it to be called a neighbour's. */
export const NEIGHBOUR_SIGMA = 2;

/** Probably a neighbour's: outside the parcel by more than 2 sigma of the line. No recorded sigma, no claim. */
export function isNeighbourTree(tree: PackTree): boolean {
  const outside = tree.outside_parcel_m, sigma = tree.parcel_sigma_h_m;
  return outside != null && sigma != null && outside > NEIGHBOUR_SIGMA * sigma;
}

export function treeNote(tree: PackTree): string | null {
  const outside = tree.outside_parcel_m, sigma = tree.parcel_sigma_h_m;
  if (outside == null) return null;
  const at = `Centre ${outside.toFixed(1)} m outside the parcel`;
  if (sigma == null) return `${at}; the parcel line's uncertainty is not recorded.`;
  if (isNeighbourTree(tree)) return `${at}: probably a neighbour's tree.`;
  return `${at} line, within its uncertainty (2 sigma ${(NEIGHBOUR_SIGMA * sigma).toFixed(1)} m): near the line.`;
}

/** The ground sigma under an object as the checks record it; without current checks, say so. */
export function groundSigmaText(checksStatus: string, sigma: number | null | undefined): string {
  if (checksStatus !== "current") return "Ground sigma: not checked yet.";
  return sigma == null ? "Ground sigma: unknown." : `Ground sigma ${sigma.toFixed(2)} m (from the checks).`;
}
