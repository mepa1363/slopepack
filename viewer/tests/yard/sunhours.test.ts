// Run with: node --test tests/yard/sunhours.test.ts. Sun-hours map (M4-10).
import test from "node:test";
import assert from "node:assert/strict";
import { getPosition } from "suncalc";
import {
  buildSurface, shadedAt, sunHours, sunInstants, sunFit, sunVector, unpackHours, SUN_STEP_MIN, type Crown, type SunGrid,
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
  const { low, high } = sunHours(g, buildSurface(g, []), LAT, LON, sunInstants(DAY0, DAY1), []);
  for (const h of [...low, ...high]) assert.ok(Math.abs(h - NOAA_DAY_H) <= 0.25, `${h} h vs ${NOAA_DAY_H} h`);
});

test("a cell just north of a 6 m wall at noon is shaded; south of it and far north are lit", () => {
  // cell 0.1 m; centres at y = 5.95 - 0.1 r; the wall ring covers the centres at y = 0.05 and 0.15
  const g = flat(100, 140, 0.1, -5, 6);
  const wall = { ring: [[-3, 0], [3, 0], [3, 0.2], [-3, 0.2]] as [number, number][], top: 6 };
  const surface = buildSurface(g, [wall]);
  const sun = sunVector(NOON, LAT, LON);
  assert.ok(sun.north < 0 && sun.up > 0); // the noon sun is in the south
  assert.equal(shadedAt(g, surface, 0.05, 0.55, 0, sun, []), "shaded");
  assert.equal(shadedAt(g, surface, 0.05, -0.45, 0, sun, []), "lit");
  // the shadow is 6 / tan(altitude) long, about 3.1 m: 4 m north is lit
  const shadow = 6 / Math.tan(Math.asin(sun.up));
  assert.ok(Math.abs(shadow - 3.14) < 0.1, String(shadow));
  assert.equal(shadedAt(g, surface, 0.05, 3.95, 0, sun, []), "lit");
  assert.equal(shadedAt(g, surface, 0.05, 2.95, 0, sun, []), "shaded");
});

test("a tree crown shades the cell north of it; the sun below the horizon gives no light", () => {
  const g = flat(40, 40, 0.5, -10, 10);
  const crown: Crown = { x: 0, y: 0, zc: 4, rh: 2, rv: 2 };
  const sun = sunVector(NOON, LAT, LON);
  const surface = buildSurface(g, []);
  assert.equal(shadedAt(g, surface, 0.25, 2.25, 0, sun, [crown]), "shaded");
  assert.equal(shadedAt(g, surface, 0.25, -2.75, 0, sun, [crown]), "lit");
  const night = sunHours(g, surface, LAT, LON, [Date.UTC(2026, 5, 21, 9, 0, 0)], []); // 03:00 local
  assert.equal(night.low[0], 0);
  assert.equal(night.high[0], 0);
});

test("ground that rises toward the sun at less than the sun's slope is lit all day", () => {
  // winter noon, Calgary: the sun is 15.5 degrees up, rise = 0.277; a plane rising 0.20 per m toward the south is lit
  const g = flat(20, 60, 0.5, -5, 15);
  // z falls with y (north): rises toward the south, i.e. toward the sun
  for (let r = 0; r < g.ny; r++) for (let c = 0; c < g.nx; c++) g.z[r * g.nx + c] = 0.2 * (r + 0.5) * 0.5;
  const sun = sunVector(Date.UTC(2026, 11, 21, 19, 15, 0), LAT, LON);
  assert.ok(sun.up / Math.hypot(sun.east, sun.north) > 0.25);
  const surface = buildSurface(g, []);
  assert.equal(shadedAt(g, surface, 0.25, 8, g.z[Math.floor((15 - 8) / 0.5) * g.nx + 10], sun, []), "lit");
});

