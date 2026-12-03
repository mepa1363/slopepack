// Default object params (metres): the same numbers as src/slopepack/objects.py `_PARAMS`
// (tests/yard/test_catalog_kinds.py compares them). Defaults only: a homeowner's first guess,
// never a rule. Every value placed from here carries src "default".
import type { ObjectKind } from "./kinds.ts";

export type ParamValue = number | boolean | string;

export const OBJECT_DEFAULTS: Record<ObjectKind, Record<string, ParamValue>> = {
  deck: { length_m: 4.8, width_m: 3.6, top_m_above_ground: 0.6, rail: true, rail_height_m: 0.9 },
  pergola: { length_m: 4.0, width_m: 3.0, height_m: 2.4, post_spacing_m: 2.0 },
  fire_pit: { diameter_m: 1.0 },
  planting: { length_m: 3.0, width_m: 1.2, species_class: "shrub", mature_height_m: 1.0 },
  fence: { height_m: 1.8 },
  planter: { length_m: 2.0, width_m: 1.0, height_m: 0.4 },
  bench: { length_m: 1.5, width_m: 0.5, height_m: 0.45 },
  shed_pad: { length_m: 3.0, width_m: 2.0 },
  play_area: { length_m: 4.0, width_m: 3.0 },
};
/** A fence placed by a click runs this far along its heading (objects.py FENCE_DEFAULT_LENGTH_M). */
export const FENCE_DEFAULT_LENGTH_M = 3.0;
/** A fire pit's circle is this many straight sides (objects.py CIRCLE_SEGMENTS). */
export const CIRCLE_SEGMENTS = 32;
