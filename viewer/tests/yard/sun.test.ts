// M2-05: suncalc + ENU conversion against the NOAA reference fixture (tests/fixtures/yard/sun/calgary.json,
// written by `python -m slopepack.sun`), the time-zone rule, and the shadow frustum fit.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as THREE from "three";
import { SUN_SIGMA_DEG, fitShadowFrustum, localToUtc, studySlots, sunDirection, toThreeDirection } from "../../src/yard/render/sun.ts";

const fixture = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/sun/calgary.json", import.meta.url), "utf8")) as {
  latitude: number; longitude: number;
  rows: { date: string; local_hour: number; utc: string; altitude_deg: number; apparent_altitude_deg: number; azimuth_deg: number }[];
};

// Same quantity on both sides: suncalc 2.x reports the apparent (refracted) altitude, so it is compared with the
// NOAA reference's apparent altitude. Measured agreement while the sun is above the horizon: altitude 0.0044
// degrees, azimuth 0.0077. Below the horizon the two refraction formulas differ by up to 0.48 degrees; nothing
// is drawn there (the time bar says the sun is down), so those rows are not compared.
test("suncalc agrees with the NOAA reference (apparent altitude, azimuth from north) while the sun is up", () => {
  let worstAlt = 0, worstAz = 0, rows = 0;
  for (const row of fixture.rows.filter(r => r.altitude_deg >= 0)) {
    const sun = sunDirection(new Date(row.utc), fixture.latitude, fixture.longitude);
    worstAlt = Math.max(worstAlt, Math.abs(sun.altitudeDeg - row.apparent_altitude_deg));
    worstAz = Math.max(worstAz, Math.abs(((sun.azimuthDeg - row.azimuth_deg + 540) % 360) - 180));
    rows++;
  }
  assert.ok(rows > 30, `rows ${rows}`);
  assert.ok(worstAlt <= 0.01, `altitude ${worstAlt}`);
  assert.ok(worstAz <= 0.02, `azimuth ${worstAz}`);
  assert.ok(0.01 < SUN_SIGMA_DEG, "the stated sigma is the upstream validation figure, not the NOAA agreement");
});

test("the solstice rows (the plan's condition) are within 0.1 degrees of NOAA (apparent) in altitude and 0.5 in azimuth", () => {
  for (const row of fixture.rows.filter(r => r.date === "2026-06-21")) {
    const sun = sunDirection(new Date(row.utc), fixture.latitude, fixture.longitude);
    assert.ok(Math.abs(sun.altitudeDeg - row.apparent_altitude_deg) <= 0.1, `${row.local_hour} h altitude`);
    assert.ok(Math.abs(sun.azimuthDeg - row.azimuth_deg) <= 0.5, `${row.local_hour} h azimuth`);
  }
});

test("at solar noon on 2026-06-21 the sun is south: azimuth 180 +- 0.5, altitude 62.4, ENU north < 0 and up > 0", () => {
  const noon = new Date("2026-06-21T19:38:11Z");
  const sun = sunDirection(noon, fixture.latitude, fixture.longitude);
  assert.ok(Math.abs(sun.azimuthDeg - 180) <= 0.5, String(sun.azimuthDeg));
  assert.ok(Math.abs(sun.altitudeDeg - 62.4) <= 0.1, String(sun.altitudeDeg));
  assert.ok(sun.north < 0 && sun.up > 0);
  assert.ok(Math.abs(sun.east) < 0.01);
});

test("at 18:00 Calgary time the azimuth is in (225, 315)", () => {
  const when = localToUtc("2026-06-21", 18, 0);
  assert.equal(when.toISOString(), "2026-06-22T00:00:00.000Z"); // MDT is UTC-6
  const sun = sunDirection(when, fixture.latitude, fixture.longitude);
  assert.ok(sun.azimuthDeg > 225 && sun.azimuthDeg < 315, String(sun.azimuthDeg));
});

test("local time is America/Edmonton, never the device zone, whatever tzdata says about winter", () => {
  // Alberta stopped changing clocks in 2026 (tzdata 2026c: permanent UTC-6), so December is -6 on
  // current tzdata and -7 on older. Check the round trip through the zone, not a fixed offset.
  const shown = (d: Date): string =>
    new Intl.DateTimeFormat("en-CA", { timeZone: "America/Edmonton", hourCycle: "h23", hour: "2-digit", minute: "2-digit" }).format(d);
  assert.equal(shown(localToUtc("2026-12-21", 12, 0)), "12:00");
  assert.equal(shown(localToUtc("2026-09-21", 12, 30)), "12:30");
  assert.equal(localToUtc("2026-09-21", 12, 30).toISOString(), "2026-09-21T18:30:00.000Z"); // -6 either way
});

