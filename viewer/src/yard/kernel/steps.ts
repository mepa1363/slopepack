// Step layout: equal risers no taller than the maximum. Mirrors grading.step_layout.
// A preview carries no rule status: the riser rule chip comes from the engine.
export interface StepLayout {
  risers: number;
  riser_m: number;
  treads: number; // one fewer than the risers: the top is the upper level
  run_m: number;
  landings: number; // after every n risers, never at the top
}

export function stepLayout(rise_m: number, maxRiser_m: number, tread_m: number, landingEveryN = 0): StepLayout {
  if (![rise_m, maxRiser_m, tread_m].every(Number.isFinite)) throw new Error("rise_m, max_riser_m and tread_m must be finite numbers");
  if (!(maxRiser_m > 0) || !(tread_m > 0) || landingEveryN < 0) throw new Error("max_riser_m and tread_m must be above 0 and landing_every_n 0 or more");
  const dh = Math.abs(rise_m);
  const risers = dh > 1e-9 ? Math.ceil(dh / maxRiser_m - 1e-9) : 0;
  const treads = Math.max(risers - 1, 0);
  const landings = landingEveryN && risers ? Math.floor((risers - 1) / landingEveryN) : 0;
  return { risers, riser_m: risers ? dh / risers : 0, treads, run_m: treads * tread_m, landings };
}
