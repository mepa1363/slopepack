// MaterialRegistry (spec §8.2, M2-02). Geometry names a kind; this table says what it looks like.
// (Spec §8.3.) A spec is plain data so it can be tested without a GPU; stylized.ts turns a spec into a node
// material. Colours are UI guide §2.2. Kinds the guide gives no colour for borrow the nearest §2.2
// colour and say so in a comment; getSpec throws on a kind it does not know, it never defaults.
import { FEATURE_MATERIALS, OBJECT_KINDS, PAINT_CLASSES, SCENE_KINDS, STAMP_KINDS } from "../../catalog/kinds.ts";
import type { FeatureMaterial, MaterialKind } from "../../catalog/kinds.ts";

export type MaterialTier = "stylized" | "realistic";
export const TIERS_OF_MATERIAL: readonly MaterialTier[] = ["stylized", "realistic"];

export type TextureSet = "grass" | "mulch" | "soil" | "gravel" | "pavers" | "flagstone" | "concrete" | "timber";
export const TEXTURE_SETS: readonly TextureSet[] = ["grass", "mulch", "soil", "gravel", "pavers", "flagstone", "concrete", "timber"];

interface SpecBase {
  kind: MaterialKind;
  base: string; // #RRGGBB
  /** Cut away in world-anchored stripes: an estimate, never shown as measured. */
  hatch?: boolean;
  opacity?: number;
}
export interface StylizedSpec extends SpecBase {
  tier: "stylized";
  bands: 3; // banded diffuse, no specular in the stylized tier
}
/** Realistic tier (M9-01): metal-rough PBR. `maps` names a KTX2 set (colour, normal, ORM) tiled every `repeatM` metres. */
export interface RealisticSpec extends SpecBase {
  tier: "realistic";
  roughness: number;
  metalness: number;
  maps?: { set: TextureSet; repeatM: number };
  /** Screen-space reflections on this surface (pavers), high tier only. */
  ssr?: boolean;
}
export type MaterialSpec = StylizedSpec | RealisticSpec;

type Extra = { hatch?: boolean; opacity?: number };
const S = (base: string, extra: Extra = {}) => ({ base, bands: 3 as const, ...extra });