test("a ray that leaves the raster below the highest surface is unknown, not lit; a data void too", () => {
  const g = flat(10, 10, 1, 0, 10);
  g.z[0] = 20; // a tall mound far in the corner makes the top high
  const sun = sunVector(NOON, LAT, LON);
  assert.equal(shadedAt(g, buildSurface(g, []), 5.5, 0.5, 0, sun, []), "unknown"); // 0.5 m from the south edge: leaves at once
  const h = sunHours(g, buildSurface(g, []), LAT, LON, sunInstants(DAY0, DAY1), []);
  const i = 5 * 10 + 5;
  assert.ok(h.high[i] > h.low[i]);
  g.z[55] = NaN;
  assert.ok(Number.isNaN(sunHours(g, buildSurface(g, []), LAT, LON, sunInstants(DAY0, DAY1), []).low[55]));
});

test("a cell under a roof has no sun-hours (NaN), and a house over missing terrain still shades", () => {
  const g = flat(40, 40, 0.5, -10, 10);
  g.z.fill(NaN, 20 * 40 + 20, 20 * 40 + 22);
  const house = { ring: [[-1, -1], [1, -1], [1, 1], [-1, 1]] as [number, number][], top: 6 };
  const s = buildSurface(g, [house]);
  assert.equal(s[20 * 40 + 20], 6);
  const h = sunHours(g, s, LAT, LON, sunInstants(DAY0, DAY1), []);
  assert.ok(Number.isNaN(h.low[21 * 40 + 21]));
  assert.ok(Number.isFinite(h.low[30 * 40 + 30]));
});

test("sun fit: pass only when the whole range suits; shade needs little sun; no hours is unknown, never pass", () => {
  assert.equal(sunFit(7, 7.5, "full").status, "pass");
  assert.equal(sunFit(4, 5, "full").status, "warning");
  assert.equal(sunFit(2, 7, "full").status, "unknown"); // the range straddles the need
  assert.equal(sunFit(4, 6, "part").status, "pass");
  assert.equal(sunFit(1, 2, "part").status, "warning");
  assert.equal(sunFit(1, 2, "shade").status, "pass");
  assert.equal(sunFit(12, 12, "shade").status, "warning");
  assert.equal(sunFit(null, null, "full").status, "unknown");
  assert.equal(sunFit(Number.NaN, 5, "full").status, "unknown");
});

test("the worker refuses input that would never finish", async () => {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const client = new KernelClient(ch.port2 as never);
  const g = flat(3, 3, 1, 0, 3);
  await assert.rejects(client.sunHours({ grid: g, houses: [], crowns: [], lat: LAT, lon: LON, startMs: DAY0, endMs: DAY1, stepMin: 0 }), /step/);
  await assert.rejects(client.sunHours({ grid: { ...g, cell: 0 }, houses: [], crowns: [], lat: LAT, lon: LON, startMs: DAY0, endMs: DAY1 }), /cell/);
  await assert.rejects(client.sunHours({ grid: { ...g, nx: 4 }, houses: [], crowns: [], lat: LAT, lon: LON, startMs: DAY0, endMs: DAY1 }), /nx \* ny/);
  ch.port1.close(); ch.port2.close();
});

test("the worker answers a sunhours request and never detaches the caller's terrain", async () => {
  const ch = new MessageChannel();
  bindKernel(ch.port1 as never);
  const client = new KernelClient(ch.port2 as never);
  const g = flat(3, 3, 1, 0, 3);
  const packed = await client.sunHours({ grid: g, houses: [], crowns: [], lat: LAT, lon: LON, startMs: DAY0, endMs: DAY1 });
  assert.equal(g.z.buffer.byteLength, 36, "the caller's height buffer is not detached (a copy is transferred)");
  const hours = unpackHours(packed as Float32Array);
  assert.equal(hours.low.length, 9);
  assert.ok(Math.abs(hours.low[4] - NOAA_DAY_H) <= 0.25);
  ch.port1.close(); ch.port2.close();
});

test("sunVector: the morning sun is in the east, the evening sun in the west", () => {
  assert.ok(sunVector(Date.UTC(2026, 5, 21, 14, 0, 0), LAT, LON).east > 0); // 08:00 local
  assert.ok(sunVector(Date.UTC(2026, 5, 22, 2, 0, 0), LAT, LON).east < 0); // 20:00 local
});

test("sunVector agrees with suncalc", () => {
  const p = getPosition(new Date(NOON), LAT, LON);
  assert.ok(Math.abs(Math.asin(sunVector(NOON, LAT, LON).up) * 180 / Math.PI - p.altitude) < 1e-9);
});
