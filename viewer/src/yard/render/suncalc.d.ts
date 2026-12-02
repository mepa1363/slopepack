// suncalc ships no types and @types/suncalc is not in the pre-approved list (spec §10): only what we use.
declare module "suncalc" {
  export function getPosition(date: Date, latitude: number, longitude: number): { altitude: number; azimuth: number };
  const SunCalc: { getPosition: typeof getPosition };
  export default SunCalc;
}
