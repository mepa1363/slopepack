// Types for pack.json (see src/slopepack/packschema.py) and the decoded terrain.bin.

export type Point = [number, number];
export type Status = "measured" | "inferred";

export interface Prov {
  source: string;
  project: string | null;
  acquired: string;
  method: string;
  status: string;
  sigma_v_m: number | null;
  sigma_h_m: number | null;
  sigma_from: string;
  quantity: string | null;
  sigma: number | null;
  dims: 2 | 3;
}

export interface BufferView { name: string; dtype: "float32" | "uint8"; offset: number; length: number }
export interface ClassBuffer { buffer: string; values: Record<string, number> }

export interface PackTerrace { id: string; level_m: number; surface: string; polygons: Point[][][] }
export interface PackWall {
  id: string;
  type: string;
  coords: Point[];
  samples: [number, number | null, number | null][];
}
export interface PackOption { option: "A" | "B" | "C"; terraces: PackTerrace[]; walls: PackWall[] }
export interface PackKeep { id: string; kind: string; polygons: Point[][][] }
export interface Quantity {
  value: number | null;
  low: number | null;
  high: number | null;
  sigma: number | null;
  unit: string;
  status: string;
  prov: string[];
  method: string;
  reason: string | null;
}
export interface WallCheck {
  id: string;
  type: string;
  length_m: Quantity;
  max_height_m: Quantity;
  combined_height_m: Quantity;
  combined_with: string[];
  permit: boolean | null;
  reason: string | null;
}
export interface DrainageCheck { status: string; reason: string | null; indicative: string | null; min_fall_pct: Quantity | null }
export interface ObjectRuleCheck {
  name: string; status: "pass" | "fail" | "unknown"; reason: string; rule: string | null;
  rule_status: "confirmed" | "default" | "placeholder" | null; indicative: "pass" | "fail" | "unknown" | null; prov: string[];
}
export interface ObjectCheck {
  id: string; kind: string;
  footprint_area_m2: Quantity | null; length_m: Quantity | null;
  ground_height_m: Quantity; ground_drop_m: Quantity;
  floor_level_m: Quantity | null; clearance_min_m: Quantity | null; clearance_far_end_m: Quantity | null;
  soil_to_add_m3: Quantity | null;
  checks: ObjectRuleCheck[];
}
/** A Shape stamp or concept-brush stroke as checked (check step version 9). A concept stamp feeds no check. */
export interface StampCheck {
  id: string; kind: string; role: "designed" | "concept";
  level_m: Quantity | null; area_m2: Quantity | null; daylit: boolean | null; reason: string | null;
}
export interface CheckCounts { passed: Quantity; failed: Quantity; unknown: Quantity; placeholder: Quantity }
/** What a homeowner compares, computed by the engine (ADR 0028). */
export interface OptionSummary {
  soil_to_add_m3: Quantity; usable_area_m2: Quantity; checks: CheckCounts;
  /** Added by check step version 8; absent in older packs. */
  wall_length_m?: Quantity | null; wall_max_height_m?: Quantity | null;
}
export interface OptionCheck {
  option: string;
  cut_m3: Quantity;
  fill_m3: Quantity;
  changed_area_m2: Quantity;
  terraces: { id: string; surface: string; level_m: Quantity; area_m2: Quantity }[];
  inferred_area_m2: Quantity;
  walls: WallCheck[];
  conflicts: { kind: string; a: string; b: string; status: string; overlap_m2: Quantity }[];
  drainage: DrainageCheck;
  takeoff: { block_courses: Quantity; base_gravel_m3: Quantity; backfill_m3: Quantity };
  objects?: ObjectCheck[];
  summary?: OptionSummary | null;
  /** Added by check step version 9; absent in older packs. Walls of a stamp are `<stamp id>:e<i>`. */
  stamps?: StampCheck[];
  concept_area_m2?: Quantity | null;
}
export interface ChecksDoc {
  provenance: Record<string, Prov>;
  rules: Record<string, { value: number; status: string; source: string }>;
  not_checked: string[];
  existing_drainage: DrainageCheck | null;
  options: OptionCheck[];
}

