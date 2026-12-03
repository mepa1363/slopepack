// What the drawing review shows, as plain data (ADR 0024). The engine wrote every sentence and number of the
// report; this only picks which of the house words go around them. No geometry is computed here.
import * as copy from "./copy.ts";
import { length1 } from "./format.ts";
import type { DrawReport } from "../interact/freehand.ts";

export interface ReportModel {
  headline: string;
  /** The engine's correction sentences, in order. */
  changes: string[];
  /** Said when there are no corrections. */
  noChanges: string | null;
  keptRaw: string | null;
  flags: string[];
  hint: string;
}

export function reportModel(report: DrawReport): ReportModel {
  return {
    headline: report.headline,
    changes: report.corrections.map((c) => c.words),
    noChanges: report.corrections.length === 0 ? copy.drawNoChanges : null,
    keptRaw: report.kept_raw ? copy.drawKeptRaw : null,
    flags: [...report.flags],
    hint: report.closed ? copy.drawHintClosed : copy.drawHintOpen(length1(report.gap_m)),
  };
}
