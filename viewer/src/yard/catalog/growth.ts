/** Plant size as a share of mature size (spec 6.3): a smooth-step from `sapling` at age 0 to 1 at `yearsToMature`. */
export function growthScale(ageYears: number, yearsToMature: number, saplingFraction: number): number {
  if (!(yearsToMature > 0)) return 1; // no growth period given: treat as mature
  const t = Math.min(1, Math.max(0, Number.isFinite(ageYears) ? ageYears / yearsToMature : 0));
  return saplingFraction + (1 - saplingFraction) * t * t * (3 - 2 * t);
}

/** The Years ribbon steps (UI guide §5.10: Now, 3, 10, 20). */
export const GROWTH_YEARS = [0, 3, 10, 20] as const;
