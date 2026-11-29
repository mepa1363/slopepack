import * as THREE from "three";

// Local control experiment for the synthetic east-facing wall only. UV is the
// atlas coordinate of the observed pixel. Sky, vegetation, and strokes never
// participate in correspondence or collision.
export function verifyFacade(art, data, offsetU = 0) {
  const source = art.geometryRoots[0];
  const terrain = source.children.find((n) => n.userData.surface === "terrain");
  const home = source.children.find((n) => n.userData.surface === "house");
  const bottom = -10 * data.site.slope,
    top = data.site.house.roof_local_m;
  const world = (e, n, u) => new THREE.Vector3(e, u, -n);
  const ray = new THREE.Raycaster();
  const uvErrors = [],
    seamErrors = [];
  for (const n of [3.2, 4.7, 6.5, 8.8]) {
    for (const z of [1.2, 2.8]) {
      ray.set(world(0, n, z), world(-1, 0, 0));
      const hit = ray.intersectObject(home)[0];
      if (!hit) throw Error("Synthetic facade occlusion");
      const uMeasured = (n - 3) / 6 + offsetU,
        vMeasured = (z - bottom) / (top - bottom);
      uvErrors.push(
        Math.hypot((hit.uv.x - uMeasured) * 768, (hit.uv.y - vMeasured) * 512),
      );
    }
    // Vertical rays just inside/outside the footprint verify that the locked
    // box occludes the terrain, and the exposed ground agrees with the DTM.
    ray.set(world(-4 + 0.001, n, 10), world(0, 0, -1));
    const outside = ray.intersectObjects([home, terrain])[0];
    ray.set(world(-4 - 0.001, n, 10), world(0, 0, -1));
    const inside = ray.intersectObjects([home, terrain])[0];
    if (outside?.object !== terrain || inside?.object !== home)
      throw Error("Seam visibility failure");
    seamErrors.push(
      Math.abs(outside.point.y - (-4 + 0.001) * data.site.slope),
      Math.abs(inside.point.y - top),
    );
  }
  const maxPixelError = Math.max(...uvErrors),
    maxSeamM = Math.max(...seamErrors);
  return {
    maxPixelError,
    maxSeamM,
    thresholdTexels: 2,
    uvErrors,
    seamErrors,
    mode:
      maxPixelError <= 2 && maxSeamM <= 0.01
        ? "textured synthetic facade"
        : "mesh-only facade",
  };
}
