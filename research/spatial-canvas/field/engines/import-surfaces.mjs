// Exercise the same rays on the actual SlopePack GLB terrain and the analytic breakline.
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Vector3, Raycaster } from "three";
const root = new URL("../../../calgary-fusion/scenes/", import.meta.url);
const cases = [
  {
    file: "controlled/explicit-step.glb",
    anchors: [
      [9.999, 10],
      [10.001, 10],
      [7, 8],
      [11, 8],
      [11, 11],
      [7, 11],
    ],
    wall: true,
  },
  {
    file: "controlled/grid-1.0m.glb",
    anchors: [
      [9.999, 10],
      [10.001, 10],
    ],
  },
  {
    file: "nose/01-terrain.glb",
    anchors: [
      [0, -3],
      [4, -3],
      [4, 0],
      [0, 0],
    ],
  },
];
const results = [];
for (const { file, anchors, wall } of cases) {
  const raw = readFileSync(new URL(file, root)),
    sha = createHash("sha256").update(raw).digest("hex");
  const gltf = await new GLTFLoader().parseAsync(
    raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength),
    "",
  );
  gltf.scene.updateMatrixWorld(true);
  const pick = (origin, dir) => {
    const hits = new Raycaster(
      new Vector3(...origin),
      new Vector3(...dir),
    ).intersectObject(gltf.scene, true);
    if (!hits.length) return null;
    const hit = hits[0],
      { x, y, z } = hit.point;
    return {
      enu: [x, -z, y],
      normal: [hit.face.normal.x, -hit.face.normal.z, hit.face.normal.y],
      face: hit.faceIndex,
      surface: hit.object.name,
      source: sha,
    };
  };
  const hits = anchors.map(([e, n]) => pick([e, 50, -n], [0, -1, 0]));
  if (hits.some((h) => !h)) throw Error("Missing terrain hit");
  const published = file.startsWith("nose/");
  const row = {
    file,
    sha256: sha,
    hits,
    miss: pick([999, 50, 999], [0, -1, 0]),
  };
  if (published) {
    const meta = JSON.parse(readFileSync(new URL("nose/manifest.json", root)));
    if (meta.full_scene_exports["01-terrain"].sha256 !== sha)
      throw Error("Unverified geometry");
    const level = Math.max(...hits.map((h) => h.enu[2])) + 0.3;
    row.proposal = {
      role: "proposed",
      review: "preview only",
      corners: anchors,
      topLocalM: level,
      topCGVD2013M: meta.origin.h + level,
      origin: meta.origin,
      sourceConfidence: "input agreement only",
      minimumClearanceAtCornersM: 0.3,
      interiorClearance: "not measured",
      parcelOwnership: "public park; illustrative edit",
    };
  } else {
    row.sampledRiseM = hits[1].enu[2] - hits[0].enu[2];
    row.expectedRiseM = 0.8 + 0.002 * 0.18;
    if (wall) row.wallHit = pick([8, 2.6, -10], [1, 0, 0]);
  }
  results.push(row);
}
writeFileSync(
  new URL("../../evidence/import-surfaces.json", import.meta.url),
  JSON.stringify(results, null, 2) + "\n",
);
