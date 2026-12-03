// Sun for the yard (spec §8.4, M2-05): suncalc 2.x's position, converted to an east/north/up direction and
// to three.js axes (x east, y up, z = -north), plus the Edmonton clock, the study dates and the
// parcel-fitted orthographic shadow frustum. suncalc 2.x reports degrees, azimuth clockwise from NORTH
// (what src/slopepack/sun.py, the NOAA reference, uses) and the APPARENT altitude (refraction included);
// the NOAA side compares on `apparent_altitude`. suncalc is small; it loads with the first frame.
import * as THREE from "three";
import { getPosition } from "suncalc";

export const YARD_TIME_ZONE = "America/Edmonton";

/**
 * Stated uncertainty of the sun direction, degrees. Upstream validates suncalc 2.x against JPL Horizons at about
 * 0.08 degrees typical (gates 0.25 altitude, 0.05 azimuth). Here it agrees with the NOAA reference
 * (src/slopepack/sun.py) to 0.005 degrees in altitude and 0.008 in azimuth while the sun is above the
 * horizon, so this value is the upstream figure, not a disagreement between the two.
 * (suncalc 1.9.0, geometric, was up to 0.21 degrees off at the September equinox.)
 */
export const SUN_SIGMA_DEG = 0.1;
/** Below this apparent altitude the time bar says shadow lengths are less certain (a small error stretches a long shadow). */
export const LOW_SUN_DEG = 10;

export interface SunDirection {
  altitudeDeg: number;
  /** Degrees clockwise from true north. */
  azimuthDeg: number;
  east: number;
  north: number;
  up: number;
}

export function sunDirection(when: Date, latitude: number, longitude: number): SunDirection {
  // suncalc 2.x: degrees, azimuth clockwise from north, apparent (refraction-corrected) altitude.
  const { altitude, azimuth } = getPosition(when, latitude, longitude);
  const alt = (altitude * Math.PI) / 180, az = (azimuth * Math.PI) / 180;
  return {
    altitudeDeg: altitude,
    azimuthDeg: ((azimuth % 360) + 360) % 360,
    east: Math.sin(az) * Math.cos(alt),
    north: Math.cos(az) * Math.cos(alt),
    up: Math.sin(alt),
  };
}

/** Direction toward the sun in three.js axes (x east, y up, z = -north). */
export function toThreeDirection(sun: Pick<SunDirection, "east" | "north" | "up">): THREE.Vector3 {
  return new THREE.Vector3(sun.east, sun.up, -sun.north).normalize();
}

/** The UTC instant of a wall-clock time in America/Edmonton, whatever the device's own zone is. */
export function localToUtc(isoDate: string, hour: number, minute: number): Date {
  const [year, month, day] = isoDate.split("-").map(Number) as [number, number, number];
  const asIfUtc = Date.UTC(year, month - 1, day, hour, minute);
  const formatter = new Intl.DateTimeFormat("en-CA", {
    timeZone: YARD_TIME_ZONE, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
  const offsetAt = (instant: number): number => {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(instant)).map(p => [p.type, p.value]));
    const shown = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute));
    return shown - instant; // local minus UTC, in ms
  };
  // Two passes settle the offset across a daylight-saving change.
  let instant = asIfUtc - offsetAt(asIfUtc);
  instant = asIfUtc - offsetAt(instant);
  return new Date(instant);
}

export const STUDY_DATES = ["2026-06-21", "2026-09-21", "2026-12-21"] as const;

/** The time ribbon's choices (UI guide §5.10): three study dates, 06:00 to 21:00 in 30-minute steps. */
export function studySlots(): { dates: readonly string[]; times: string[] } {
  const times: string[] = [];
  for (let minutes = 6 * 60; minutes <= 21 * 60; minutes += 30) {
    times.push(`${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`);
  }
  return { dates: STUDY_DATES, times };
}

export interface ShadowFrustum {
  position: THREE.Vector3;
  target: THREE.Vector3;
  left: number; right: number; top: number; bottom: number; near: number; far: number;
}

/** An orthographic frustum along the light that just contains the box (the parcel and what stands on it). */
export function fitShadowFrustum(box: THREE.Box3, towardSun: THREE.Vector3): ShadowFrustum {
  const centre = box.getCenter(new THREE.Vector3());
  const direction = towardSun.clone().normalize();
  const reach = box.min.distanceTo(box.max); // far enough that the whole box is in front of the light
  const position = centre.clone().addScaledVector(direction, reach);
  const probe = new THREE.OrthographicCamera();
  probe.position.copy(position);
  probe.up.set(Math.abs(direction.y) > 0.99 ? 1 : 0, Math.abs(direction.y) > 0.99 ? 0 : 1, 0);
  probe.lookAt(centre);
  probe.updateMatrixWorld();
  const view = probe.matrixWorldInverse;
  let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity, near = Infinity, far = -Infinity;
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
    const p = new THREE.Vector3(x, y, z).applyMatrix4(view);
    left = Math.min(left, p.x); right = Math.max(right, p.x);
    bottom = Math.min(bottom, p.y); top = Math.max(top, p.y);
    near = Math.min(near, -p.z); far = Math.max(far, -p.z);
  }
  return { position, target: centre, left, right, top, bottom, near, far };
}

/**
 * Point a directional light at the box from the sun and fit its shadow camera to the box (spec §8.4: one
 * light, one shadow map, orthographic frustum fitted to the parcel). `box` must hold the parcel and
 * everything that stands on it; `mapSize` comes from the tier.
 */
export function aimLight(light: THREE.DirectionalLight, box: THREE.Box3, towardSun: THREE.Vector3, mapSize: number): ShadowFrustum {
  const f = fitShadowFrustum(box, towardSun);
  light.position.copy(f.position);
  light.target.position.copy(f.target);
  light.target.updateMatrixWorld();
  const camera = light.shadow.camera;
  camera.left = f.left; camera.right = f.right; camera.top = f.top; camera.bottom = f.bottom;
  camera.near = Math.max(0.01, f.near - 0.5); camera.far = f.far + 0.5;
  camera.updateProjectionMatrix();
  light.shadow.mapSize.set(mapSize, mapSize);
  // Bias scaled to one shadow texel (frustum width over map size): walls and roofs both cast and receive.
  const texel = (f.right - f.left) / mapSize;
  light.shadow.bias = -0.0005;
  light.shadow.normalBias = 1.5 * texel;
  light.castShadow = true;
  return f;
}