export interface PackEave {
  value_m: number; sigma_v_m: number; status: "user-confirmed"; confirmed: string; estimate_m: number; prov: string;
}
export interface PackBuilding {
  footprint: number; status: "inferred" | "unknown"; basis: string; reason: string | null;
  lower_roof_m: number | null; upper_roof_m: number | null; median_m: number | null; max_m: number | null;
  sigma_v_m: number | null; cells: number; missing_cells: number; prov: string | null; eave?: PackEave | null;
  fingerprint?: string | null;
}
export interface PackTree {
  x: number; y: number; height_m: number; crown_radius_m: number; sigma_v_m: number;
  status: "inferred" | "user-confirmed" | "removed"; prov: string;
  fingerprint?: string | null; outside_parcel_m?: number | null; parcel_sigma_h_m?: number | null; decided?: string | null;
}
export interface PackFence {
  id: string; coords: Point[]; height_m: number | null; sigma_v_m?: number | null; dated?: string | null; status: "inferred" | "user-confirmed" | "designed"; prov: string;
}
export interface Structures {
  status: "inferred" | "unknown"; reason: string | null; project: string; acquired: string;
  vertical_accuracy_m: number | null; vertical_accuracy_source: string | null;
  ground_acquired: string | null; stale: boolean; note: string | null; height_reference: "accepted-ground";
  unapplied_eaves?: { height_m: number; confirmed: string }[];
  unapplied_trees?: { fingerprint: string; status: "user-confirmed" | "removed"; decided: string }[];
  buildings: PackBuilding[]; trees: PackTree[]; fences: PackFence[];
}

export interface AlignmentScan {
  sha256: string;
  points: [number, number, number][];
  frame: "metric-z-up";
  input_up_axis: "Y" | "Z";
  source: string;
  acquired: string;
  status: "measured";
  sigma_v_m: number;
  sigma_h_m: number;
  method: string;
  rms_limit_m: number;
}

/** The scan placed by the 4-parameter fit (ADR 0012): x, y, z, heading only, no scale or tilt. */
export interface FittedScan {
  sha256: string;
  points: [number, number, number][];
  frame: "pack-local";
  status: "measured";
  source: string;
  acquired: string;
  sigma_v_m: number;
  sigma_h_m: number | null;
  parameters: { x: number; y: number; z: number; heading_deg: number };
  registration_rms_m: number;
  independent_accuracy_status: "pass" | "unknown";
  method: string;
}

export interface Pack {
  version: 1;
  origin: { e: number; n: number; h: number; crs: string; vdatum: string; method: string };
  heightfield: { width: number; height: number; cell_m: number; x0: number; y0: number; nodata: "NaN"; buffers: BufferView[]; encoding?: "raw" | "gzip" };
  layers: {
    contours: { elev: number; interval_m: number; index: boolean; status: Status; prov: string; line: Point[] }[];
    spots: { kind: string; x: number; y: number; h: number; sigma_v_m: number; status: Status; prov: string }[];
    parcel: { polygons: Point[][][] };
    footprints: { polygons: Point[][][]; kind: string | null; area_m2: number | null }[];
  };
  options?: PackOption[];
  keep?: PackKeep[];
  checks?: ChecksDoc | null;
  site: { name: string; address: string | null; roll_number: string | null; dls: Record<string, string> };
  provenance: Record<string, Record<string, Prov>>;
  class_buffers: Record<string, ClassBuffer>;
  alignment_scan?: AlignmentScan | null;
  fitted_scan?: FittedScan | null;
  observations?: { project: string; acquisition: string; attribution: string; paired_cells: number;
    missing_cells: number; negative_cells: number };
  exploration?: ExplorationLayout | null;
  structures?: Structures | null;
}

export interface ExplorationLayout {
  source: string;
  date: string;
  deck_start: Point;
  direction: Point;
  width_m: number;
  extended_depth_m: number;
  hybrid_depth_m: number;
  planting: [number, number, number, number];
  play: [number, number, number, number];
  route: Point[];
}

