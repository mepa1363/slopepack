// Status badges and check glyphs (spec §11, UI guide §6.2). Unknown input is an error, not a default:
// a status that is not drawn would read as something it is not.
import * as copy from "./copy.ts";

export type Status = "measured" | "user-confirmed" | "inferred" | "designed" | "preview" | "unknown";
export interface Badge {
  letter: string;
  words: string;
  /** Style class suffix, defined in tokens.css by M2-10. */
  style: "measured" | "confirmed" | "estimated" | "designed" | "preview" | "unknown";
}

const BADGES: Record<Status, Badge> = {
  measured: { letter: "M", words: copy.badgeMeasured, style: "measured" },
  "user-confirmed": { letter: "C", words: copy.badgeConfirmed, style: "confirmed" },
  inferred: { letter: "I", words: copy.badgeEstimated, style: "estimated" },
  designed: { letter: "D", words: copy.badgeDesigned, style: "designed" },
  preview: { letter: "~", words: copy.badgePreview, style: "preview" },
  unknown: { letter: "?", words: copy.resultUnknown, style: "unknown" },
};

export function statusBadge(status: string): Badge {
  if (!Object.hasOwn(BADGES, status)) throw new Error(`unknown status "${status}"`);
  return BADGES[status as Status];
}

export type CheckResult = "pass" | "warning" | "fail" | "unknown";
const GLYPHS: Record<CheckResult, string> = { pass: "✓", warning: "!", fail: "✕", unknown: "?" };
export function checkGlyph(result: string): string {
  if (!Object.hasOwn(GLYPHS, result)) throw new Error(`unknown check result "${result}"`);
  return GLYPHS[result as CheckResult];
}
