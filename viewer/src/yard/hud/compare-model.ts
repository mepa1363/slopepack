// Compare (M6-02, UI guide §5.15, spec §7.1): the side-by-side table. Every value is the engine's
// own quantity, held by reference; this module only chooses which to show and formats it. Nothing is
// summed, rounded for a decision or recomputed here (ADR 0029 decision 6). No DOM.
import type { ChecksDoc, OptionCheck, Quantity } from "../../pack.ts";
import { statusBadge, type Badge } from "./badges.ts";
import * as copy from "./copy.ts";
import { areaInt, height1, heightSigma, rangeLine, unknown, volume } from "./format.ts";

export interface Cell { slot: string; text: string; badge: Badge; quantities: Quantity[] }
export interface Row { key: string; label: string; cells: Cell[] }

const KEYS = ["soil", "usable", "checks", "cut", "fill", "wallLength", "wallHeight", "wallFace", "steps"] as const;
type Key = (typeof KEYS)[number];

const unknownCell = (slot: string, reason: string): Cell => ({ slot, text: unknown(reason), badge: statusBadge("unknown"), quantities: [] });

/** A value with its range where the engine gives one; a missing value says its reason. */
function one(slot: string, q: Quantity | null | undefined, text: (q: Quantity) => string): Cell {
  if (q == null) return unknownCell(slot, copy.compareRunChecks);
  if (q.value == null) return { slot, text: unknown(q.reason ?? copy.noReason), badge: statusBadge("unknown"), quantities: [q] };
  return { slot, text: text(q), badge: statusBadge(q.status), quantities: [q] };
}

const vol = (q: Quantity): string => `${volume(q.value)} ${rangeLine(q.low, q.high, "m³")}`;

function counts(slot: string, option: OptionCheck): Cell {
  const c = option.summary?.checks;
  if (!c) return unknownCell(slot, copy.compareRunChecks);
  const parts = ([[c.passed, copy.countPass], [c.failed, copy.countFail], [c.unknown, copy.countUnknown]] as const)
    .filter(([q]) => q.value != null);
  const quantities = parts.map(([q]) => q);
  if (quantities.length < 3) return { ...unknownCell(slot, c.passed.reason ?? c.failed.reason ?? c.unknown.reason ?? copy.noReason), quantities: [c.passed, c.failed, c.unknown] };
  return { slot, text: parts.map(([q, say]) => say(q.value as number)).join(", "), badge: statusBadge("designed"), quantities };
}

function cellFor(key: Key, slot: string, option: OptionCheck): Cell {
  const s = option.summary;
  switch (key) {
    case "soil": return one(slot, s?.soil_to_add_m3, vol);
    case "usable": return one(slot, s?.usable_area_m2, (q) => areaInt(q.value));
    case "checks": return counts(slot, option);
    case "cut": return one(slot, option.cut_m3, vol);
    case "fill": return one(slot, option.fill_m3, vol);
    case "wallLength": return one(slot, s?.wall_length_m, (q) => height1(q.value));
    case "wallHeight": return one(slot, s?.wall_max_height_m, (q) => heightSigma(q.value, q.sigma));
    case "wallFace": return unknownCell(slot, copy.wallFaceNotComputed);
    case "steps": return unknownCell(slot, copy.stepsNotChecked);
  }
}

/** The table rows for the given options, in spec §7.1 order. Throws if an option is not in the checks. */
export function compareRows(checks: ChecksDoc, slots: string[]): Row[] {
  const options = slots.map((slot) => {
    const option = checks.options.find((o) => o.option === slot);
    if (!option) throw new RangeError(copy.compareNoOption(slot));
    return { slot, option };
  });
  return KEYS.map((key) => ({ key, label: copy.compareRowLabel(key), cells: options.map(({ slot, option }) => cellFor(key, slot, option)) }));
}

