import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
import registration from "./assets/registration.json";
import fixture from "../fixtures.json";

// Keep Vite asset imports relative so the same layer works inside the sibling editor.
const plantUrl = new URL("./assets/plant.splat", import.meta.url).href;
const pointsUrl = new URL("./assets/site-points.bin", import.meta.url).href;
export const attribution =
  "Houseplant capture © Marcel Padilla · CC BY 4.0 · display scale";

export async function makeAppearance({ THREE, scene, renderer, slope = 0.12 }) {
  const response = await fetch(pointsUrl);
  if (!response.ok) throw new Error("Fixture returns could not be loaded");
  const rows = new Float32Array(await response.arrayBuffer());
  const geometry = new THREE.BufferGeometry();
  const positions = [],
    colors = [];
  for (let i = 0; i < rows.length; i += 4) {
    const [east, north, elevation, classification] = rows.subarray(i, i + 4);
    positions.push(
      east,
      (classification === 2 ? slope * east : elevation) + 0.035,
      -north,
    );
    colors.push(
      ...(classification === 2 ? [0.35, 0.96, 0.89] : [1, 0.7, 0.25]),
    );
  }
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  const points = new THREE.Points(
    geometry,
    new THREE.PointsMaterial({ size: 0.085, vertexColors: true }),
  );
  points.name = "Simulated class 2 ground and class 6 roof returns";
  points.raycast = () => {};
  points.visible = false;
  scene.add(points);

  const spark = new SparkRenderer({ renderer });
  // The synthetic sensor pose is supplied by the fixture generator. The fitted
  // transform is estimated independently from five labelled control tracks.
  const trueRotation = new THREE.Euler(
    (4 * Math.PI) / 180,
    (-6 * Math.PI) / 180,
    (19 * Math.PI) / 180,
    "XYZ",
  );
  const trueScannerToEnu = new THREE.Matrix4().compose(
    new THREE.Vector3(2, -3, 1),
    new THREE.Quaternion().setFromEuler(trueRotation),
    new THREE.Vector3(1.31, 1.31, 1.31),
  );
  const enuToScanner = trueScannerToEnu.clone().invert();
  const measuredScannerToEnu = new THREE.Matrix4().set(
    ...registration.matrix.flat(),
  );
  const enuToThree = new THREE.Matrix4().makeRotationX(-Math.PI / 2);
  const scannerRegistration = new THREE.Group();
  scannerRegistration.matrixAutoUpdate = false;
  scannerRegistration.matrix.multiplyMatrices(enuToThree, measuredScannerToEnu);
  const appearance = new THREE.Group();
  // Fixture samples start in site ENU. Move them into the known simulated sensor frame.
  appearance.applyMatrix4(enuToScanner);
  scannerRegistration.add(appearance);
  function nearPath(e, n) {
    const line = fixture.path.centreline;
    for (let i = 1; i < line.length; i++) {
      const [x, y] = line[i - 1],
        dx = line[i][0] - x,
        dy = line[i][1] - y;
      const f = Math.max(
        0,
        Math.min(1, ((e - x) * dx + (n - y) * dy) / (dx * dx + dy * dy)),
      );
      if (
        Math.hypot(e - x - f * dx, n - y - f * dy) <=
        fixture.path.width_m / 2 + 0.55
      )
        return true;
    }
    return false;
  }
  function buildSurface(clip) {
    return new SplatMesh({
      constructSplats(packed) {
        const centre = new THREE.Vector3(),
          scale = new THREE.Vector3(0.24, 0.24, 0.065);
        const color = new THREE.Color(),
          rotation = new THREE.Quaternion();
        for (let i = 0; i < rows.length; i += 4) {
          const [e, n, z, cls] = rows.subarray(i, i + 4);
          if (clip && cls === 2 && nearPath(e, n)) continue;
          const shade = 0.035 * Math.sin(e * 1.8) * Math.cos(n);
          if (cls === 2) color.setRGB(0.34 + shade, 0.51 + shade, 0.24);
          else color.setRGB(0.61 + shade, 0.36, 0.22);
          centre.set(e, n, cls === 2 ? slope * e + 0.025 : z + 0.025);
          packed.pushSplat(centre, scale, rotation, 0.92, color);
        }
      },
    });
  }
  const generated = buildSurface(false),
    clipped = buildSurface(true);
  const plant = new SplatMesh({ url: plantUrl });
  await Promise.all([
    generated.initialized,
    clipped.initialized,
    plant.initialized,
  ]);
  // Captured asset up = -Y. A chosen 3 m display height has no measured counterpart.
  plant.rotation.x = -Math.PI / 2;
  plant.scale.setScalar(3);
  plant.position.set(6, 4, slope * 6 + 1.5);
  for (const obj of [generated, clipped, plant, spark]) obj.raycast = () => {};
  appearance.add(generated, clipped, plant);
  scannerRegistration.visible = false;
  spark.visible = false;
  scene.add(spark, scannerRegistration);
  function setMode(request) {
    const failed = request === "misregistered" || request === "removal";
    const residuals =
      request === "misregistered"
        ? registration.shifted_withheld_residuals_m
        : registration.withheld_residuals_m;
    const rejected = Math.max(...residuals) > registration.admissible_max_m;
    const mode = failed || rejected ? "mesh" : request;
    const splats =
      mode === "splat" ||
      mode === "hybrid" ||
      mode === "proposed" ||
      mode === "clipped";
    generated.visible = mode !== "clipped";
    clipped.visible = mode === "clipped";
    scannerRegistration.visible = splats;
    spark.visible = splats;
    points.visible = mode === "points";
    return {
      mode,
      maxResidualM: Math.max(...residuals),
      reason: rejected
        ? "Withheld control exceeds 1 cm. Showing mesh."
        : request === "removal"
          ? "No visibility behind the capture. Showing mesh for this edit."
          : null,
    };
  }
  function dispose() {
    scene.remove(points, scannerRegistration, spark);
    geometry.dispose();
    points.material.dispose();
    plant.dispose();
    generated.dispose();
    clipped.dispose();
    spark.geometry.dispose();
    spark.material.dispose();
  }
  return {
    setMode,
    dispose,
    splatCount: plant.packedSplats.numSplats + generated.packedSplats.numSplats,
    capturedCount: plant.packedSplats.numSplats,
    pointCount: rows.length / 4,
  };
}
