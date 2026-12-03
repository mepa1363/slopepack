// What each verb can place (UI guide §5.4). Pure data for the drawer: names come from copy.ts, species
// names from the catalogue, sizes from format.ts. Sizes are the starting defaults (source `default`),
// and the words say "Starts at", never a rule.
import * as copy from "../hud/copy.ts";
import { height1, size } from "../hud/format.ts";
import type { VerbId } from "../hud/keys.ts";
import { OBJECT_DEFAULTS } from "./defaults.ts";
import { OBJECT_KINDS, PAINT_CLASSES, type ObjectKind } from "./kinds.ts";
import { SPECIES } from "./species.ts";
import { THUMBS } from "./thumbs.generated.ts";

export type ItemGroup = "stamp" | "object" | "bed" | "plant" | "paint";
export interface CatalogueItem {
  id: string;
  group: ItemGroup;
  /** The object kind, plant species id, paint class or stamp kind. */
  kind: string;
  /** Plain words for the person. */
  name: string;
  /** One line under the name: the starting size, or what it is. */
  detail: string;
  /** Inline SVG path data (viewBox 0 0 48 48) drawn at build time, or null. */
  thumb: string | null;
  /** Where the starting numbers come from: always a default, never a rule or a measurement. */
  source: "default";
}

function objectDetail(kind: ObjectKind): string {
  const p = OBJECT_DEFAULTS[kind];
  if ("length_m" in p) return copy.startsAt(size(p.length_m as number, p.width_m as number));
  if ("diameter_m" in p) return copy.startsAtWide(height1(p.diameter_m as number));
  return copy.startsAtTall(height1(p.height_m as number));
}

const SUN_WORDS = { full: copy.catalogueSunFull, part: copy.catalogueSunPart, shade: copy.catalogueSunShade } as const;

export function catalogue(verb: VerbId): CatalogueItem[] {
  switch (verb) {
    case "shape":
      return [{ id: "stamp:terrace", group: "stamp", kind: "terrace", name: copy.toolTerrace, detail: copy.terraceDetail, thumb: null, source: "default" }];
    case "build":
      return OBJECT_KINDS.filter(k => k !== "planting").map((k): CatalogueItem => ({
        id: `object:${k}`, group: "object", kind: k, name: copy.kindName(k), detail: objectDetail(k), thumb: THUMBS[k] ?? null, source: "default",
      }));
    case "plant":
      return [
        { id: "bed:planting", group: "bed", kind: "planting", name: copy.plantingBedName, detail: copy.plantingBedDetail, thumb: THUMBS.planting ?? null, source: "default" },
        ...SPECIES.map((s): CatalogueItem => ({
          id: `plant:${s.id}`, group: "plant", kind: s.id, name: s.common, detail: copy.speciesDetail(height1(s.mature_height_m), s.years_to_mature, SUN_WORDS[s.sun]), thumb: null, source: "default",
        })),
      ];
    case "paint":
      return PAINT_CLASSES.map((c): CatalogueItem => ({ id: `paint:${c}`, group: "paint", kind: c, name: copy.kindName(c), detail: copy.paintDetail, thumb: null, source: "default" }));
    default:
      return [];
  }
}
