// SURF-light: the TimeBar's choice reaches the app's one sun (`ctx.ground.setSun`), and the panel's reading
// follows what the sun returns. The suncalc/NOAA agreement itself is tested in sun.test.ts.
import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { Sync, type Clock, type ServerDesign, type Transport } from "../../src/yard/engine/sync.ts";
import { emptyDoc } from "../../src/yard/doc/document.ts";
import { createStore } from "../../src/yard/app/store.ts";
import { createLightController } from "../../src/yard/app/surfaces/light/controller.ts";
import { localToUtc, sunDirection, type SunDirection } from "../../src/yard/render/sun.ts";

const clock: Clock = { setTimeout: () => 1, clearTimeout: () => {} };
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const transport = (): Transport => ({
  get: async (): Promise<ServerDesign> => ({ revision: 0, base: emptyDoc({ A: "Patio" }), log: [], cursor: 0 }),
  post: async (b) => ({ revision: 1, cursor: b.ops.length, engine_values: {} }),
});
const real = (iso: string, minutes: number): SunDirection =>
  sunDirection(localToUtc(iso, Math.floor(minutes / 60), minutes % 60), 51.0447, -114.0719);

async function make(setSun: (iso: string, m: number) => SunDirection | null) {
  const store = createStore(new Sync({ transport: transport(), storage, clock, key: "t" }), "medium");
  await store.load();
  let frames = 0;
  const c = createLightController({ host: { root: new THREE.Group(), invalidate: () => { frames++; }, setCameraEnabled() {} }, store, setSun });
  return { c, frames: () => frames };
}

test("the TimeBar's date and minutes are passed to setSun unchanged, and a frame is asked for", async () => {
  const seen: string[] = [];
  const { c, frames } = await make((iso, m) => { seen.push(`${iso}|${m}`); return real(iso, m); });
  const f = frames();
  c.setTime("2026-06-21", 13 * 60 + 30);
  assert.equal(seen.at(-1), "2026-06-21|810");
  assert.ok(frames() > f);
  const r = c.reading()!;
  assert.ok(r.up && r.note === "" && r.altitudeDeg > 61.5 && r.altitudeDeg < 63);
});

test("the reading is the sun's own altitude and azimuth, bit for bit", async () => {
  const { c } = await make(real);
  c.setTime("2026-09-21", 15 * 60);
  const want = real("2026-09-21", 15 * 60);
  assert.equal(c.reading()!.altitudeDeg, want.altitudeDeg);
  assert.equal(c.reading()!.azimuthDeg, want.azimuthDeg);
});

test("a winter dawn is below the horizon and a summer dawn is low", async () => {
  const { c } = await make(real);
  c.setTime("2026-12-21", 6 * 60);
  assert.deepEqual([c.reading()!.up, c.reading()!.note], [false, "below"]);
  c.setTime("2026-06-21", 6 * 60);
  assert.deepEqual([c.reading()!.up, c.reading()!.note], [true, "low"]);
});

test("a lot with no known place has no reading and says so", async () => {
  const { c } = await make(() => null);
  assert.equal(c.reading(), null);
  assert.equal(c.placeKnown(), false);
});
