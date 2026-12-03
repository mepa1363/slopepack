// MaterialRegistry (spec §8.2, M2-02). Geometry names a kind; this table says what it looks like.
// (Spec §8.3.) A spec is plain data so it can be tested without a GPU; stylized.ts turns a spec into a node
// material. Colours are UI guide §2.2. Kinds the guide gives no colour for borrow the nearest §2.2
// colour and say so in a comment; getSpec throws on a kind it does not know, it never defaults.
import { FEATURE_MATERIALS, OBJECT_KINDS, PAINT_CLASSES, SCENE_KINDS, STAMP_KINDS } from "../../catalog/kinds.ts";
import type { FeatureMaterial, MaterialKind } from "../../catalog/kinds.ts";

export type MaterialTier = "stylized" | "realistic";
export const TIERS_OF_MATERIAL: readonly MaterialTier[] = ["stylized", "realistic"];

export interface MaterialSpec {
  kind: MaterialKind;
  base: string; // #RRGGBB
  bands: 3; // banded diffuse, no specular in the stylized tier
  /** Cut away in world-anchored stripes: an estimate, never shown as measured. */
  hatch?: boolean;
  opacity?: number;
  /** Set when this tier reuses another tier's spec (realistic until M9). */
  aliasOf?: MaterialTier;
}

const S = (base: string, extra: Partial<MaterialSpec> = {}) => ({ base, bands: 3 as const, ...extra });

const STYLIZED: Record<MaterialKind, Omit<MaterialSpec, "kind">> = {
  // Ground classes: no §2.2 colour for mulch, gravel, flagstone, soil, painted lawn or the terrace
  // stamp, so they borrow: mulch/soil the topsoil browns, gravel/flagstone the step greys, painted
  // lawn the "gentle" green (slope classes override it per cell), the terrace the level lawn green.
  terrace: S("#AED487"),
  lawn: S("#97C173"), mulch: S("#86603F"), gravel: S("#C9BFB0"), pavers: S("#DCCDB4"),
  flagstone: S("#B9AE9E"), soil: S("#7A573C"),
  lawn_level: S("#AED487"), lawn_gentle: S("#97C173"), lawn_steep: S("#83AD63"), patio: S("#DCCDB4"),
  // Structures. fire_pit and planting have no colour in §2.2: stone and mulch tones, inferred.
  deck: S("#C9935F"), pergola: S("#6B4A33"), fence: S("#6B4A33"), fire_pit: S("#B9AE9E"), planting: S("#86603F"),
  // planter, bench, shed_pad and play_area have no colour in §2.2 either: timber, gravel and mulch tones, inferred.
  planter: S("#6B4A33"), bench: S("#9C6A44"), shed_pad: S("#C9BFB0"), play_area: S("#86603F"),
  wall_face: S("#D8CFC0"), step_tread: S("#E4DCCF"), step_riser: S("#C9BFB0"), step_side: S("#B9AE9E"),
  section_face: S("#C29470"), front_face: S("#A97C58"), topsoil: S("#86603F"), topsoil_side: S("#7A573C"),
  deck_top: S("#C9935F"), deck_side: S("#9C6A44"), deck_board: S("#7A5234"), timber: S("#6B4A33"),
  house_wall_front: S("#F3E8D6"), house_wall_side: S("#E8D9C2"), roof: S("#6F8594"), house_opening: S("#4F6B7A"),
  canopy: S("#6E9E50"), canopy_highlight: S("#8DB86B"), hedge: S("#5E8C4A"), blossom: S("#C9A3D6"),
  // The HRDEM context skirt (spec §8.2): darker and desaturated ground. Measured data at a coarser
  // cell, so no estimate hatch. §2.2 has no colour for it: a muted green, an inferred choice.
  skirt: S("#6F7F5E"),
  // Dig and fill hatch backgrounds (UI guide §2.2); the stripe colours live in render/section-view.ts.
  dig_hatch: S("#EBD7C2"), fill_hatch: S("#D3E4F1"),
  // Feature material "other": a neutral grey, an inferred choice (§2.2 names none).
  other: S("#B9AE9E"),
};

const KINDS: readonly MaterialKind[] = [...STAMP_KINDS, ...OBJECT_KINDS, ...PAINT_CLASSES, ...SCENE_KINDS];

export function allKinds(): MaterialKind[] {
  return Object.keys(STYLIZED) as MaterialKind[];
}

/** Draft v1/v2 feature materials, by the kind that draws them. */
export const FEATURE_MATERIAL_KIND: Record<FeatureMaterial, MaterialKind> = {
  lawn: "lawn_gentle", patio: "patio", bed: "mulch", block: "wall_face", boulder: "step_side",
  timber: "timber", house: "house_wall_front", deck: "deck_top", tree: "canopy", other: "other",
};

export function getSpec(kind: MaterialKind | (string & {}), tier: MaterialTier): MaterialSpec {
  const found = (STYLIZED as Record<string, Omit<MaterialSpec, "kind"> | undefined>)[kind];
  if (!found) throw new Error(`no material for kind "${kind}"`);
  const spec: MaterialSpec = { kind: kind as MaterialKind, ...found };
  return tier === "realistic" ? { ...spec, aliasOf: "stylized" } : spec;
}

// Every catalogued kind must have a spec, checked at load: a kind added to the catalogue without a
// look fails here, in node and in the browser, not as a grey mesh.
for (const kind of KINDS) getSpec(kind, "stylized");
for (const m of FEATURE_MATERIALS) if (!KINDS.includes(FEATURE_MATERIAL_KIND[m])) throw new Error(`feature material ${m} maps to an unknown kind`);
