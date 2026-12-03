// The kinds the yard can show (spec §3.3). The first three lists mirror what the Python side
// accepts (tests/yard/test_catalog_kinds.py compares them); SCENE_KINDS are surfaces that only
// the renderer knows (UI guide §2.2); the feature materials map to kinds in registry.ts. Geometry names a kind; the MaterialRegistry picks the look.
export const STAMP_KINDS = ["terrace"] as const;
export const OBJECT_KINDS = ["deck", "pergola", "fire_pit", "planting", "fence", "planter", "bench", "shed_pad", "play_area"] as const;
export const PAINT_CLASSES = ["lawn", "mulch", "gravel", "pavers", "flagstone", "soil"] as const;
// Draft v1/v2 `features` (src/slopepack/studio/design.py Feature): the migrated drafts still carry them,
// and the renderer shows each by its `material`. A feature's kind (terrace, wall, keep) is a geometry
// role, not a surface.
export const FEATURE_MATERIALS = ["lawn", "patio", "bed", "block", "boulder", "timber", "house", "deck", "tree", "other"] as const;
export const SCENE_KINDS = [
  "lawn_level", "lawn_gentle", "lawn_steep", "patio", "wall_face", "step_tread", "step_riser", "step_side",
  "section_face", "front_face", "topsoil", "topsoil_side", "deck_top", "deck_side", "deck_board", "timber",
  "house_wall_front", "house_wall_side", "roof", "house_opening", "canopy", "canopy_highlight", "hedge",
  "blossom", "skirt", "dig_hatch", "fill_hatch", "other",
] as const;

export type ObjectKind = (typeof OBJECT_KINDS)[number];
export type PaintClass = (typeof PAINT_CLASSES)[number];
export type FeatureMaterial = (typeof FEATURE_MATERIALS)[number];
export type StampKind = (typeof STAMP_KINDS)[number];
export type SceneKind = (typeof SCENE_KINDS)[number];
export type MaterialKind = StampKind | ObjectKind | PaintClass | SceneKind;
