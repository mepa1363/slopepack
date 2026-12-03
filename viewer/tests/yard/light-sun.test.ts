// SURF-light: the TimeBar's reading drives one sun light. Exact answers against the NOAA fixture and
// the suncalc module the Studio already tests.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { localToUtc, sunDirection, toThreeDirection } from "../../src/yard/render/sun.ts";
import { TIERS } from "../../src/yard/render/tiers.ts";
import { createSunRig, fitBox, readSun } from "../../src/yard/app/surfaces/light/sun-rig.ts";
import { sunPlace } from "../../src/yard/app/surfaces/light/place.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/sun/calgary.json", import.meta.url), "utf8")) as {
  latitude: number; longitude: number;
  rows: { date: string; local_hour: number; apparent_altitude_deg: number; azimuth_deg: number }[];
};
const calgary = { latitude: fixture.latitude, longitude: fixture.longitude };

test("the TimeBar's 16:00 on the solstice gives exactly the suncalc direction in three.js axes", () => {
  const reading = readSun(calgary, "2026-06-21", 16 * 60);
  const direct = toThreeDirection(sunDirection(localToUtc("2026-06-21", 16, 0), calgary.latitude, calgary.longitude));
  assert.deepEqual(reading.toward.toArray(), direct.toArray());
  assert.equal(reading.up, true);
  assert.equal(reading.note, "");
});

test("the reading agrees with the NOAA row at 16:00 (apparent altitude 0.1 deg, azimuth 0.5 deg)", () => {
  const row = fixture.rows.find(r => r.date === "2026-06-21" && r.local_hour === 16)!;
  const reading = readSun(calgary, "2026-06-21", 16 * 60);
  assert.ok(Math.abs(reading.altitudeDeg - row.apparent_altitude_deg) <= 0.1);
  assert.ok(Math.abs(reading.azimuthDeg - row.azimuth_deg) <= 0.5);
});

test("a winter morning is below the horizon: note 'below', and the rig lights nothing", () => {
  const reading = readSun(calgary, "2026-12-21", 6 * 60);
  assert.equal(reading.up, false);
  assert.equal(reading.note, "below");
  const rig = createSunRig(TIERS.medium.shadowMap);
  rig.apply(reading, new THREE.Box3(new THREE.Vector3(-10, 0, -10), new THREE.Vector3(10, 5, 10)));
  assert.equal(rig.light.intensity, 0);
  assert.equal(rig.light.visible, true); // never toggled: that would change the shader and compile again
});

test("a low sun carries the low note", () => {
  assert.equal(readSun(calgary, "2026-06-21", 6 * 60).note, "low");
});

test("apply points the light along the sun and sizes the shadow map by tier", () => {
  const box = new THREE.Box3(new THREE.Vector3(-20, 0, -20), new THREE.Vector3(20, 6, 20));
  for (const tier of ["low", "medium"] as const) {
    const rig = createSunRig(TIERS[tier].shadowMap);
    const reading = readSun(calgary, "2026-09-21", 13 * 60);
    rig.apply(reading, box);
    const along = rig.light.position.clone().sub(rig.light.target.position).normalize();
    assert.ok(along.distanceTo(reading.toward) < 1e-9);
    assert.equal(rig.light.shadow.mapSize.x, TIERS[tier].shadowMap);
    assert.equal(rig.light.castShadow, true);
    assert.ok(rig.light.intensity > 0);
  }
});

test("fitBox covers the layer plus headroom, and falls back when the scene is empty", () => {
  const root = new THREE.Group();
  const empty = fitBox(root);
  assert.deepEqual([empty.min.x, empty.max.x, empty.min.y, empty.max.y], [-20, 20, 0, 10]);
  const m = new THREE.Mesh(new THREE.BoxGeometry(4, 2, 4));
  m.position.set(10, 1, 0);
  root.add(m);
  const box = fitBox(root);
  assert.equal(box.min.x, 8);
  assert.equal(box.max.x, 12);
  assert.equal(box.max.y, 2 + 8);
});

test("the sun's place comes only from EPSG:2955 coordinates", () => {
  const ok = sunPlace({ crs: "EPSG:2955", e: 700000, n: 5660000 });
  assert.ok("latitude" in ok && Math.abs(ok.latitude - 51.1) < 0.5 && Math.abs(ok.longitude + 114) < 1.5);
  const bad = sunPlace({ crs: "EPSG:4326", e: -114, n: 51 });
  assert.ok("reason" in bad);
  assert.ok(!("latitude" in bad));
});