const STYLIZED: Record<MaterialKind, Omit<StylizedSpec, "kind" | "tier">> = {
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

// Realistic tier. A kind with `maps` is textured; every other kind is untextured PBR (still realistic,
// never an alias). Colour comes from the stylized base so the two looks agree on what a surface is;
// hatch and opacity are copied from the stylized spec (the estimate hatch is an accuracy rule, not a look).
const R = (rough: number, maps?: { set: TextureSet; repeatM: number }, extra: { metal?: number; ssr?: boolean } = {}) =>
  ({ roughness: rough, metalness: extra.metal ?? 0, maps, ssr: extra.ssr });
const TEX: Partial<Record<MaterialKind, ReturnType<typeof R>>> = {
  terrace: R(0.95, { set: "grass", repeatM: 1.5 }), lawn: R(0.95, { set: "grass", repeatM: 1.5 }),
  lawn_level: R(0.95, { set: "grass", repeatM: 1.5 }), lawn_gentle: R(0.95, { set: "grass", repeatM: 1.5 }), lawn_steep: R(0.95, { set: "grass", repeatM: 1.5 }),
  mulch: R(1, { set: "mulch", repeatM: 1 }), planting: R(1, { set: "mulch", repeatM: 1 }), play_area: R(1, { set: "mulch", repeatM: 1 }), topsoil: R(1, { set: "mulch", repeatM: 1 }),
  soil: R(1, { set: "soil", repeatM: 1.5 }), topsoil_side: R(1, { set: "soil", repeatM: 1.5 }), section_face: R(1, { set: "soil", repeatM: 1.5 }), front_face: R(1, { set: "soil", repeatM: 1.5 }),
  gravel: R(0.9, { set: "gravel", repeatM: 1 }), shed_pad: R(0.9, { set: "gravel", repeatM: 1 }), step_riser: R(0.9, { set: "gravel", repeatM: 1 }),
  pavers: R(0.55, { set: "pavers", repeatM: 1.2 }, { ssr: true }), patio: R(0.55, { set: "pavers", repeatM: 1.2 }, { ssr: true }),
  flagstone: R(0.8, { set: "flagstone", repeatM: 1.2 }), fire_pit: R(0.8, { set: "flagstone", repeatM: 1.2 }), step_tread: R(0.8, { set: "flagstone", repeatM: 1.2 }), step_side: R(0.8, { set: "flagstone", repeatM: 1.2 }),
  wall_face: R(0.85, { set: "concrete", repeatM: 1.5 }),
  deck: R(0.7, { set: "timber", repeatM: 1 }), deck_top: R(0.7, { set: "timber", repeatM: 1 }), deck_side: R(0.7, { set: "timber", repeatM: 1 }), deck_board: R(0.7, { set: "timber", repeatM: 1 }),
  bench: R(0.7, { set: "timber", repeatM: 1 }), planter: R(0.7, { set: "timber", repeatM: 1 }), pergola: R(0.7, { set: "timber", repeatM: 1 }), fence: R(0.7, { set: "timber", repeatM: 1 }), timber: R(0.7, { set: "timber", repeatM: 1 }),
};
/** Stylized base of the kind each set was cut for: a kind's texture is tinted by base / this, so lawn_level, lawn_gentle and lawn_steep stay distinguishable (slope classes) and dark timber stays dark. */
export const SET_REFERENCE: Record<TextureSet, string> = {
  grass: "#97C173", mulch: "#86603F", soil: "#7A573C", gravel: "#C9BFB0",
  pavers: "#DCCDB4", flagstone: "#B9AE9E", concrete: "#D8CFC0", timber: "#C9935F",
};
const REALISTIC_DEFAULT_ROUGHNESS = 0.85; // untextured kinds: house, roof, canopy, hedge, skirt and the rest

const KINDS: readonly MaterialKind[] = [...STAMP_KINDS, ...OBJECT_KINDS, ...PAINT_CLASSES, ...SCENE_KINDS];

export function allKinds(): MaterialKind[] {
  return Object.keys(STYLIZED) as MaterialKind[];
}

/** Draft v1/v2 feature materials, by the kind that draws them. */
export const FEATURE_MATERIAL_KIND: Record<FeatureMaterial, MaterialKind> = {
  lawn: "lawn_gentle", patio: "patio", bed: "mulch", block: "wall_face", boulder: "step_side",
  timber: "timber", house: "house_wall_front", deck: "deck_top", tree: "canopy", other: "other",
};

/** Texture edge by device and quality tier (M9-01): phones and the low tier get 1k, the rest 2k. */
export function textureRes(opts: { phone: boolean; tier: "low" | "medium" | "high" }): "1k" | "2k" {
  return opts.phone || opts.tier === "low" ? "1k" : "2k";
}

export function getSpec(kind: MaterialKind | (string & {}), tier: "stylized"): StylizedSpec;
export function getSpec(kind: MaterialKind | (string & {}), tier: "realistic"): RealisticSpec;
export function getSpec(kind: MaterialKind | (string & {}), tier: MaterialTier): MaterialSpec;
export function getSpec(kind: MaterialKind | (string & {}), tier: MaterialTier): MaterialSpec {
  const found = (STYLIZED as Record<string, Omit<StylizedSpec, "kind" | "tier"> | undefined>)[kind];
  if (!found) throw new Error(`no material for kind "${kind}"`);
  const { bands, ...shared } = found;
  if (tier === "stylized") return { kind: kind as MaterialKind, tier, bands, ...shared };
  const tex = TEX[kind as MaterialKind];
  const spec: RealisticSpec = {
    kind: kind as MaterialKind, tier, ...shared,
    roughness: tex?.roughness ?? REALISTIC_DEFAULT_ROUGHNESS, metalness: tex?.metalness ?? 0,
  };
  if (tex?.maps) spec.maps = tex.maps;
  if (tex?.ssr) spec.ssr = true;
  return spec;
}

// Every catalogued kind must have a spec, checked at load: a kind added to the catalogue without a
// look fails here, in node and in the browser, not as a grey mesh.
for (const kind of KINDS) { getSpec(kind, "stylized"); getSpec(kind, "realistic"); }
for (const m of FEATURE_MATERIALS) if (!KINDS.includes(FEATURE_MATERIAL_KIND[m])) throw new Error(`feature material ${m} maps to an unknown kind`);
