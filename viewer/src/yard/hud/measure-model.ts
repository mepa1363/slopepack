// The rows of the measure readout (M2-15): one TruthChip quantity per number, from a Measurement.
// Pure, so every string is unit-tested; MeasureReadout.tsx only draws what this returns.
import * as copy from "./copy.ts";
import type { ChipQuantity } from "./chip-model.ts";
import type { HeightBasis, Measurement } from "../interact/measure.ts";

export interface Prov { source: string; method: string; acquired: string }
export interface MeasureRow { label: string; quantity: ChipQuantity }

export function measureRows(m: Measurement, provFor: (basis: HeightBasis) => Prov | undefined): MeasureRow[] {
  if (m.status === "unknown") {
    return [{ label: copy.measureResult, quantity: { v: null, status: "unknown", unit: "m", reason: m.reason } }];
  }
  const end = (label: string, v: number, sigma: number, basis: HeightBasis): MeasureRow => {
    const p = provFor(basis);
    return { label, quantity: { v, sigma, status: basis, unit: "m", prov: p ? [`${p.source}, ${p.acquired}`] : undefined, method: p?.method } };
  };
  const sources = [...new Set([m.fromBasis, m.toBasis].map(b => provFor(b)).filter((p): p is Prov => !!p).map(p => `${p.source}, ${p.acquired}`))];
  return [
    { label: copy.measureDistance, quantity: { v: m.horizontalM, status: "designed", unit: "m", exact: true, method: copy.measureDistanceMethod } },
    end(copy.measurePointA, m.fromRelH, m.sigmaFromM, m.fromBasis),
    end(copy.measurePointB, m.toRelH, m.sigmaToM, m.toBasis),
    { label: copy.measureRise, quantity: { v: m.deltaHM, sigma: m.sigmaDeltaHM, status: m.basis, unit: "m", prov: sources, method: copy.measureRiseMethod } },
    { label: copy.measureSlope, quantity: { v: m.slopePct, sigma: m.sigmaSlopePct, status: m.basis, unit: "%", prov: sources, method: copy.measureSlopeMethod } },
  ];
}
