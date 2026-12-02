// Canonical JSON: the one byte string a document has, in TypeScript and in Python
// (src/slopepack/canonical.py). Sorted keys, no spaces, integral numbers without a fraction,
// and a refusal for NaN, infinity, 0 < |x| < 1e-4 and |x| >= 1e15 (where the languages differ).

export class CanonicalError extends Error {}

const MIN_ABS = 1e-4;
const MAX_ABS = 1e15;

function number(value: number): string {
  if (!Number.isFinite(value)) throw new CanonicalError(`${value} is not a finite number`);
  const magnitude = Math.abs(value);
  if ((magnitude > 0 && magnitude < MIN_ABS) || magnitude >= MAX_ABS) {
    throw new CanonicalError(`${value} is outside the range written the same in every language`);
  }
  return String(value); // JavaScript writes 5 for 5.0 and -0 as 0
}

function write(value: unknown): string {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") return number(value);
  if (typeof value === "string") return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map(write).join(",") + "]";
  if (typeof value === "object") {
    const record = value as Record<string, unknown>;
    const keys = Object.keys(record).filter((key) => record[key] !== undefined).sort();
    return "{" + keys.map((key) => `${JSON.stringify(key)}:${write(record[key])}`).join(",") + "}";
  }
  throw new CanonicalError(`${typeof value} is not JSON data`);
}

export function canonicalJson(value: unknown): string {
  return write(value);
}
