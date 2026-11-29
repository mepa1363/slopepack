import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
const parent = new URL("../spatial-canvas/fixtures.json", import.meta.url);
const control = JSON.parse(readFileSync(parent));
const output = new URL("./benchmark.json", import.meta.url);
const canonical = (v) =>
  Array.isArray(v)
    ? v.map(canonical)
    : v !== null && typeof v === "object"
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, canonical(v[k])]),
        )
      : v;
const hash = (v) =>
  createHash("sha256")
    .update(JSON.stringify(canonical(v)))
    .digest("hex");
const sites = {};
for (const [name, slope] of Object.entries(control.slope_dz_de)) {
  const id = "yard-" + name + "-v1";
  const site = {
    id,
    slope,
    bounds: control.bounds_m,
    frame: control.frame,
    units: "m",
    provenance: {
      source: "Original analytical controls",
      sourceDate: control.date,
      license: "CC0-1.0",
      confidence: "synthetic",
    },
    house: control.house,
    existing: ["terrain", "house"],
    contextWall: {
      id: "wall-study",
      line: [
        [-8, -6],
        [-4, -6],
      ],
      heightM: 0.6,
    },
    vegetation: [
      { id: "tree-a", east: 8, north: 5, heightM: 4.5 },
      { id: "tree-b", east: -9, north: -3, heightM: 3.8 },
      { id: "tree-c", east: 5, north: 7, heightM: 3.2 },
    ],
  };
  const obj = (kind, points, material, label) => ({
    id: label,
    kind,
    points,
    material,
    width: 0.8,
    level:
      kind === "deck"
        ? Math.max(control.deck.top_local_m, 4 * slope + 0.3)
        : null,
    locked: false,
    source: "sketch",
    strokeId: null,
    anchor: {
      surface: "terrain",
      version: id,
      frame: "ENU",
      reference:
        kind === "deck"
          ? "level relative to fixture datum"
          : "sample local ground",
    },
  });
  const revision = {
    schema: 1,
    baselineId: id,
    id: "benchmark-v1",
    objects: [
      obj("deck", control.deck.footprint, "cedar", "deck-1"),
      obj("path", control.path.centreline, "gravel", "path-1"),
      obj(
        "area",
        [
          [-7, -4],
          [-4, -4],
          [-4, -2],
          [-7, -2],
        ],
        "stone",
        "patio-1",
      ),
      obj("furniture", [[6, 1]], "cedar", "bench-1"),
    ],
  };
  const views = { plan: control.cameras.top, orbit: control.cameras.oblique };
  for (const [key, e, n] of [
    ["eye-se", 9, -9],
    ["eye-sw", -10, -8],
    ["eye-nw", -2, 9],
    ["eye-ne", 10, 8],
  ])
    views[key] = {
      eye: [e, n, e * slope + 1.65],
      target: [1, -1, Math.max(0.8, slope + 0.7)],
      up: [0, 0, 1],
    };
  const cameras = Object.entries(views).map(([id, pose]) => ({
    id,
    ...pose,
    fovY: 48,
    near: 0.08,
    far: 150,
  }));
  sites[name] = {
    site,
    revision,
    cameras,
    siteHash: hash(site),
    revisionHash: hash(revision),
  };
}
const benchmark = {
  schema: 1,
  lighting: {
    instant: "2026-06-21T12:00:00-06:00",
    timezone: "America/Edmonton",
  },
  sites,
};
const bytes = JSON.stringify(benchmark, null, 2) + "\n";
if (process.argv.includes("--check")) {
  if (readFileSync(output, "utf8") !== bytes) throw Error("Fixture drift");
} else writeFileSync(output, bytes);
