/**
 * Starter species catalogue (spec 6.3). DATA ONLY: every number here is a `default` working value
 * for a first sketch, not a measurement and not a nursery spec. Confirm with a local nursery before
 * a species is quoted to a client. Zones are NRCan plant hardiness zones; Calgary is 4a/4b.
 */
export const ZONES = ["0a", "0b", "1a", "1b", "2a", "2b", "3a", "3b", "4a", "4b", "5a", "5b"] as const;
export type Zone = (typeof ZONES)[number];
export type Sun = "full" | "part" | "shade";
/** The tree-bake archetype: species of one form share meshes and are tinted per species. */
export type Form =
  | "round_tree" | "oval_tree" | "columnar_tree" | "spruce" | "pine" | "arbor_vitae"
  | "mound_shrub" | "upright_shrub" | "ground_cover" | "grass_clump";

export interface Species {
  id: string;
  common: string;
  latin: string;
  form: Form;
  mature_height_m: number;
  mature_spread_m: number;
  years_to_mature: number;
  sapling_fraction: number;
  sun: Sun;
  zone_min: Zone;
  bloom_months: number[];
  /** True when the plant is bare (or, for grasses and perennials, dies back) in winter: drives leaf-on/leaf-off. */
  deciduous: boolean;
  /** Foliage colour for January to December. */
  seasonal_colour: string[];
  /** Baked LOD files; filled by the asset pipeline (M4-06/M4-07b). */
  lod_assets: string[];
  licence: string;
  source: "default";
  source_note: string;
  /** When the working values were set. Heights and spreads are single typical values, not ranges: add a range before any check consumes them. */
  source_date: string;
}

// green_ash: Calgary has scaled back new ash planting (emerald ash borer risk); check before recommending.
const NOTE = "working default for sketching; confirm with a local nursery before quoting";
const SOURCE_DATE = "2026-12-02";
const EVERGREEN_FORMS: Form[] = ["spruce", "pine", "arbor_vitae"];
const EVERGREEN_IDS = new Set(["mugo_pine", "savin_juniper"]);
/** Twelve month colours from four seasons, for Calgary's late leaf-out: winter Nov-Apr, spring May, summer Jun-Aug, autumn Sep-Oct. */
const seasons = (winter: string, spring: string, summer: string, autumn: string): string[] =>
  [winter, winter, winter, winter, spring, summer, summer, summer, autumn, autumn, winter, winter];
const evergreen = (c: string) => seasons(c, c, c, c);
const DECID = (autumn: string, winter = "#6b5a48") => seasons(winter, "#8fbf5a", "#4f8a3a", autumn);

type Row = [
  id: string, common: string, latin: string, form: Form, h: number, spread: number, years: number,
  sapling: number, sun: Sun, zone: Zone, bloom: number[], colour: string[],
];

