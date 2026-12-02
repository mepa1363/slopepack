// The kinds the yard can show (spec §3.3). The first three lists mirror what the Python side
// accepts (tests/yard/test_catalog_kinds.py compares them); SCENE_KINDS are surfaces that only
// the renderer knows (UI guide §2.2). Geometry names a kind; the MaterialRegistry picks the look.
export const STAMP_KINDS = ["terrace"] as const;
export const OBJECT_KINDS = ["deck", "pergola", "fire_pit", "planting", "fence"] as const;
export const PAINT_CLASSES = ["lawn", "mulch", "gravel", "pavers", "flagstone", "soil"] as const;
export const SCENE_KINDS = [
  "lawn_level", "lawn_gentle", "lawn_steep", "patio", "wall_face", "step_tread", "step_riser", "step_side",
  "section_face", "front_face", "topsoil", "topsoil_side", "deck_top", "deck_side", "deck_board", "timber",
  "house_wall_front", "house_wall_side", "roof", "house_opening", "canopy", "canopy_highlight", "hedge",
  "blossom", "skirt",
] as const;

export type ObjectKind = (typeof OBJECT_KINDS)[number];
export type PaintClass = (typeof PAINT_CLASSES)[number];
export type StampKind = (typeof STAMP_KINDS)[number];
export type SceneKind = (typeof SCENE_KINDS)[number];
export type MaterialKind = StampKind | ObjectKind | PaintClass | SceneKind;
