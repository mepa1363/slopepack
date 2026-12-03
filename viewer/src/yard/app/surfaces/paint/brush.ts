// The brush: one `paint` op per stroke, and the small helpers both tools share. Pure.
export const BRUSH_RADII = [0.25, 0.5, 1, 2] as const;
export const DEFAULT_RADIUS_M = 0.5;

/** A fresh 32-hex id (ADR 0029 D14). */
export const mintId = (): string => crypto.randomUUID().replaceAll("-", "");

/** Today as YYYY-MM-DD in the local calendar. */
export function today(now: Date = new Date()): string {
  const p = (v: number): string => String(v).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** The op for one brush stroke: cells within `radiusM` of the polyline. A single point paints a disk. */
export function brushOp(points: readonly (readonly number[])[], radiusM: number, paintClass: string, at: string, id: () => string): unknown {
  return {
    op: "paint", op_id: id(), origin: "hand", at, note: "brush",
    stroke: { points: points.map((p) => [p[0], p[1]]), radius_m: radiusM, paint_class: paintClass, mode: "brush" },
  };
}
