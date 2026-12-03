// A drawn shape becomes design ops (M5-02). The user picks what the closed stroke is after drawing it.
// This builds ops only; the engine stays the source of authoritative numbers. The level is a preview
// default (`src: "default"`): it is the mean of the existing ground under the shape, and grading is
// checked by the engine, not here.
import { MAX_EDGES } from "../doc/stamps.ts";
import type { Point } from "../../pack.ts";
import { cellsInRing, CELL_M } from "../doc/paint.ts";
import type { DrawPreview } from "./freehand.ts";

export type DrawnUse = "patio" | "lawn" | "path" | "bed" | "fence";
/** Ground height (m, CGVD2013) at an EPSG:2955 point, or null off the terrain. */
export type HeightAt = (east: number, north: number) => number | null;
export interface DrawnContext {
  option: string;
  /** YYYY-MM-DD */
  at: string;
  /** A fresh 32-hex id (ADR 0029 D14). */
  mintId: () => string;
  heightAt: HeightAt;
}

/** The edge band of a fill (m): under half a cell, so a cell whose centre is exactly half a cell
 * outside the edge is never decided by rounding. The fill is the cells whose centre is inside, plus none that rounding decides. */
const FILL_EDGE_M = 0.04;

/** Mean of the ground at the centres of the 0.10 m cells inside the ring, rounded to 0.01 m; null when none has ground. */
export function meanGround(ring: [number, number][], heightAt: HeightAt): number | null {
  let sum = 0;
  let count = 0;
  for (const [i, j] of cellsInRing(ring)) {
    const z = heightAt((i + 0.5) * CELL_M, (j + 0.5) * CELL_M);
    if (z === null) continue;
    sum += z;
    count += 1;
  }
  return count === 0 ? null : Math.round((sum / count) * 100) / 100;
}

/** The op schema allows at most 500 points in a polygon ring (closing point included). A patio
 * is also a terrace stamp, which has at most MAX_EDGES edges (stamps.ts): one more point closes it. */
const MAX_RING_POINTS = 500;
const MAX_PATIO_RING_POINTS = MAX_EDGES + 1;

function ringOf(preview: DrawPreview): [number, number][] {
  if (preview.geometry.type !== "Polygon") throw new Error("Only a closed stroke can be a patio or a lawn.");
  const ring = preview.geometry.coordinates[0] as Point[];
  if (ring.length > MAX_RING_POINTS) throw new Error("That outline has too many points. Draw it again with cleanup on.");
  return ring.slice(0, -1).map((p) => [p[0], p[1]] as [number, number]);
}

const fill = (ctx: DrawnContext, ring: [number, number][], paintClass: string, note: string) => ({
  op: "paint" as const, op_id: ctx.mintId(), origin: "hand" as const, at: ctx.at, note,
  stroke: { points: ring, radius_m: FILL_EDGE_M, paint_class: paintClass, mode: "fill" as const },
});

/** The op for a drawn shape: a patio is one batch (a terrace stamp at the mean ground plus pavers). */
export function drawnShapeOp(preview: DrawPreview, use: DrawnUse, ctx: DrawnContext): unknown {
  if (use === "path" || use === "bed" || use === "fence") {
    throw new Error(`A drawn ${use} is not built here yet (path waits for the M3 path stamp; beds and fences use the P3 drawn-object route).`);
  }
  const ring = ringOf(preview);
  if (use === "patio" && preview.geometry.coordinates[0].length > MAX_PATIO_RING_POINTS) {
    throw new Error("That outline has too many corners for a patio. Simplify the outline or draw it again with cleanup on.");
  }
  if (use === "lawn") return fill(ctx, ring, "lawn", "drawn lawn");
  const level = meanGround(ring, ctx.heightAt);
  if (level === null) throw new Error("There is no ground under that shape to grade a patio on.");
  const closed = preview.geometry.coordinates as Point[][];
  return {
    op: "batch", op_id: ctx.mintId(), origin: "hand", at: ctx.at,
    ops: [
      {
        op: "add", op_id: ctx.mintId(), origin: "hand", at: ctx.at, target: "stamp", id: ctx.mintId(),
        kind: "terrace", option: ctx.option, note: "drawn patio, level = mean of the existing ground (preview)",
        geometry_projected: { type: "Polygon", coordinates: closed },
        values: { level_m: { v: level, src: "default" } },
      },
      fill(ctx, ring, "pavers", "drawn patio"),
    ],
  };
}