const ROWS: Row[] = [
  ["manitoba_maple", "Manitoba maple", "Acer negundo", "round_tree", 12, 9, 25, 0.12, "full", "2b", [], DECID("#c9b84a")],
  ["amur_maple", "Amur maple", "Acer ginnala", "round_tree", 6, 5, 20, 0.15, "full", "3a", [5], DECID("#c8321e")],
  ["trembling_aspen", "Trembling aspen", "Populus tremuloides", "oval_tree", 15, 6, 25, 0.1, "full", "1a", [], DECID("#e0b81c", "#c9c3b0")],
  ["paper_birch", "Paper birch", "Betula papyrifera", "oval_tree", 14, 7, 25, 0.1, "full", "2a", [], DECID("#d9b22a", "#d8d2c4")],
  ["brandon_elm", "Brandon elm", "Ulmus americana 'Brandon'", "round_tree", 15, 10, 30, 0.1, "full", "2b", [], DECID("#d2a82c")],
  ["green_ash", "Green ash", "Fraxinus pennsylvanica", "round_tree", 14, 8, 25, 0.1, "full", "3a", [], DECID("#d8c040")],
  ["bur_oak", "Bur oak", "Quercus macrocarpa", "round_tree", 15, 12, 40, 0.08, "full", "2b", [], DECID("#a8742a")],
  ["greenspire_linden", "Greenspire linden", "Tilia cordata 'Greenspire'", "oval_tree", 12, 7, 30, 0.1, "full", "3a", [7], DECID("#d8c24a")],
  ["mountain_ash", "European mountain ash", "Sorbus aucuparia", "oval_tree", 9, 6, 20, 0.12, "full", "3a", [6], DECID("#c9561e")],
  ["schubert_chokecherry", "Schubert chokecherry", "Prunus virginiana 'Schubert'", "round_tree", 7, 5, 15, 0.15, "full", "2a", [5], seasons("#6b5a48", "#7a4a6a", "#5e2f52", "#8a3040")],
  ["flowering_crabapple", "Flowering crabapple", "Malus 'Rosybloom'", "round_tree", 6, 5, 15, 0.15, "full", "3a", [5], DECID("#c89a30")],
  ["hawthorn", "Hawthorn", "Crataegus x mordenensis 'Snowbird'", "round_tree", 6, 5, 15, 0.15, "full", "3a", [6], DECID("#c0642a")],
  ["colorado_spruce", "Colorado spruce", "Picea pungens", "spruce", 14, 5, 40, 0.1, "full", "2a", [], evergreen("#4f7a86")],
  ["white_spruce", "White spruce", "Picea glauca", "spruce", 16, 5, 40, 0.1, "full", "1a", [], evergreen("#2f5a3a")],
  ["dwarf_alberta_spruce", "Dwarf Alberta spruce", "Picea glauca 'Conica'", "spruce", 2.5, 1.5, 25, 0.25, "full", "3a", [], evergreen("#3f7a46")],
  ["lodgepole_pine", "Lodgepole pine", "Pinus contorta var. latifolia", "pine", 15, 5, 40, 0.1, "full", "2a", [], evergreen("#3a6a3a")],
  ["scots_pine", "Scots pine", "Pinus sylvestris", "pine", 14, 7, 40, 0.1, "full", "2a", [], evergreen("#4a7640")],
  ["mugo_pine", "Mugo pine", "Pinus mugo", "mound_shrub", 1.5, 2, 15, 0.25, "full", "2a", [], evergreen("#2f6a3a")],
  ["brandon_cedar", "Brandon cedar", "Thuja occidentalis 'Brandon'", "arbor_vitae", 4, 1.5, 12, 0.2, "full", "3a", [], evergreen("#3a7a4a")],
  ["savin_juniper", "Savin juniper", "Juniperus sabina", "ground_cover", 1.2, 2.5, 8, 0.3, "full", "2a", [], evergreen("#4a7a5a")],
  ["common_lilac", "Common lilac", "Syringa vulgaris", "upright_shrub", 3.5, 3, 10, 0.2, "full", "3a", [5, 6], DECID("#a08a3a")],
  ["preston_lilac", "Preston lilac", "Syringa x prestoniae", "upright_shrub", 3, 2.5, 10, 0.2, "full", "2a", [6], DECID("#a89a4a")],
  ["potentilla", "Shrubby cinquefoil", "Dasiphora fruticosa", "mound_shrub", 1, 1.2, 4, 0.3, "full", "2a", [6, 7, 8, 9], DECID("#a8a04a")],
  ["saskatoon", "Saskatoon serviceberry", "Amelanchier alnifolia", "upright_shrub", 3, 2.5, 10, 0.2, "part", "2a", [5], DECID("#c8502a")],
  ["caragana", "Caragana", "Caragana arborescens", "upright_shrub", 4, 3, 10, 0.2, "full", "2a", [5], DECID("#c0b050")],
  ["red_osier_dogwood", "Red-osier dogwood", "Cornus sericea", "upright_shrub", 2.5, 3, 8, 0.25, "part", "2a", [6], DECID("#b0402e", "#a8302a")],
  ["anthony_waterer_spirea", "Anthony Waterer spirea", "Spiraea x bumalda", "mound_shrub", 0.9, 1, 5, 0.3, "full", "3b", [7, 8], DECID("#b05a3a")],
  ["bridal_wreath_spirea", "Bridal wreath spirea", "Spiraea x vanhouttei", "upright_shrub", 2, 2.5, 8, 0.25, "full", "3a", [6], DECID("#b8863a")],
  ["tatarian_honeysuckle", "Tatarian honeysuckle", "Lonicera tatarica", "upright_shrub", 3, 2.5, 8, 0.25, "full", "3a", [6], DECID("#b0b04a")],
  ["peking_cotoneaster", "Peking cotoneaster", "Cotoneaster lucidus", "upright_shrub", 2.5, 2, 8, 0.25, "full", "3a", [6], DECID("#c0402a")],
  ["ninebark", "Ninebark", "Physocarpus opulifolius", "upright_shrub", 2.5, 2.5, 8, 0.25, "full", "2a", [6], DECID("#a05a3a")],
  ["panicle_hydrangea", "Panicle hydrangea", "Hydrangea paniculata", "upright_shrub", 2, 2, 7, 0.25, "part", "3a", [7, 8, 9], DECID("#b0a050")],
  ["hansa_rose", "Hansa rose", "Rosa rugosa 'Hansa'", "mound_shrub", 1.2, 1.2, 5, 0.3, "full", "2a", [6, 7, 8], DECID("#c89a30")],
  ["alpine_currant", "Alpine currant", "Ribes alpinum", "mound_shrub", 1.2, 1.2, 6, 0.3, "part", "2a", [5], DECID("#c8b040")],
  ["staghorn_sumac", "Staghorn sumac", "Rhus typhina", "upright_shrub", 4, 4, 12, 0.2, "full", "3b", [6], DECID("#d0361e")],
  ["honeyberry", "Haskap honeyberry", "Lonicera caerulea", "mound_shrub", 1.5, 1.5, 6, 0.3, "full", "2a", [5], DECID("#b8b050")],
  ["highbush_cranberry", "Highbush cranberry", "Viburnum trilobum", "upright_shrub", 3, 3, 10, 0.2, "part", "2a", [6], DECID("#b8301e")],
  ["feather_reed_grass", "Karl Foerster feather reed grass", "Calamagrostis x acutiflora 'Karl Foerster'", "grass_clump", 1.4, 0.6, 3, 0.35, "full", "3a", [7, 8], seasons("#c8b890", "#7aa850", "#5e9a40", "#d0b068")],
  ["daylily", "Daylily", "Hemerocallis", "ground_cover", 0.7, 0.7, 3, 0.35, "full", "3a", [7, 8], seasons("#8a7a58", "#8fc060", "#5e9a40", "#c0a848")],
  ["hosta", "Hosta", "Hosta", "ground_cover", 0.6, 0.9, 4, 0.3, "shade", "3a", [7, 8], seasons("#8a7a58", "#8fc060", "#4a8a50", "#c8b850")],
  ["peony", "Peony", "Paeonia lactiflora", "ground_cover", 0.9, 0.9, 4, 0.3, "full", "2a", [6], seasons("#8a7a58", "#7aa850", "#4f8a3a", "#a0603a")],
];

export const SPECIES: Species[] = ROWS.map(([id, common, latin, form, h, spread, years, sapling, sun, zone, bloom, colour]) => ({
  id, common, latin, form,
  mature_height_m: h, mature_spread_m: spread, years_to_mature: years, sapling_fraction: sapling,
  deciduous: !EVERGREEN_FORMS.includes(form) && !EVERGREEN_IDS.has(id),
  sun, zone_min: zone, bloom_months: bloom, seasonal_colour: colour,
  lod_assets: [], licence: "none (data only)", source: "default", source_note: NOTE, source_date: SOURCE_DATE,
}));

export const speciesById = (id: string): Species | undefined => SPECIES.find((s) => s.id === id);
