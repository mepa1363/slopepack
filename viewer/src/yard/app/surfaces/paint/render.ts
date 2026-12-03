// The Paint surface's drawing code: the terrain splat blend, near-field grass and the shared wind.
// Imported dynamically by layer.ts, so three/tsl, splat and grass stay out of the first load.
import * as THREE from "three";
import { decode, PaintRefused } from "../../../doc/paint.ts";
import type { Doc } from "../../../doc/document.ts";
import { applySplat } from "../../../render/splat.ts";
import { createGrass } from "../../../render/grass.ts";
import { placeBlades } from "../../../render/grass-place.ts";
import { paintWindow } from "../../../render/paint-texture.ts";
import { TIERS, grassRadiusM, type Tier } from "../../../render/tiers.ts";
import { heightAt } from "../../../interact/measure.ts";
import type { SceneHost } from "../../surface.ts";
import type { PaintGround } from "./ground.ts";

/** A painted area wider than this many cells a side is refused on a phone (PaintRefused), not cropped. */
const PHONE_MAX_SIDE = 1024;
const LAPTOP_MAX_SIDE = 4096;

export interface PaintDraw { dispose(): void; message: string | null }

/** Draw the doc's paint on the ground; the previous draw must be disposed first. Paint never moves a height. */
export function drawPaint(doc: Doc, ground: PaintGround, host: SceneHost, tier: Tier, phone: boolean): PaintDraw {
  const paint = doc.paint as unknown as Parameters<typeof paintWindow>[0];
  let win: ReturnType<typeof paintWindow>;
  try {
    win = paintWindow(paint, ground.origin.e, ground.origin.n, phone ? PHONE_MAX_SIDE : LAPTOP_MAX_SIDE);
  } catch (error) {
    if (!(error instanceof PaintRefused)) throw error;
    return { dispose() {}, message: error.message };
  }
  const splat = applySplat(ground.gpuTerrain, win);
  const group = new THREE.Group();
  group.name = "yard-paint-grass";
  host.root.add(group);
  let grass: ReturnType<typeof createGrass> | null = null;
  if (paint) {
    const cells = decode(paint.runs);
    const lawn = (i: number, j: number): boolean => cells.get(`${i},${j}`) === 0; // class 0 is lawn
    if (paint.classes.includes("lawn")) {
      const cap = TIERS[tier].grassBlades;
      // The disk is placed under the camera for now; the app core does not publish the orbit target yet.
      const cam = ground.camera.position;
      const centreE = ground.origin.e + cam.x, centreN = ground.origin.n - cam.z;
      const set = placeBlades({
        lawnAt: lawn, centreE, centreN, radiusM: grassRadiusM(phone), cap,
        originE: ground.origin.e, originN: ground.origin.n,
        groundAt: (e, n) => { const s = heightAt(ground.terrain, e, n); return typeof s === "string" ? NaN : s.h; },
      });
      grass = createGrass(cap);
      grass.set(set);
      group.add(grass.mesh);
    }
  }
  host.invalidate();
  return {
    message: null,
    dispose() {
      splat.dispose();
      grass?.dispose();
      host.root.remove(group);
      host.invalidate();
    },
  };
}