test("three.js axes: x east, y up, z = -north", () => {
  const sun = sunDirection(new Date("2026-06-21T19:38:11Z"), fixture.latitude, fixture.longitude);
  const v = toThreeDirection(sun);
  assert.ok(v.z > 0, "a south sun is toward +z (north is -z)");
  assert.ok(v.y > 0);
  assert.ok(Math.abs(v.length() - 1) < 1e-12);
});

test("the study slots run 06:00 to 21:00 in 30-minute steps on three dates", () => {
  const slots = studySlots();
  assert.deepEqual(slots.dates, ["2026-06-21", "2026-09-21", "2026-12-21"]);
  assert.equal(slots.times[0], "06:00");
  assert.equal(slots.times[slots.times.length - 1], "21:00");
  assert.equal(slots.times.length, 31);
});

test("the fitted shadow frustum contains all 8 corners of the parcel box, tight on the light's axes", () => {
  const box = new THREE.Box3(new THREE.Vector3(-10, -2, -30), new THREE.Vector3(20, 6, 0));
  const direction = new THREE.Vector3(0.3, 0.8, 0.5).normalize();
  const f = fitShadowFrustum(box, direction);
  const camera = new THREE.OrthographicCamera(f.left, f.right, f.top, f.bottom, f.near, f.far);
  camera.position.copy(f.position);
  camera.lookAt(f.target);
  camera.updateMatrixWorld();
  const view = camera.matrixWorldInverse;
  for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) {
    const p = new THREE.Vector3(x, y, z).applyMatrix4(view);
    assert.ok(p.x >= f.left - 1e-9 && p.x <= f.right + 1e-9, "x");
    assert.ok(p.y >= f.bottom - 1e-9 && p.y <= f.top + 1e-9, "y");
    assert.ok(-p.z >= f.near - 1e-9 && -p.z <= f.far + 1e-9, "depth");
  }
  // tight: the frustum is not larger than the box's own diagonal on any axis
  const diagonal = box.min.distanceTo(box.max);
  assert.ok(f.right - f.left <= diagonal && f.top - f.bottom <= diagonal && f.far - f.near <= diagonal);
});

// An independent truth set: JPL Horizons topocentric apparent (refracted) positions, from upstream suncalc's
// test/fixtures.json (BSD-2, subset and notice in tests/fixtures/yard/sun/). Five locations from 4.6 to 59.3
// degrees latitude (Kyiv, Stockholm, Istanbul, Bogota, Buenos Aires), the two equinoxes, both solstices and
// perihelion, at 00/06/12/18 UTC. Measured: altitude 0.048, azimuth 0.011 degrees while the sun is up;
// ceilings sit just above. Below the horizon refraction models differ more (0.17), and nothing is drawn there.
const jpl = JSON.parse(readFileSync(new URL("../../../tests/fixtures/yard/sun/jpl-subset.json", import.meta.url), "utf8")) as {
  locations: { name: string; lat: number; lng: number }[];
  sun: Record<string, Record<string, { azimuth: number; altitude: number }>>;
};

test("suncalc 2.x against JPL Horizons: per-field error ceilings just above what is achieved", () => {
  let up = 0, worstAlt = 0, worstAz = 0, worstBelow = 0;
  for (const place of jpl.locations) {
    for (const [time, truth] of Object.entries(jpl.sun[place.name])) {
      const sun = sunDirection(new Date(time), place.lat, place.lng);
      const dAlt = Math.abs(sun.altitudeDeg - truth.altitude);
      const dAz = Math.abs(((sun.azimuthDeg - truth.azimuth + 540) % 360) - 180);
      if (truth.altitude >= 0) { up++; worstAlt = Math.max(worstAlt, dAlt); worstAz = Math.max(worstAz, dAz); }
      else worstBelow = Math.max(worstBelow, dAlt);
    }
  }
  assert.ok(up >= 40, `rows with the sun up: ${up}`);
  assert.ok(worstAlt <= 0.06, `altitude ${worstAlt}`);
  assert.ok(worstAz <= 0.015, `azimuth ${worstAz}`);
  assert.ok(worstBelow <= 0.2, `below the horizon ${worstBelow}`);
  assert.ok(worstAlt < SUN_SIGMA_DEG && worstAz < SUN_SIGMA_DEG, "the stated sigma covers the measured error");
});

test("one named JPL row: Kyiv, June solstice, 12:00 UTC, altitude within 0.1 and azimuth within 0.05 degrees", () => {
  const kyiv = jpl.locations.find(l => l.name === "Kyiv")!;
  const truth = jpl.sun.Kyiv["2026-06-21T12:00:00Z"];
  const sun = sunDirection(new Date("2026-06-21T12:00:00Z"), kyiv.lat, kyiv.lng);
  assert.ok(Math.abs(sun.altitudeDeg - truth.altitude) <= 0.1);
  assert.ok(Math.abs(sun.azimuthDeg - truth.azimuth) <= 0.05);
});