/** Decoded heightfield. Row 0 is north. x is east, y is north, in local metres. */
export interface Terrain {
  width: number;
  height: number;
  cell: number;
  x0: number;
  y0: number;
  z: Float32Array; // height minus origin.h, NaN = no data
  status: Uint8Array; // 0 outside, 1 measured, 2 inferred
  observations?: Float32Array[];
  deriveStatus: Uint8Array;
  flowStatus: Uint8Array;
  slope: Float32Array; // percent
  aspect: Float32Array; // degrees clockwise from north
  flowDir: Float32Array; // degrees clockwise from north, -1 = no downslope neighbour
  flowAcc: Float32Array; // m^2
}

export function decodeTerrain(pack: Pack, bin: ArrayBuffer): Terrain {
  const hf = pack.heightfield;
  const need = hf.width * hf.height;
  const get = <T extends Float32Array | Uint8Array>(name: string): T => {
    const v = hf.buffers.find((b) => b.name === name);
    if (!v) throw new Error(`terrain.bin has no buffer "${name}"`);
    if (v.length !== need) throw new Error(`buffer "${name}" has ${v.length} cells, expected ${need}`);
    if (v.offset % 4 !== 0 || v.offset + v.length * (v.dtype === "float32" ? 4 : 1) > bin.byteLength)
      throw new Error(`buffer "${name}" lies outside terrain.bin`);
    return (v.dtype === "float32" ? new Float32Array(bin, v.offset, v.length) : new Uint8Array(bin, v.offset, v.length)) as T;
  };
  return {
    width: hf.width,
    height: hf.height,
    cell: hf.cell_m,
    x0: hf.x0,
    y0: hf.y0,
    z: get("z"),
    status: get("status"),
    observations: pack.observations ? ["dtm", "dsm", "height"].map(name => get<Float32Array>("observed_" + name)) : undefined,
    deriveStatus: get("derive_status"),
    flowStatus: get("flow_status"),
    slope: get("slope_pct"),
    aspect: get("aspect_deg"),
    flowDir: get("flow_dir_deg"),
    flowAcc: get("flow_acc_m2"),
  };
}

function base64ToBuffer(b64: string): ArrayBuffer {
  const bin = atob(b64.trim());
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

export function inflateGzip(buffer: ArrayBuffer): Promise<ArrayBuffer> {
  const stream = new Blob([buffer]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream).arrayBuffer();
}

/** Read the inlined pack (opens from file://); fall back to fetching files next to the page. */
export async function loadAll(): Promise<{ pack: Pack; terrain: Terrain }> {
  const packElement = document.getElementById("pack");
  const terrainElement = document.getElementById("terrain");
  const packTag = packElement?.textContent?.trim();
  const terrainTag = terrainElement?.textContent?.trim();
  let pack: Pack;
  let bin: ArrayBuffer;
  if (packElement && terrainElement && packTag && terrainTag) {
    const inlineTerrain = base64ToBuffer(terrainTag);
    const [json, terrain] = await Promise.all([
      packElement.dataset.encoding === "gzip"
        ? inflateGzip(base64ToBuffer(packTag)).then((bytes) => new TextDecoder().decode(bytes))
        : packTag,
      terrainElement.dataset.encoding === "gzip" ? inflateGzip(inlineTerrain) : inlineTerrain,
    ]);
    pack = JSON.parse(json) as Pack;
    bin = terrain;
  } else {
    const p = await fetch("pack.json");
    if (!p.ok) throw new Error("no inlined pack and pack.json could not be fetched");
    pack = (await p.json()) as Pack;
    const compressed = pack.heightfield.encoding === "gzip";
    const name = compressed ? "terrain.bin.gz" : "terrain.bin";
    const b = await fetch(name);
    if (!b.ok) throw new Error(`no inlined terrain and ${name} could not be fetched`);
    bin = await b.arrayBuffer();
    if (compressed) bin = await inflateGzip(bin);
  }
  if (pack.version !== 1) throw new Error(`unsupported pack version ${String(pack.version)}`);
  return { pack, terrain: decodeTerrain(pack, bin) };
}
