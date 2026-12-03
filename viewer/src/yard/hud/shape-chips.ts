// What the Shape panel's chips show: the engine's value when it is current for this design, else the
// kernel's preview, labelled as one. An engine `unknown` is never replaced by a preview number, and a
// preview never says pass or fail. Pure; the panel only draws what this returns.
import type { OptionCheck, Quantity } from "../../pack.ts";
import type { GradePreview } from "../kernel/preview.ts";
import type { ChipQuantity } from "./chip-model.ts";
import * as copy from "./copy.ts";
import type { Status } from "./badges.ts";

export interface ShapeValue { q: ChipQuantity; preview: boolean }
export interface WallValue { id: string; edge: number; q: ChipQuantity; preview: boolean; permit: string | null }
export interface ShapeNumbers { cut: ShapeValue; fill: ShapeValue; walls: WallValue[]; concept: string | null }

function fromEngine(q: Quantity, unit: ChipQuantity["unit"]): ChipQuantity {
  return {
    v: q.value, lo: q.low, hi: q.high, sigma: q.sigma, status: (q.value === null ? "unknown" : q.status) as Status, unit,
    reason: q.reason ?? undefined, prov: q.prov, method: q.method,
  };
}

function fromPreview(v: number | null, unit: ChipQuantity["unit"], reason: string | null): ChipQuantity {
  return { v, status: v === null ? "unknown" : "designed", unit, reason: reason ?? undefined };
}

function permitWords(permit: boolean | null, reason: string | null): string | null {
  if (permit === true) return copy.wallNeedsPermit;
  if (permit === null) return reason ? `${copy.wallPermitUnknown}: ${reason}` : copy.wallPermitUnknown;
  return null;
}

/**
 * `engine` is passed only when it is current (the design has not changed since the check and is saved).
 * `stampId` selects the walls of one pad (`<id>:e<i>`; a prefix match on `<id>:e`, so `s2` never matches `s`).
 */
export function shapeNumbers(preview: GradePreview | null, engine: OptionCheck | null, stampId: string | null): ShapeNumbers {
  const prefix = stampId === null ? null : `${stampId}:e`;
  const edgeOf = (id: string): number => Number(id.slice(id.lastIndexOf(":e") + 2));
  if (engine) {
    const walls = engine.walls
      .filter((w) => prefix !== null && w.id.startsWith(prefix))
      .map((w) => ({ id: w.id, edge: edgeOf(w.id), q: fromEngine(w.max_height_m, "m"), preview: false, permit: permitWords(w.permit, w.reason) }));
    const conceptM2 = (engine as OptionCheck & { concept_area_m2?: Quantity | null }).concept_area_m2;
    const concept = conceptM2 && conceptM2.value !== null && conceptM2.value > 0 ? copy.conceptExcluded : null;
    return { cut: { q: fromEngine(engine.cut_m3, "m³"), preview: false }, fill: { q: fromEngine(engine.fill_m3, "m³"), preview: false }, walls, concept };
  }
  const walls: WallValue[] = [];
  if (preview && prefix !== null)
    for (const [id, w] of preview.walls)
      if (id.startsWith(prefix)) walls.push({ id, edge: edgeOf(id), q: { ...fromPreview(w.maxHeight, "m", null), reason: w.maxHeight === null ? "no ground data along this edge" : undefined }, preview: true, permit: null });
  return {
    cut: { q: fromPreview(preview?.cut ?? null, "m³", preview?.reason ?? null), preview: true },
    fill: { q: fromPreview(preview?.fill ?? null, "m³", preview?.reason ?? null), preview: true },
    walls,
    concept: preview && preview.conceptCells > 0 ? copy.conceptExcluded : null,
  };
}
