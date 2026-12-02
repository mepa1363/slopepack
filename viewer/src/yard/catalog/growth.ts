/** Plant size as a share of mature size (spec 6.3): a smooth-step from `sapling` at age 0 to 1 at `yearsToMature`. */
export function growthScale(ageYears: number, yearsToMature: number, saplingFraction: number): number {
  const t = Math.min(1, Math.max(0, ageYears / yearsToMature));
  return saplingFraction + (1 - saplingFraction) * t * t * (3 - 2 * t);
}
