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
const UNKNOWN_PREFIX = copy.unknown("");

/** Each formatter takes the engine's reason for an unknown value, so the reader sees why. */
export const volume = (v: Maybe, reason?: string): string => (known(v) ? `${fixed(v, 1)} m³` : notKnown(reason));
export const height2 = (v: Maybe, reason?: string): string => (known(v) ? `${fixed(v, 2)} m` : notKnown(reason));
export const height1 = (v: Maybe, reason?: string): string => (known(v) ? `${fixed(v, 1)} m` : notKnown(reason));
export const length1 = height1;
export const areaInt = (v: Maybe, reason?: string): string => (known(v) ? `${fixed(v, 0)} m²` : notKnown(reason));
export const slopeInt = (v: Maybe, reason?: string): string => (known(v) ? `${fixed(v, 0)}%` : notKnown(reason));
export const size = (a: Maybe, b: Maybe, reason?: string): string =>
  known(a) && known(b) ? `${fixed(a, 1)} × ${fixed(b, 1)} m` : notKnown(reason);

/** A height with its uncertainty (spec §11): "0.60 ± 0.05 m". A missing sigma says so, never hides. */
export const heightSigma = (v: Maybe, sigma: Maybe, reason?: string): string => {
  if (!known(v)) return notKnown(reason);
  return known(sigma) && sigma >= 0 ? copy.plusMinus(fixed(v, 2), fixed(sigma, 2), "m") : `${height2(v)} ${copy.sigmaNotKnown}`;
};

/** A slope with its uncertainty: "20.0 ± 2.1 %". A missing sigma says so. */
export const slopeSigma = (v: Maybe, sigma: Maybe, reason?: string): string => {
  if (!known(v)) return notKnown(reason);
  return known(sigma) && sigma >= 0 ? copy.plusMinus(fixed(v, 1), fixed(sigma, 1), "%") : `${fixed(v, 1)} % ${copy.sigmaNotKnown}`;
};

/** The range line under a value: "likely 15.8 to 20.2 m³". Needs both bounds (lo <= hi), else it is not known. */
export const rangeLine = (lo: Maybe, hi: Maybe, unit: string, reason?: string): string =>
  known(lo) && known(hi) && lo <= hi ? copy.likely(fixed(lo, 1), fixed(hi, 1), unit) : notKnown(reason);

/** The compact chip range "(3.1–4.1)" (en dash). A missing range says so: a volume never shows bare. */
export const chipRange = (lo: Maybe, hi: Maybe): string =>
  known(lo) && known(hi) && lo <= hi ? `(${fixed(lo, 1)}–${fixed(hi, 1)})` : copy.rangeNotKnown;

/** A value still being checked: a ~ prefix on the value only (a range line is not prefixed). Never applied to "not known". */
export const preview = (text: string): string => (text.startsWith(UNKNOWN_PREFIX) ? text : `~${text}`);

/** Net soil to move: balanced, truck away (net > 0), bring in (net < 0), or not known. Balanced means 0.0 m³ at display precision. */
export const haulLine = (net: Maybe, reason?: string): string => {
  if (!known(net)) return notKnown(reason);
  const text = fixed(Math.abs(net), 1);
  if (Number(text) === 0) return copy.balanced;
  return net > 0 ? copy.haulAway(`${text} m³`) : copy.haulIn(`${text} m³`);
};

export const time24 = (hour: number, minute: number): string =>
  Number.isInteger(hour) && Number.isInteger(minute) && hour >= 0 && hour < 24 && minute >= 0 && minute < 60
    ? `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`
    : notKnown("that is not a time of day");
