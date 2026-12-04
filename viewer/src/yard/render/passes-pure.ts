// The pure half of the Make it real pass capture (M7 D17): the camera model, object codes and the readback
// split. No GPU here, so node tests give exact answers. The drawing half is `passes.ts` (lazy).
import type * as THREE from "three";
import * as copy from "../hud/copy.ts";
import { PassRefusal } from "../hud/make-it-real.ts";

/** The size the engine accepts (`make_real.SIZE`). */
export const PASS_SIZE = { w: 1024, h: 768 } as const;

const tidy = (n: number): number => Math.round(n * 1e9) / 1e9 + 0; // + 0 turns -0 into 0

/** Scene axes (x east, y up, z = -north) to the engine's local ENU. */
const enu = (v: { x: number; y: number; z: number }): [number, number, number] => [tidy(v.x), tidy(-v.z), tidy(v.y)];

export function engineCamera(cam: THREE.Camera): Record<string, unknown> {
  const p = cam as THREE.PerspectiveCamera;
  if (!p.isPerspectiveCamera) throw new PassRefusal(copy.makeRealNeedsPerspective);
  const e = p.matrixWorld.elements;
  const forward = { x: -e[8]!, y: -e[9]!, z: -e[10]! };
  const up = { x: e[4]!, y: e[5]!, z: e[6]! };
  const eye = { x: e[12]!, y: e[13]!, z: e[14]! };
  const target = { x: eye.x + forward.x, y: eye.y + forward.y, z: eye.z + forward.z };
  return {
    id: "yard:view", eye: enu(eye), target: enu(target), up: enu(up), near_m: p.near, far_m: p.far,
    width_px: PASS_SIZE.w, height_px: PASS_SIZE.h,
    projection: { type: "perspective", vertical_fov_deg: p.fov },
  };
}

export interface ObjectGroup { id: string; kind: string }
export interface ObjectCode extends ObjectGroup { code: number }

/** One code per object id, 1..n in id order. */
export function codesFor(groups: readonly ObjectGroup[]): ObjectCode[] {
  const byId = new Map<string, string>();
  for (const g of groups) byId.set(g.id, g.kind);
  return [...byId.keys()].sort().map((id, i) => ({ id, kind: byId.get(id)!, code: i + 1 }));
}

/**
 * Split RGBA float readback (R = axial depth in metres, G = object code) into the two passes, rows top-first.
 * `flipY` is true when the backend returns rows bottom-first (WebGL). All-zero ids mean nothing is in view.
 */
export function splitData(rgba: Float32Array, w: number, h: number, flipY: boolean): { depth: Float32Array; ids: Uint32Array } {
  const depth = new Float32Array(w * h);
  const ids = new Uint32Array(w * h);
  let any = false;
  for (let row = 0; row < h; row++) {
    const from = flipY ? h - 1 - row : row;
    for (let x = 0; x < w; x++) {
      const i = (from * w + x) * 4;
      const o = row * w + x;
      depth[o] = rgba[i]!;
      const code = Math.round(rgba[i + 1]!);
      ids[o] = code;
      if (code !== 0) any = true;
    }
  }
  if (!any) throw new PassRefusal(copy.makeRealNoObjectsInView);
  return { depth, ids };
}

export function toBase64(bytes: Uint8Array): string {
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}
