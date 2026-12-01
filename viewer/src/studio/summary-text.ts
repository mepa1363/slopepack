// Plain text for the option summary the engine computes (ADR 0028). Formatting only: no number
// here is computed, rounded for a decision or invented. Pure (no DOM), so it runs under node.
import type { OptionSummary, Quantity } from "../pack";

const UNIT: Record<string, string> = { m: "m", m2: "m²", m3: "m³", count: "" };

/** A value with its range, or "unknown" with the engine's reason. */
export function quantityLine(q: Quantity, digits = 1): string {
  if (q.value == null) return `unknown · ${q.reason ?? "no data"}`;
  const unit = UNIT[q.unit] ?? q.unit;
  const range = q.low != null && q.high != null ? ` (${q.low.toFixed(digits)} to ${q.high.toFixed(digits)})` : "";
  return `${q.value.toFixed(digits)} ${unit}${range}`.trim();
}

export interface SummaryLines { soil: string; usable: string; checks: string; placeholderNote: string | null }

export function summaryLines(s: OptionSummary): SummaryLines {
  const c = s.checks;
  const parts = ([[c.passed.value, "pass"], [c.failed.value, "fail"], [c.unknown.value, "unknown"]] as const)
    .filter(([n]) => n != null && n > 0).map(([n, word]) => `${n} ${word}`);
  const placeholders = c.placeholder.value ?? 0;
  return {
    soil: quantityLine(s.soil_to_add_m3),
    usable: quantityLine(s.usable_area_m2),
    checks: parts.length ? parts.join(", ") : "No checks yet",
    placeholderNote: placeholders > 0
      ? `${placeholders} unknown ${placeholders === 1 ? "check rests" : "checks rest"} on a placeholder rule. Unknown means we lack a confirmed rule or measurement. We never guess a pass.`
      : null,
  };
}
