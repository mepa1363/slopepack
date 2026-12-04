import type { ChecksDoc, Pack, Point, Terrain } from "../pack";

export type Slot = "A" | "B" | "C";
export type Geometry =
  { type: "LineString"; coordinates: Point[] } |
  { type: "Polygon"; coordinates: Point[][] } |
  { type: "MultiPolygon"; coordinates: Point[][][] };
export type Kind = "terrace" | "wall" | "keep";

export interface Feature {
  id: string;
  kind: Kind;
  option: Slot | null;
  material: string;
  level_m: number | null;
  geometry_projected: Geometry;
}
export type ObjectKind = "deck" | "pergola" | "fire_pit" | "planting" | "fence";
export interface ObjectParam { value: number | boolean | string; source: "default" | "user-set" }
/** A placed deck, pergola, fire pit, planting or fence (ADR 0023). Geometry is EPSG:2955 metres. */
export interface DraftObject {
  id: string;
  kind: ObjectKind;
  option: Slot;
  geometry_projected: { type: "Polygon"; coordinates: Point[][] } | { type: "LineString"; coordinates: Point[] };
  heading_deg: number;
  params: Record<string, ObjectParam>;
  status: "designed";
  provenance: { source: string; method: string; acquired: string; status: "designed"; sigma_v_m: number | null };
}
type Provenance = DraftObject["provenance"];
/** A terrace pad: `level_m`, `edges` (one letter per outline edge, w wall or b batter) and `batter_ratio`. */
export interface TerraceStamp {
  id: string;
  kind: "terrace";
  option: Slot;
  geometry_projected: { type: "Polygon"; coordinates: Point[][] };
  params: { level_m: ObjectParam; edges: ObjectParam; batter_ratio: ObjectParam };
  status: "designed";
  provenance: Provenance;
}
/** A path, berm or steps stamp: a centreline. A swale is a berm with a negative `height_m`. */
export interface LineStamp {
  id: string;
  kind: "path" | "berm" | "steps";
  option: Slot;
  geometry_projected: { type: "LineString"; coordinates: Point[] };
  params: Record<string, ObjectParam>;
  status: "designed";
  provenance: Provenance;
}
export type Stamp = TerraceStamp | LineStamp;
/** One concept-brush stroke: raise or lower, radius and strength. It feeds no check. */
export interface Brush {
  id: string;
  kind: "concept_brush";
  option: Slot;
  geometry_projected: { type: "LineString"; coordinates: Point[] };
  params: { mode: ObjectParam; radius_m: ObjectParam; strength_m: ObjectParam };
  status: "designed";
  provenance: Provenance;
}
/** One plant at a point, optionally in a planting bed (an object of kind planting). */
export interface Plant {
  id: string;
  option: Slot;
  species: string;
  geometry_projected: { type: "Point"; coordinates: Point };
  bed_id?: string | null;
  params: Record<string, ObjectParam>;
  status: "designed";
  provenance: Provenance;
}
/** The paint raster: sorted runs [row, first column, length, class index] on the global 0.10 m lattice. */
export interface PaintRef { raster_sha256: string; classes: string[]; cell_m: 0.1; runs: [number, number, number, number][] }
export interface Draft {
  version: 3;
  units: "m";
  crs: "EPSG:2955";
  vertical_datum: "CGVD2013";
  options: Partial<Record<Slot, string>>;
  features: Feature[];
  objects: DraftObject[];
  stamps: Stamp[];
  brushes: Brush[];
  plants: Plant[];
  paint: PaintRef | null;
  /** Ids that were removed and are never reused. */
  tombstones: string[];
}
export interface DraftState {
  revision: number;
  draft: Draft;
  can_undo: boolean;
  can_redo: boolean;
  feature_map: Record<string, string>;
  source_options_sha: string | null;
}
export interface Project {
  id: string;
  name: string;
  address: string;
  parcel_id: string | null;
  created: string;
  revision: number;
  ready: boolean;
  needs_adopt?: boolean;
  option_count: number;
  archived?: boolean;
  preview_id?: string;
  dls?: { reason?: string; legal_location?: string };
  surface: "base" | "fused";
}
export interface Candidate {
  parcel: { address: string | null; cpid: string | null; roll_number: string | null; geometry: Geometry };
  footprints: { geometry: Geometry }[];
  terrain: { id: string; acquired: string; resolution_m: number; coverage: number }[];
  coverage_error: string | null;
  licence: string;
}
export type IssueGeometry = Geometry | { type: "MultiLineString"; coordinates: Point[][] };
export type DesignIssue = { feature_id: string; message: string; geometry_projected?: IssueGeometry };

export interface Job {
  id: string;
  kind: string;
  state: "queued" | "running" | "cancel_requested" | "cancelled" | "succeeded" | "failed" | "interrupted";
  started?: string;
  finished?: string;
  step: string | null;
  steps: { name: string; state: string }[];
  error?: { code: string; message: string; issues?: DesignIssue[] };
}
export type Site = { pack: Pack; terrain: Terrain };
export type Checks = {
  status: "missing" | "current" | "stale";
  document: ChecksDoc | null;
  revision?: number;
  feature_map?: Record<string, string>;
  names?: Partial<Record<Slot, string>>;
};
export type Fit = {
  status: string; reason: string | null; registration_rms_m: number | null;
  inliers: number; independent_accuracy_status: string; qa: Qa | null;
};
export type Qa = { kind: string; method: string; classes: Record<string, {
  n: number; mean_bias_m?: number; bias_m?: number; rms_m?: number; rmse_m?: number; p95_abs_m?: number; status: string; reason?: string;
}> };
export type Surfaces = {
  surface: "base" | "fused" | null; candidate_fit: Fit | null; alignment_id: string | null;
  qa_fused: Qa | null; qa_base: Qa | null;
};
export type Delivery = {
  id: string; revision: number; generated: string; options: Slot[];
  formats: string[]; bytes: number; over_budget: boolean; qa_status: string;
  /** Server-computed: built from the current surface, checks and revision. */
  current: boolean;
};

export interface ChatLogEntry {
  at: string; message: string; text: string; option: Slot;
  outcome: "applied" | "refused" | "answered";
  refusals: { code: string; message: string }[];
}
export interface ChatStatus {
  available: boolean; reason: string | null; model: string;
  sends: string[]; not_sent: string[]; log: ChatLogEntry[];
}
