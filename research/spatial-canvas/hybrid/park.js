import * as T from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
import pose from "./assets/aukerman-camera.json";

export async function park() {
  const host = document.querySelector("#view"),
    renderer = new T.WebGLRenderer({ antialias: false });
  host.append(renderer.domElement);
  const scene = new T.Scene();
  scene.background = new T.Color("#485044");
  const camera = new T.PerspectiveCamera(
    (2 * Math.atan(pose.height / (2 * pose.fy)) * 180) / Math.PI,
    1,
    0.01,
    1000,
  );
  const matrix = new T.Matrix4().set(...pose.c2w.flat());
  camera.position.setFromMatrixPosition(matrix);
  camera.quaternion.setFromRotationMatrix(matrix);
  camera.up.setFromMatrixColumn(matrix, 1);
  const orbit = new OrbitControls(camera, renderer.domElement);
  orbit.target
    .copy(camera.position)
    .addScaledVector(
      new T.Vector3().setFromMatrixColumn(matrix, 2).negate(),
      pose.orbit_distance,
    );
  orbit.update();
  const resize = () => {
    renderer.setSize(host.clientWidth, host.clientHeight);
    camera.aspect = host.clientWidth / host.clientHeight;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(host);
  resize();
  const splats = new SplatMesh({
    url: new URL("./assets/aukerman.splat", import.meta.url).href,
  });
  await splats.initialized;
  scene.add(new SparkRenderer({ renderer }), splats);
  renderer.setAnimationLoop(() => renderer.render(scene, camera));
  document.querySelector("#status").textContent =
    splats.packedSplats.numSplats.toLocaleString() +
    " learned Gaussians · drag to orbit the reconstruction";
  document.querySelector("#credit").textContent =
    "Aukerman park · OpenDroneMap CC0 · local COLMAP + Brush · arbitrary scale and incomplete edges";
  window.studyResult = { splats: splats.packedSplats.numSplats };
}
