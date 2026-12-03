// The grading specs of one option's stored stamps and brushes. Mirrors grading.specs_from_stamps
// (the authority): terrace pads first, then concept-brush strokes; coordinates shifted by `origin`;
// stored params used as they are (defaults are written into the item when the op is applied).
import type { Doc } from "../doc/document.ts";
import type { BermSpec, TerraceSpec } from "./stamps.ts";

export function specsFromDoc(doc: Doc, option: string, origin: [number, number] = [0, 0]): (TerraceSpec | BermSpec)[] {
  const [ox, oy] = origin;
  const shift = (p: readonly number[]): [number, number] => [p[0]! - ox, p[1]! - oy];
  const out: (TerraceSpec | BermSpec)[] = [];
  for (const s of doc.stamps) {
    if (s.option !== option) continue;
    const { level_m, edges, batter_ratio } = s.params;
    if (typeof edges?.value !== "string" || typeof batter_ratio?.value !== "number")
      throw new Error(`stamp ${s.id} has no stored edges or batter_ratio`);
    out.push({
      id: s.id, ring: s.geometry_projected.coordinates[0]!.slice(0, -1).map(shift),
      level_m: Number(level_m.value), role: "designed", edges: edges.value, batter_ratio: batter_ratio.value,
    });
  }
  for (const b of doc.brushes) {
    if (b.option !== option) continue;
    const sign = b.params.mode.value === "raise" ? 1 : -1;
    out.push({
      id: b.id, line: b.geometry_projected.coordinates.map(shift),
      height_m: sign * Number(b.params.strength_m.value), width_m: 2 * Number(b.params.radius_m.value), role: "concept",
    });
  }
  return out;
}
