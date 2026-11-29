// Isolated CPU picking experiment, identical triangle data and deterministic rays.
import * as T from "three";
import { MeshBVH, acceleratedRaycast } from "three-mesh-bvh";
import { writeFileSync } from "node:fs";
import { cpus } from "node:os";
const output = {
  date: new Date().toISOString(),
  cpu: cpus()[0].model,
  runtime: process.version,
  cases: [],
};
for (const n of [48, 128, 256]) {
  const geo = new T.PlaneGeometry(24, 20, n, n);
  geo.rotateX(-Math.PI / 2);
  const a = geo.getAttribute("position");
  for (let i = 0; i < a.count; i++) a.setY(i, a.getX(i) * 0.12);
  const mesh = new T.Mesh(geo, new T.MeshBasicMaterial({ side: T.DoubleSide }));
  let seed = 19;
  const random = () =>
    (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const rays = Array.from(
    { length: 128 },
    () =>
      new T.Raycaster(
        new T.Vector3(random() * 23 - 11.5, 15, random() * 19 - 9.5),
        new T.Vector3(0, -1, 0),
      ),
  );
  function measure() {
    const times = [],
      positions = [];
    for (const ray of rays) {
      const t = performance.now();
      const hit = ray.intersectObject(mesh)[0];
      times.push(performance.now() - t);
      positions.push(hit.point);
    }
    times.sort((a, b) => a - b);
    return { p95_ms: times[Math.ceil(0.95 * times.length) - 1], positions };
  }
  measure();
  const native = measure();
  const t = performance.now();
  geo.boundsTree = new MeshBVH(geo);
  const build = performance.now() - t;
  mesh.raycast = acceleratedRaycast;
  for (const ray of rays) ray.firstHitOnly = true;
  measure();
  const bvh = measure();
  output.cases.push({
    triangles: 2 * n * n,
    rays: rays.length,
    native_p95_ms: native.p95_ms,
    bvh_build_ms: build,
    bvh_pick_p95_ms: bvh.p95_ms,
    max_hit_drift_m: Math.max(
      ...bvh.positions.map((p, i) => p.distanceTo(native.positions[i])),
    ),
  });
}
writeFileSync(
  new URL("./evidence/picking.json", import.meta.url),
  JSON.stringify(output, null, 2) + "\n",
);
