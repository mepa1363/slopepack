// The TruthChip's content (spec §11, M2-07): text, badge, style and popover rows from one quantity.
// Pure, so the strings are unit-tested; TruthChip.tsx only draws what this returns.
import * as copy from "./copy.ts";
import { statusBadge, type Badge, type Status } from "./badges.ts";
import { areaInt, chipRange, height2, heightSigma, preview, slopeSigma, volume } from "./format.ts";

export interface ChipQuantity {
  v: number | null;
  lo?: number | null;
  hi?: number | null;
  sigma?: number | null;
  status: Status;
  unit: "m³" | "m" | "m²" | "%";
  /** A length the user picked (no uncertainty to show): "10.00 m", no ±. */
  exact?: boolean;
  reason?: string;
  prov?: string[];
  method?: string;
}

export interface ChipModel {
  text: string;
  badge: Badge;
  /** Preview values are drawn in italics. */
  italic: boolean;
  popover: { label: string; value: string }[];
}

const isKnown = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

function valueText(q: ChipQuantity): string {
  switch (q.unit) {
    case "m³": return isKnown(q.v) ? `${volume(q.v)} ${chipRange(q.lo, q.hi)}` : volume(null, q.reason);
    case "m²": return areaInt(isKnown(q.v) ? q.v : null, q.reason);
    case "%": return slopeSigma(isKnown(q.v) ? q.v : null, q.sigma, q.reason);
    case "m": if (q.exact && isKnown(q.v)) return height2(q.v);
      return heightSigma(isKnown(q.v) ? q.v : null, q.sigma, q.reason); // a height always shows ±, or says it is missing
  }
}

export function chipModel(q: ChipQuantity, options: { preview?: boolean } = {}): ChipModel {
  statusBadge(q.status); // an unrecognised status is an error, whatever the value
  const known = isKnown(q.v);
  if (known && q.status === "unknown") throw new Error("a value cannot carry the status unknown");
  // One effective status feeds both the badge and the popover, so they cannot disagree.
  const effective = !known ? "unknown" : options.preview === true ? "preview" : q.status;
  const badge = statusBadge(effective);
  const showPreview = effective === "preview";
  const text = showPreview ? preview(valueTextForPreview(q)) : valueText(q);
  const popover = [{ label: copy.chipLabelStatus, value: badge.words }];
  if (q.prov?.length) popover.push({ label: copy.chipLabelSource, value: q.prov.join("; ") });
  if (q.method) popover.push({ label: copy.chipLabelMethod, value: q.method });
  return { text, badge, italic: showPreview, popover };
}

/** A preview shows the value alone (no range): the range is not final until the check finishes. */
function valueTextForPreview(q: ChipQuantity): string {
  return q.unit === "m³" ? volume(q.v) : valueText(q);
}
