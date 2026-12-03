// Contours and flow arrows as line geometry, draped on a height raster (M3-10). Coordinates are
// scene metres as terrain.ts uses them: x = east, y = height, z = -north. The line colours are plain
// data for LineBasicMaterial built by the caller (materials are made in the registry, not here).
import * as THREE from "three";
import { sampleBilinear, type Grid, type HeightArray } from "../kernel/raster.ts";
import type { ContourSegment, FlowArrow } from "../kernel/overlays.ts";

const LIFT_M = 0.03; // above the ground so the lines are not z-fought away

function heightAt(z: HeightArray, g: Grid, x: number, y: number): number {
  const h = sampleBilinear(z, g, x, y);
  return Number.isFinite(h) ? h : NaN;
}

/** Positions (pairs of points) for contours. A contour point is at its level by definition, so no ground lookup. */
export function contourPositions(segs: readonly ContourSegment[]): Float32Array {
  const out: number[] = [];
  for (const s of segs) out.push(s.x0, s.level + LIFT_M, -s.y0, s.x1, s.level + LIFT_M, -s.y1);
  return Float32Array.from(out);
}

/** Each arrow is a shaft of `length` metres plus two barbs, as line pairs. */
export function arrowPositions(z: HeightArray, g: Grid, arrows: readonly FlowArrow[], length: number): Float32Array {
  const out: number[] = [];
  const head = length * 0.3;
  for (const a of arrows) {
    const h = heightAt(z, g, a.x, a.y);
    if (!Number.isFinite(h)) continue;
    const norm = Math.hypot(a.dx, a.dy);
    const ux = a.dx / norm, uy = a.dy / norm;
    const tx = a.x + ux * length, ty = a.y + uy * length;
    const y = h + LIFT_M;
    out.push(a.x, y, -a.y, tx, y, -ty);
    for (const side of [1, -1]) {
      const bx = tx - ux * head - side * uy * head * 0.6, by = ty - uy * head + side * ux * head * 0.6;
      out.push(tx, y, -ty, bx, y, -by);
    }
  }
  return Float32Array.from(out);
}

export function lineGeometry(positions: Float32Array): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  return geometry;
}
