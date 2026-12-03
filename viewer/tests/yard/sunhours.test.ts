// Run with: node --test tests/yard/sunhours.test.ts. Sun-hours map (M4-10).
import test from "node:test";
import assert from "node:assert/strict";
import { getPosition } from "suncalc";
import {
  buildSurface, shadedAt, sunHours, sunInstants, sunFit, sunVector, SUN_STEP_MIN, type Crown, type SunGrid,
} from "../../src/yard/kernel/sunhours.ts";
import { KernelClient } from "../../src/yard/kernel/client.ts";
import { bindKernel } from "../../src/yard/kernel/handler.ts";

const LAT = 51.0447, LON = -114.0719;
const DAY0 = Date.UTC(2026, 5, 21, 6, 0, 0); // local midnight, MDT = UTC-6
const DAY1 = DAY0 + 24 * 3600e3;
const NOON = Date.UTC(2026, 5, 21, 19, 38, 10); // solar noon, src/slopepack/sun.py solar_noon_utc
// NOAA day length for Calgary 2026-06-21 from src/slopepack/sun.py: sunrise to sunset at a geometric
// altitude of -0.833 degrees is 993 minutes = 16.55 h (minute resolution).
const NOAA_DAY_H = 16.55;

const flat = (nx: number, ny: number, cell: number, x0: number, yTop: number): SunGrid =>
  ({ nx, ny, cell, x0, yTop, z: new Float32Array(nx * ny) });

test("15-minute instants are step midpoints", () => {
  const t = sunInstants(DAY0, DAY1);
  assert.equal(SUN_STEP_MIN, 15);
  assert.equal(t.length, 96);
  assert.equal(t[0], DAY0 + 7.5 * 60e3);
});

test("a flat open site on 2026-06-21 in Calgary gets the NOAA day length within 15 minutes", () => {
  const g = flat(3, 3, 1, 0, 3);
  const hours = sunHours(g, buildSurface(g, []), LAT, LON, sunInstants(DAY0, DAY1), []);
  for (const h of hours) assert.ok(Math.abs(h - NOAA_DAY_H) <= 0.25, `${h} h vs ${NOAA_DAY_H} h`);
});

test("a cell just north of a 6 m wall at noon is shaded; south of it and far north are lit", () => {
  // cell 0.1 m; centres at y = 5.95 - 0.1 r; the wall ring covers the centres at y = 0.05 and 0.15
  const g = flat(100, 80, 0.1, -5, 6);
  const wall = { ring: [[-3, 0], [3, 0], [3, 0.2], [-3, 0.2]] as [number, number][], top: 6 };
  const surface = buildSurface(g, [wall]);
  const sun = sunVector(NOON, LAT, LON);
  assert.ok(sun.north < 0 && sun.up > 0); // the noon sun is in the south
  assert.equal(shadedAt(g, surface, 0.05, 0.55, 0, sun, []), true);
  assert.equal(shadedAt(g, surface, 0.05, -0.45, 0, sun, []), false);
  // the shadow is 6 / tan(altitude) long, about 3.1 m: 4 m north is lit
  const shadow = 6 / Math.tan(Math.asin(sun.up));
  assert.ok(Math.abs(shadow - 3.14) < 0.1, String(shadow));
  assert.equal(shadedAt(g, surface, 0.05, 3.95, 0, sun, []), false);
  assert.equal(shadedAt(g, surface, 0.05, 2.95, 0, sun, []), true);
});

test("a tree crown shades the cell north of it; the sun below the horizon gives no light", () => {
  const g = flat(40, 40, 0.5, -10, 10);
  const crown: Crown = { x: 0, y: 0, zc: 4, rh: 2, rv: 2 };
  const sun = sunVector(NOON, LAT, LON);
  const surface = buildSurface(g, []);
  assert.equal(shadedAt(g, surface, 0.25, 2.25, 0, sun, [crown]), true);
  assert.equal(shadedAt(g, surface, 0.25, -2.75, 0, sun, [crown]), false);
  const night = sunHours(g, surface, LAT, LON, [Date.UTC(2026, 5, 21, 9, 0, 0)], []); // 03:00 local
  assert.equal(night[0], 0);
});

test("sun fit: full, part and shade needs against hours; no hours is unknown, never pass", () => {
  assert.equal(sunFit(7, "full").status, "pass");
  assert.equal(sunFit(4, "full").status, "warning");
  assert.equal(sunFit(4, "part").status, "pass");
  assert.equal(sunFit(1, "part").status, "warning");
  assert.equal(sunFit(1, "shade").status, "pass");
  assert.equal(sunFit(null, "full").status, "unknown");
  assert.equal(sunFit(Number.NaN, "full").status, "unknown");
});

test("the worker answers a sunhours request and takes the height buffer by transfer", async () => {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const client = new KernelClient(ch.port2 as never);
  const g = flat(3, 3, 1, 0, 3);
  const hours = await client.sunHours({ grid: g, houses: [], crowns: [], lat: LAT, lon: LON, startMs: DAY0, endMs: DAY1 });
  assert.equal(g.z.buffer.byteLength, 0, "the height buffer was transferred");
  assert.equal(hours.length, 9);
  assert.ok(Math.abs(hours[4] - NOAA_DAY_H) <= 0.25);
  ch.port1.close(); ch.port2.close();
});

test("sunVector agrees with suncalc", () => {
  const p = getPosition(new Date(NOON), LAT, LON);
  assert.ok(Math.abs(Math.asin(sunVector(NOON, LAT, LON).up) * 180 / Math.PI - p.altitude) < 1e-9);
});
