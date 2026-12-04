// The fire pit (M4-04, ported from studio/objects3d.ts) plus its implicit pad. `pitLayout` is
// pure: local ENU metres, no three.js. The pad level is a preview, the mean of ground samples
// across the pad disc. It is not the engine's cell coverage, and it is not cut or fill.
// `buildPit` returns geometry and never makes a material. No known ground: nothing is drawn.
import * as THREE from "three";
import type { Point } from "../../../pack.ts";
import type { MaterialKind } from "../../catalog/kinds.ts";
import type { Ground } from "../massing.ts";

/** The pad reaches this far past the pit (m). The same number as objects.py FIRE_PIT_PAD_MARGIN_M. */
export const FIRE_PIT_PAD_MARGIN_M = 0.3;
/** Drawing sizes (m), the studio pit. */
export const PIT_WALL_HEIGHT_M = 0.35;
export const PAD_THICKNESS_M = 0.04;
/** Drawing colour of the flame. Not a measured value. */
export const FLAME_COLOUR = 0xe8741c;

export interface PitInput {
  centre: Point;
  diameter: number;
}
export interface PitLayout {
  centre: Point;
  radius: number;
  padRadius: number;
  /** Mean ground on the pad. Null when no sample has a ground height. */
  padLevel: number | null;
}

const RINGS = 4;

/** Mean of ground samples on the disc. A symmetric set, so a plane reads as the value at the centre. */
function padMean(cx: number, cy: number, radius: number, ground: Ground): number | null {
  let sum = 0, n = 0;
  const take = (x: number, y: number): void => {
    const z = ground(x, y);
    if (Number.isFinite(z)) { sum += z; n += 1; }
  };
  take(cx, cy);
  for (let ring = 1; ring <= RINGS; ring++) {
    const rr = radius * ring / RINGS;
    const count = 8 * ring;
    for (let k = 0; k < count; k++) {
      const a = 2 * Math.PI * k / count;
      take(cx + rr * Math.cos(a), cy + rr * Math.sin(a));
    }
  }
  return n ? sum / n : null;
}

export function pitLayout(i: PitInput, ground: Ground): PitLayout {
  const radius = i.diameter / 2;
  const padRadius = radius + FIRE_PIT_PAD_MARGIN_M;
  const padLevel = radius > 0 ? padMean(i.centre[0], i.centre[1], padRadius, ground) : null;
  return { centre: i.centre, radius, padRadius, padLevel };
}

export interface PitPart { kind: MaterialKind; name: string; geometry: THREE.BufferGeometry; unlit?: boolean }
export interface BuiltPit { parts: PitPart[] }

function disc(radiusTop: number, radiusBottom: number, height: number, segments: number, open: boolean): THREE.CylinderGeometry {
  return new THREE.CylinderGeometry(radiusTop, radiusBottom, height, segments, 1, open);
}

/** three.js axes: x east, y up, z = -north. The wall sits on the pad. */
export function buildPit(layout: PitLayout): BuiltPit {
  const level = layout.padLevel;
  if (level == null || !(layout.radius > 0)) return { parts: [] };
  const [cx, cy] = layout.centre;
  const r = layout.radius;
  const place = (geometry: THREE.BufferGeometry, y: number): THREE.BufferGeometry => geometry.translate(cx, y, -cy);
  const pad = place(disc(layout.padRadius, layout.padRadius, PAD_THICKNESS_M, 24, false), level - PAD_THICKNESS_M / 2);
  const wall = place(disc(r, r * 1.08, PIT_WALL_HEIGHT_M, 24, true), level + PIT_WALL_HEIGHT_M / 2);
  const floor = place(disc(r * 0.92, r * 0.92, 0.02, 24, false), level + PIT_WALL_HEIGHT_M * 0.7);
  const flame = place(disc(0, r * 0.45, PIT_WALL_HEIGHT_M * 1.1, 10, false), level + PIT_WALL_HEIGHT_M * 1.2);
  return {
    parts: [
      { kind: "fire_pit", name: "pad", geometry: pad },
      { kind: "fire_pit", name: "wall", geometry: wall },
      { kind: "fire_pit", name: "floor", geometry: floor },
      { kind: "fire_pit", name: "flame", geometry: flame, unlit: true },
    ],
  };
}
