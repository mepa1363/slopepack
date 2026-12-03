// Options as views (ADR 0029 D10). An option is a tag on items, so the "branch" is a filtered
// view of the one document, and copying A to B is a `set_option` copy op with new ids.
import type { Doc } from "./document.ts";
import type { DesignOp } from "./ops.ts";

type Slot = "A" | "B" | "C";

/** The document as one option sees it: that option's items and the shared ones (keeps). */
export function optionView(doc: Doc, slot: Slot): Doc {
  const mine = <T extends { option?: Slot | null }>(item: T): boolean => item.option === slot || item.option == null;
  const name = doc.options[slot];
  return {
    ...doc,
    options: name === undefined ? {} : { [slot]: name },
    features: doc.features.filter(mine),
    objects: doc.objects.filter(mine),
    stamps: doc.stamps.filter(mine),
    brushes: doc.brushes.filter(mine),
    plants: doc.plants.filter(mine),
  };
}

/** A `set_option` copy of every item in `from`, each with a new id from `mint`. */
export function copyOptionOp(
  doc: Doc,
  from: Slot,
  to: Slot,
  mint: () => string,
  meta: { op_id: string; origin: string; at: string; note?: string },
  name?: string,
): DesignOp {
  const items = [...doc.features, ...doc.objects, ...doc.stamps, ...doc.brushes, ...doc.plants].filter((item) => item.option === from);
  const id_map: Record<string, string> = {};
  for (const item of items) id_map[item.id] = mint();
  return { op: "set_option", ...meta, action: "copy", slot: to, from_slot: from, ...(name ? { name } : {}), id_map } as DesignOp;
}
