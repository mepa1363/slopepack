// Handles on a selected object (spec §6.1, UI guide §5.8): a rotate ring, an arrow on each edge
// that resizes it, and a height arrow. Pure maths in EPSG:2955 doubles, no three.js. A drag is a
// Gesture: `move` is called many times, `end` returns ONE `update` op (or null when the snapped
// change is zero), so a drag is one undo step. The op carries a `delta_<param>` and the new
// footprint together, as apply.ts requires for a size.
import type { Doc, DesignOp } from "../doc/document.ts";
import type { UpdateOp } from "../doc/ops.ts";
type Pt = [number, number];
/** The rotate ring snaps to this step (degrees), like R on the ghost. */
const ROTATE_STEP_DEG = 15;

type DraftObject = Doc["objects"][number];

/** Edge drags snap to this step (m): the grid of snap.ts. */
export const RESIZE_STEP_M = 0.25;
/** Height arrow step (m); Shift halves it (UI guide §5.8). */
export const HEIGHT_STEP_M = 0.1;
export const HEIGHT_STEP_FINE_M = 0.05;
/** The rotate ring stands this far beyond the object's farthest corner (m). A drawing size. */
export const RING_MARGIN_M = 0.6;

export type Handle =
  | { type: "rotate"; at: Pt; radius: number }
  | { type: "edge"; index: number; param: "length_m" | "width_m"; at: Pt; normal: Pt }
  | { type: "radius"; param: "diameter_m"; at: Pt }
  | { type: "height"; param: string; at: Pt };

const HEIGHT_PARAM: Record<string, string> = {
  deck: "top_m_above_ground", pergola: "height_m", planter: "height_m", bench: "height_m",
};

function ringOf(o: DraftObject): Pt[] | null {
  const g = o.geometry_projected;
  if (g.type !== "Polygon") return null;
  const r = g.coordinates[0] as Pt[];
  return r.slice(0, -1);
}
const centroid = (r: Pt[]): Pt => [r.reduce((s, p) => s + p[0], 0) / r.length, r.reduce((s, p) => s + p[1], 0) / r.length];
const round = (v: number, step: number): number => Math.round(v / step) * step;
const clean = (v: number): number => Number(v.toFixed(9));

export function handlesFor(o: DraftObject): Handle[] {
  const ring = ringOf(o);
  if (!ring) return [];
  const c = centroid(ring);
  const out: Handle[] = [{ type: "rotate", at: c, radius: Math.max(...ring.map(p => Math.hypot(p[0] - c[0], p[1] - c[1]))) + RING_MARGIN_M }];
  if (ring.length === 4 && "length_m" in o.params && "width_m" in o.params) {
    const h = o.heading_deg * Math.PI / 180, along: Pt = [Math.sin(h), Math.cos(h)];
    ring.forEach((a, i) => {
      const b = ring[(i + 1) % 4], len = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const mid: Pt = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      let n: Pt = [(b[1] - a[1]) / len, -(b[0] - a[0]) / len];
      if ((mid[0] - c[0]) * n[0] + (mid[1] - c[1]) * n[1] < 0) n = [-n[0], -n[1]];
      const parallel = Math.abs(((b[0] - a[0]) * along[0] + (b[1] - a[1]) * along[1]) / len) > Math.SQRT1_2;
      out.push({ type: "edge", index: i, param: parallel ? "width_m" : "length_m", at: mid, normal: n });
    });
  }
  if ("diameter_m" in o.params) out.push({ type: "radius", param: "diameter_m", at: [c[0] + Math.max(...ring.map(p => Math.hypot(p[0] - c[0], p[1] - c[1]))), c[1]] });
  const hp = HEIGHT_PARAM[o.kind];
  if (hp && hp in o.params) out.push({ type: "height", param: hp, at: [c[0], c[1]] });
  return out;
}

export interface MoveOptions { /** Alt: keep the raw value. */ free?: boolean; /** Shift: the finer height step. */ fine?: boolean }
export interface EndMeta { opId: string; at: string }

export class Gesture {
  private o: DraftObject | null = null;
  private h: Handle | null = null;
  private value = 0;
  private opts: MoveOptions = {};
  private grab = 0;

  /** `grabDeg` is the pointer's bearing from the centre when the ring is grabbed: a turn is measured from it. */
  begin(o: DraftObject, h: Handle, grabDeg = 0): void { this.o = o; this.h = h; this.value = h.type === "rotate" ? grabDeg : 0; this.grab = grabDeg; this.opts = {}; }

  /** An edge or height drag: metres along the arrow. A rotation: the pointer's heading in degrees. */
  move(value: number, opts: MoveOptions = {}): void { this.value = value; this.opts = opts; }

  end(meta: EndMeta): DesignOp | null {
    const o = this.o, h = this.h;
    this.o = null; this.h = null;
    if (!o || !h) return null;
    const base = { op: "update" as const, op_id: meta.opId, origin: "hand" as const, at: meta.at, id: o.id };
    if (h.type === "height") {
      const step = this.opts.fine ? HEIGHT_STEP_FINE_M : HEIGHT_STEP_M;
      const d = this.opts.free ? this.value : round(this.value, step);
      if (d === 0) return null;
      return { ...base, values: { [`delta_${h.param}`]: { v: clean(d), src: "user" } } } as unknown as UpdateOp;
    }
    const ring = ringOf(o)!;
    if (h.type === "edge") {
      const d = this.opts.free ? this.value : round(this.value, RESIZE_STEP_M);
      if (d === 0) return null;
      const moved = ring.map((p, i): Pt => (i === h.index || i === (h.index + 1) % 4) ? [p[0] + h.normal[0] * d, p[1] + h.normal[1] * d] : p);
      return { ...base, geometry_projected: { type: "Polygon", coordinates: [[...moved, moved[0]]] },
        values: { [`delta_${h.param}`]: { v: clean(d), src: "user" } } } as unknown as UpdateOp;
    }
    if (h.type === "radius") {
      const d = this.opts.free ? this.value : round(this.value, RESIZE_STEP_M);
      const old = o.params.diameter_m.value as number;
      if (d === 0 || old + d <= 0) return null;
      const c = centroid(ring), k = (old + d) / old;
      const scaled = ring.map((p): Pt => [c[0] + (p[0] - c[0]) * k, c[1] + (p[1] - c[1]) * k]);
      return { ...base, geometry_projected: { type: "Polygon", coordinates: [[...scaled, scaled[0]]] },
        values: { delta_diameter_m: { v: clean(d), src: "user" } } } as unknown as UpdateOp;
    }
    const raw = o.heading_deg + this.value - this.grab;
    const heading = ((this.opts.free ? raw : round(raw, ROTATE_STEP_DEG)) % 360 + 360) % 360;
    if (heading === o.heading_deg) return null;
    const turn = (heading - o.heading_deg) * Math.PI / 180;
    const c = centroid(ring), cs = Math.cos(turn), sn = Math.sin(turn);
    // clockwise turn on a north-up map: x' = c + dx cos + dy sin, y' = c - dx sin + dy cos
    const turned = ring.map((p): Pt => {
      const dx = p[0] - c[0], dy = p[1] - c[1];
      return [c[0] + dx * cs + dy * sn, c[1] - dx * sn + dy * cs];
    });
    return { ...base, heading_deg: heading, geometry_projected: { type: "Polygon", coordinates: [[...turned, turned[0]]] } } as unknown as UpdateOp;
  }
}
