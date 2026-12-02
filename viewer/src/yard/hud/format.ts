// Number formatters (UI guide §6.1). One place decides decimals, units and what "not known" looks
// like: a null or non-finite value is the word, never a dash, never a zero. No rounding of ranges
// beyond the display decimals; the engine owns the numbers (ADR 0029 decision 6).
import * as copy from "./copy.ts";

type Maybe = number | null | undefined;
const known = (v: Maybe): v is number => typeof v === "number" && Number.isFinite(v);
/** toFixed without a negative zero: -0.04 shows as 0.0, not -0.0. */
const fixed = (v: number, digits: number): string => {
  const s = v.toFixed(digits);
  return Number(s) === 0 ? (0).toFixed(digits) : s;
};
const notKnown = (reason?: string): string => copy.unknown(reason ?? copy.noReason);

export const unknown = copy.unknown;

export const volume = (v: Maybe): string => (known(v) ? `${fixed(v, 1)} m³` : notKnown());
export const height2 = (v: Maybe): string => (known(v) ? `${fixed(v, 2)} m` : notKnown());
export const height1 = (v: Maybe): string => (known(v) ? `${fixed(v, 1)} m` : notKnown());
export const length1 = height1;
export const areaInt = (v: Maybe): string => (known(v) ? `${fixed(v, 0)} m²` : notKnown());
export const slopeInt = (v: Maybe): string => (known(v) ? `${fixed(v, 0)}%` : notKnown());
export const size = (a: Maybe, b: Maybe): string => (known(a) && known(b) ? `${fixed(a, 1)} × ${fixed(b, 1)} m` : notKnown());

/** The range line under a value: "likely 15.8 to 20.2 m³". Needs both bounds, else it is not known. */
export const rangeLine = (lo: Maybe, hi: Maybe, unit: string): string =>
  known(lo) && known(hi) ? copy.likely(fixed(lo, 1), fixed(hi, 1), unit) : notKnown();

/** The compact chip range "(3.1–4.1)" (en dash); empty when a bound is missing, so no false precision shows. */
export const chipRange = (lo: Maybe, hi: Maybe): string => (known(lo) && known(hi) ? `(${fixed(lo, 1)}–${fixed(hi, 1)})` : "");

/** A value still being checked: a ~ prefix. Never applied to "not known". */
export const preview = (text: string): string => (text.startsWith("Not known") ? text : `~${text}`);

export const time24 = (hour: number, minute: number): string =>
  `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
