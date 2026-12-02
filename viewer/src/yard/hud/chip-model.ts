// The TruthChip's content (spec §11, M2-07): text, badge, style and popover rows from one quantity.
// Pure, so the strings are unit-tested; TruthChip.tsx only draws what this returns.
import * as copy from "./copy.ts";
import { statusBadge, type Badge } from "./badges.ts";
import { areaInt, chipRange, height1, heightSigma, preview, volume } from "./format.ts";

export interface ChipQuantity {
  v: number | null;
  lo?: number | null;
  hi?: number | null;
  sigma?: number | null;
  status: string;
  unit: "m³" | "m" | "m²";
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

function valueText(q: ChipQuantity): string {
  switch (q.unit) {
    case "m³": return q.v === null ? volume(null, q.reason) : `${volume(q.v)} ${chipRange(q.lo, q.hi)}`;
    case "m²": return areaInt(q.v, q.reason);
    case "m": return q.sigma !== undefined ? heightSigma(q.v, q.sigma, q.reason) : height1(q.v, q.reason);
  }
}

export function chipModel(q: ChipQuantity, options: { preview?: boolean } = {}): ChipModel {
  const known = q.v !== null && Number.isFinite(q.v);
  const showPreview = options.preview === true && known;
  const status = known ? q.status : "unknown";
  const badge = statusBadge(showPreview ? "preview" : status);
  if (!showPreview) statusBadge(q.status); // an unrecognised status is an error even when unknown hides it
  const text = showPreview ? preview(q.unit === "m³" ? volume(q.v) : valueText(q)) : valueText(q);
  const popover = [{ label: copy.chipLabelStatus, value: statusBadge(q.status).words }];
  if (q.prov?.length) popover.push({ label: copy.chipLabelSource, value: q.prov.join("; ") });
  if (q.method) popover.push({ label: copy.chipLabelMethod, value: q.method });
  return { text, badge, italic: showPreview, popover };
}
