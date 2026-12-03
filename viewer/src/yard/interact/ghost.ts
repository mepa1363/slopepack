// The placement ghost (spec §6.1): pure state, no three.js. It follows the pointer through
// snapPoint, turns 15 degrees on R, and commits one `add` op carrying every default param with
// src "default". Its tint is the preview rule status; with no engine answer it is `unknown`,
// never `pass` (CLAUDE.md: status is pass | fail | unknown).
import type { AddOp } from "../doc/ops.ts";
import { CIRCLE_SEGMENTS, FENCE_DEFAULT_LENGTH_M, OBJECT_DEFAULTS, type ParamValue } from "../catalog/defaults.ts";
import type { ObjectKind } from "../catalog/kinds.ts";
import { snapPoint, turn, GRID_M, type HouseFrame, type Pt } from "./snap.ts";

export type GhostStatus = "pass" | "fail" | "unknown";

/** The engine's rectangle (objects.build_geometry): the long side runs along the heading. */
export function rectRing(centre: Pt, length: number, width: number, headingDeg: number): Pt[] {
  const h = headingDeg * Math.PI / 180, along = [Math.sin(h), Math.cos(h)], across = [Math.cos(h), -Math.sin(h)];
  return ([[-1, -1], [1, -1], [1, 1], [-1, 1]] as const).map(([sl, ss]): Pt => [
    centre[0] + sl * length / 2 * along[0] + ss * width / 2 * across[0],
    centre[1] + sl * length / 2 * along[1] + ss * width / 2 * across[1],
  ]);
}

export interface GhostInit {
  kind: ObjectKind;
  frame: HouseFrame | null;
  segments: [Pt, Pt][];
  params?: Record<string, ParamValue>;
  headingDeg?: number;
}
export interface CommitMeta { option: "A" | "B" | "C"; at: string; id: string; opId: string }

export function createGhost(init: GhostInit) {
  const params = { ...OBJECT_DEFAULTS[init.kind], ...(init.params ?? {}) };
  let heading = init.headingDeg ?? (init.frame?.headingDeg ?? 0);
  let centre: Pt = [0, 0];
  let preview: GhostStatus | null = null;
  let placed = false;
  const num = (k: string): number => params[k] as number;

  function footprint(): Pt[] {
    if (init.kind === "fire_pit") {
      const r = num("diameter_m") / 2;
      return Array.from({ length: CIRCLE_SEGMENTS }, (_, i): Pt => {
        const a = -(2 * Math.PI * i) / CIRCLE_SEGMENTS; // clockwise, like shapely's buffer
        return [centre[0] + r * Math.cos(a), centre[1] + r * Math.sin(a)];
      });
    }
    if (init.kind === "fence") {
      const h = heading * Math.PI / 180;
      return [centre, [centre[0] + FENCE_DEFAULT_LENGTH_M * Math.sin(h), centre[1] + FENCE_DEFAULT_LENGTH_M * Math.cos(h)]];
    }
    return rectRing(centre, num("length_m"), num("width_m"), heading);
  }

  return {
    kind: init.kind,
    move(p: Pt, o: { alt: boolean }): Pt {
      placed = true; preview = null;
      centre = snapPoint(p, { frame: init.frame, segments: init.segments, free: o.alt }).point;
      return centre;
    },
    /** One step of the grid along x or y of the frame (arrow keys). */
    nudge(dx: number, dy: number): Pt {
      preview = null;
      const f = init.frame ?? { origin: [0, 0] as Pt, headingDeg: 0 };
      const h = f.headingDeg * Math.PI / 180;
      centre = [centre[0] + (dx * Math.sin(h) - dy * Math.cos(h)) * GRID_M, centre[1] + (dx * Math.cos(h) + dy * Math.sin(h)) * GRID_M];
      return centre;
    },
    rotate(): number { preview = null; heading = turn(heading); return heading; },
    headingDeg: (): number => heading,
    centre: (): Pt => centre,
    footprint,
    setPreview(s: GhostStatus | null): void { preview = s; },
    status: (): GhostStatus => preview ?? "unknown",
    commit(meta: CommitMeta): AddOp {
      if (!placed) throw new Error("Move the pointer over the yard before placing.");
      const ring = footprint();
      const geometry_projected = init.kind === "fence"
        ? { type: "LineString" as const, coordinates: ring as [Pt, Pt] }
        : { type: "Polygon" as const, coordinates: [[...ring, ring[0]]] as [Pt[]] as never };
      const values: AddOp["values"] = {};
      for (const [k, v] of Object.entries(params)) values[k] = { v, src: "default" };
      return {
        op: "add", op_id: meta.opId, origin: "hand", at: meta.at, target: "object", id: meta.id, kind: init.kind,
        option: meta.option, geometry_projected, heading_deg: heading, values,
      } as AddOp;
    },
  };
}
