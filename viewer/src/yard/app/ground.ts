// The ground a surface can point at (APP-03): a ray from the camera through the pointer to the
// terrain. Heights and positions are true data units: the render-only exaggeration is divided out
// (pickWorld). The terrain mirror is for picking; numbers still come from the full-resolution Terrain.
import { Raycaster, Vector2, type Camera, type Group } from "three";
import { toDataRay } from "../render/exaggeration.ts";
import type { GroundHit, GroundMirror } from "../interact/raycast.ts";

/** A ground point. `east`/`north` are projected EPSG:2955 metres (the document's coordinates); `x`/`y` are the same point in pack-local metres; `h` is metres above the pack origin height. */
export interface GroundPoint { east: number; north: number; x: number; y: number; h: number }

type V3 = { x: number; y: number; z: number };

export interface PickerOptions {
  mirror: GroundMirror;
  /** `pickGround` from interact/raycast.ts, passed in: that module holds the BVH library and must stay a lazy chunk. */
  pickGround: (mirror: GroundMirror, origin: V3, direction: V3) => GroundHit | null;
  world: Group;
  origin: { e: number; n: number };
  /** The camera in use now (the rig swaps between perspective and orthographic). */
  camera: () => Camera;
  /** The canvas box in client pixels. */
  rect: () => { left: number; top: number; width: number; height: number };
}

export function createPicker(o: PickerOptions): (e: { clientX: number; clientY: number }) => GroundPoint | null {
  const ray = new Raycaster();
  const ndc = new Vector2();
  return (e) => {
    const r = o.rect();
    if (r.width === 0 || r.height === 0) return null;
    ndc.set((2 * (e.clientX - r.left)) / r.width - 1, 1 - (2 * (e.clientY - r.top)) / r.height);
    ray.setFromCamera(ndc, o.camera());
    const data = toDataRay(o.world, ray.ray.origin, ray.ray.direction); // heights back to true data units
    const hit = o.pickGround(o.mirror, data.origin, data.direction);
    return hit ? { east: o.origin.e + hit.x, north: o.origin.n + hit.y, x: hit.x, y: hit.y, h: hit.h } : null;
  };
}
