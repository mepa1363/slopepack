// The Light verb's sun: one directional light with one shadow map, aimed from the TimeBar's reading
// (spec §8.4). Same light in both looks; the look never touches it (see controller.ts and the tests).
import * as THREE from "three";
import { LOW_SUN_DEG, aimLight, localToUtc, sunDirection, toThreeDirection } from "../../../render/sun.ts";
import type { SunPlace } from "./place.ts";

export interface SunReading {
  altitudeDeg: number;
  azimuthDeg: number;
  up: boolean;
  note: "" | "low" | "below";
  toward: THREE.Vector3;
}

const INTENSITY = 1.4;

export function readSun(place: SunPlace, isoDate: string, minutes: number): SunReading {
  const when = localToUtc(isoDate, Math.floor(minutes / 60), minutes % 60);
  const sun = sunDirection(when, place.latitude, place.longitude);
  const up = sun.altitudeDeg > 0;
  const note = !up ? "below" : sun.altitudeDeg < LOW_SUN_DEG ? "low" : "";
  return { altitudeDeg: sun.altitudeDeg, azimuthDeg: sun.azimuthDeg, up, note, toward: toThreeDirection(sun) };
}

export interface SunRig {
  readonly group: THREE.Group;
  readonly light: THREE.DirectionalLight;
  apply(reading: SunReading, box: THREE.Box3): void;
  /** Everything the shadow study depends on, for the look-independence test. */
  snapshot(): unknown;
}

export function createSunRig(mapSize: number): SunRig {
  const group = new THREE.Group();
  group.name = "yard-sun";
  const light = new THREE.DirectionalLight(0xffffff, INTENSITY);
  light.shadow.mapSize.set(mapSize, mapSize);
  group.add(light, light.target);
  return {
    group,
    light,
    apply(reading, box) {
      // Below the horizon the light is dark, never hidden: a visibility change would recompile the shaders.
      light.intensity = reading.up ? INTENSITY : 0;
      aimLight(light, box, reading.toward, light.shadow.mapSize.x);
    },
    snapshot: () => ({
      position: light.position.toArray(), target: light.target.position.toArray(), intensity: light.intensity,
      mapSize: light.shadow.mapSize.toArray(), bias: light.shadow.bias, normalBias: light.shadow.normalBias,
      castShadow: light.castShadow, camera: [light.shadow.camera.left, light.shadow.camera.right, light.shadow.camera.top, light.shadow.camera.bottom, light.shadow.camera.near, light.shadow.camera.far],
    }),
  };
}

/** The box the shadow frustum must hold: the layers' contents, 8 m of headroom, or a 40 m lot when empty. */
export function fitBox(root: THREE.Object3D): THREE.Box3 {
  const box = new THREE.Box3().setFromObject(root);
  if (box.isEmpty()) return new THREE.Box3(new THREE.Vector3(-20, 0, -20), new THREE.Vector3(20, 10, 20));
  box.max.y += 8;
  return box;
}
