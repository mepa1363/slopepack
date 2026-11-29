import type { Pack, Prov, Quantity, Status, Terrain } from "./pack";

export interface Reading {
  h: number; // absolute height, metres (CGVD2013)
  sigma: number; // vertical sigma, metres
  status: Status;
  prov: Prov;
  slope: { pct: number; sigma: number; status: Status } | null; // classed by derive_status
  x: number;
  y: number;
}

/** Bilinear height at local (x, y), the same maths as slopepack.terrain.sample_bilinear.
 *  Returns NaN outside the data or if any of the four surrounding cells has no data. */
export function relativeHeightAt(t: Terrain, x: number, y: number): number {
  const fc = (x - t.x0) / t.cell;
  const fr = (t.y0 - y) / t.cell;
  const c0 = Math.floor(fc);
  const r0 = Math.floor(fr);
  if (c0 < 0 || r0 < 0 || c0 + 1 >= t.width || r0 + 1 >= t.height) return NaN;
  const tc = fc - c0;
  const tr = fr - r0;
  const i = r0 * t.width + c0;
  const a = t.z[i], b = t.z[i + 1], c = t.z[i + t.width], d = t.z[i + t.width + 1];
  if (!(Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(c) && Number.isFinite(d))) return NaN;
  return a * (1 - tc) * (1 - tr) + b * tc * (1 - tr) + c * (1 - tc) * tr + d * tc * tr;
}

export function elevationAt(pack: Pack, t: Terrain, x: number, y: number): number {
  return pack.origin.h + relativeHeightAt(t, x, y);
}

/** Inferred if any of the four cells under the bilinear sample is inferred. */
export function statusAt(t: Terrain, x: number, y: number): Status | null {
  const fc = (x - t.x0) / t.cell;
  const fr = (t.y0 - y) / t.cell;
  const c0 = Math.floor(fc);
  const r0 = Math.floor(fr);
  if (c0 < 0 || r0 < 0 || c0 + 1 >= t.width || r0 + 1 >= t.height) return null;
  const i = r0 * t.width + c0;
  const s = [t.status[i], t.status[i + 1], t.status[i + t.width], t.status[i + t.width + 1]];
  if (s.some((v) => v === 0)) return null;
  return s.some((v) => v === 2) ? "inferred" : "measured";
}

export function readingAt(pack: Pack, t: Terrain, x: number, y: number): Reading | null {
  const status = statusAt(t, x, y);
  const rel = relativeHeightAt(t, x, y);
  if (status === null || !Number.isFinite(rel)) return null;
  const prov = pack.provenance["dem"]?.[status];
  if (!prov || prov.sigma_v_m === null) throw new Error(`pack has no vertical sigma for ${status} cells`);
  const col = Math.min(t.width - 1, Math.max(0, Math.round((x - t.x0) / t.cell)));
  const row = Math.min(t.height - 1, Math.max(0, Math.round((t.y0 - y) / t.cell)));
  const i = row * t.width + col;
  const s = t.slope[i];
  const sStatus: Status = t.deriveStatus[i] === 2 ? "inferred" : "measured";
  const sSigma = pack.provenance["slope_pct"]?.[sStatus]?.sigma;
  const slope = Number.isFinite(s) && typeof sSigma === "number" ? { pct: s!, sigma: sSigma, status: sStatus } : null;
  return { h: pack.origin.h + rel, sigma: prov.sigma_v_m, status, prov, slope, x, y };
}

/** Round sigma to one significant figure, then show the value to that sigma's last decimal. */
export function formatValue(v: number, sigma: number, unit: string): string {
  if (!(sigma > 0) || !Number.isFinite(sigma)) return `${v.toFixed(2)} ${unit}`;
  const sig = Number(sigma.toPrecision(1));
  const decimals = Math.max(0, -Math.floor(Math.log10(sig)));
  return `${v.toFixed(decimals)} \u00b1 ${sig.toFixed(decimals)} ${unit}`;
}

export const formatHeight = (h: number, sigma: number): string => formatValue(h, sigma, "m");

export interface Sample { d: number; h: number | null; sigma: number; status: Status | null }

/** Samples every `step` metres from a to b. Samples off the data are kept (h = null). */
export function profile(pack: Pack, t: Terrain, a: [number, number], b: [number, number], step = 0.25): Sample[] {
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const n = Math.min(4096, Math.max(1, Math.round(len / step)));
  const out: Sample[] = [];
  for (let i = 0; i <= n; i++) {
    const f = i / n;
    const r = readingAt(pack, t, a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f);
    out.push(r ? { d: len * f, h: r.h, sigma: r.sigma, status: r.status } : { d: len * f, h: null, sigma: 0, status: null });
  }
  return out;
}

/** Render a canonical check at the stated precision, rounding bounds outward. */
export function quantityText(quantity: Quantity): string {
  if (quantity.value === null) return "Unknown";
  const unit = ({ m3: "m³", m2: "m²", pct: "%" } as Record<string, string>)[quantity.unit] ?? quantity.unit;
  const sigma = quantity.sigma != null && quantity.sigma > 0 ? Number(quantity.sigma.toPrecision(1)) : 0;
  const digits = sigma ? Math.max(0, Math.min(4, -Math.floor(Math.log10(sigma)))) : quantity.unit === "count" ? 0 : 2;
  const factor = 10 ** digits;
  const number = (value: number) => Number(value.toFixed(digits)).toLocaleString(undefined, { maximumFractionDigits: digits });
  const nominal = number(quantity.value);
  if (quantity.low !== null && quantity.high !== null) {
    const low = Math.floor(quantity.low * factor) / factor;
    const high = Math.ceil(quantity.high * factor) / factor;
    return `${nominal} ${unit} [${number(low)}–${number(high)}]`;
  }
  return `${nominal}${sigma ? ` ± ${number(sigma)}` : ""} ${unit}`.trim();
}
