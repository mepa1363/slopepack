// What the drawing review shows, as plain data (ADR 0024). The engine wrote every sentence and number of the
// report (headline, corrections, flags) and says which kinds the shape may become; this only picks the house
// words around them. No geometry is computed here.
import * as copy from "./copy.ts";
import type { DrawReport } from "../interact/freehand.ts";

export interface ReportModel {
  headline: string;
  /** The engine's correction sentences, in order. */
  changes: string[];
  /** Said only when the clean-up ran and found nothing to change. */
  noChanges: string | null;
  flags: string[];
  /** What the shape may become, from the engine's allowed kinds. */
  canBe: string;
}

function list(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} or ${items[items.length - 1]}`;
}

export interface ReportInput { report: DrawReport; allowed_kinds: readonly string[] }

export function reportModel(preview: ReportInput): ReportModel {
  const r = preview.report;
  return {
    headline: r.headline,
    changes: r.corrections.map((c) => c.words),
    noChanges: !r.kept_raw && r.corrections.length === 0 ? copy.drawNoChanges : null,
    flags: [...r.flags],
    canBe: copy.drawCanBe(list(preview.allowed_kinds.map(copy.drawKind))),
  };
}
