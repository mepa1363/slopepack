// CPU probes of the two alternative engines. Neither test allocates a WebGL viewer.
import { readFileSync, writeFileSync } from "node:fs";
import {
  NullEngine,
  Scene,
  Mesh,
  VertexData,
  Ray,
  Vector3,
  VertexBuffer,
} from "@babylonjs/core";
import {
  Cartesian3,
  Cartographic,
  Ellipsoid,
  Matrix4,
  Transforms,
} from "cesium";
const fixture = JSON.parse(
  readFileSync(new URL("../../fixtures.json", import.meta.url)),
);
const scene = new Scene(new NullEngine());
scene.useRightHandedSystem = true;
const ground = new Mesh("terrain:base", scene);
const data = new VertexData();
const slope = fixture.slope_dz_de.moderate;
data.positions = [
  -12,
  -12 * slope,
  10,
  12,
  12 * slope,
  10,
  12,
  12 * slope,
  -10,
  -12,
  -12 * slope,
  -10,
];
data.indices = [0, 1, 2, 0, 2, 3];
data.applyToMesh(ground);
ground.computeWorldMatrix(true);
const errors = [],
  times = [];
for (let i = 0; i < 100; i++) {
  const x = -10 + (i % 10) * 2,
    y = -8 + Math.floor(i / 10) * 1.7;
  const start = performance.now();
  const hit = scene.pickWithRay(
    new Ray(new Vector3(x, 10, -y), new Vector3(0, -1, 0)),
  );
  times.push(performance.now() - start);
  if (!hit?.hit) throw Error("Missing Babylon mesh hit");
  errors.push(Math.abs(hit.pickedPoint.y - x * slope));
}
times.sort((a, b) => a - b);
const enu = Transforms.eastNorthUpToFixedFrame(
  Cartesian3.fromDegrees(...fixture.frame.origin_wgs84, 0),
);
const inverse = Matrix4.inverseTransformation(enu, new Matrix4());
const cesiumErrors = [];
for (const [x, y] of fixture.house.footprint) {
  const local = new Cartesian3(x, y, 0.12 * x);
  const global = Matrix4.multiplyByPoint(enu, local, new Cartesian3());
  const llh = Cartographic.fromCartesian(global);
  const reconstructed = Ellipsoid.WGS84.cartographicToCartesian(llh);
  const back = Matrix4.multiplyByPoint(
    inverse,
    reconstructed,
    new Cartesian3(),
  );
  cesiumErrors.push(Cartesian3.distance(local, back));
}
writeFileSync(
  new URL("../../evidence/alternative-engines.json", import.meta.url),
  JSON.stringify(
    {
      babylon: {
        rays: 100,
        indices: data.indices.length,
        position_components: ground.getVerticesData(VertexBuffer.PositionKind)
          .length,
        max_error_m: Math.max(...errors),
        ray_p95_ms: times[94],
        mode: "NullEngine, CPU geometry only",
      },
      cesium: {
        controls: cesiumErrors.length,
        max_ecef_enu_roundtrip_m: Math.max(...cesiumErrors),
        ellipsoid:
          "WGS84, h=0 arbitrary test origin; no datum transformation or terrain provider",
      },
    },
    null,
    2,
  ) + "\n",
);
