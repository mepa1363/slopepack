import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Pack, Point } from "../pack";
import { designHeightAt } from "../options";
import { relativeHeightAt } from "../probe";
import { buildOptionGroups, buildScene, toThree } from "../scene";
import type { Site, Slot } from "./types";
import type { Visibility, Layer } from "./spatial";
import { el } from "./ui";

export function renderScene(
  container: HTMLElement, site: Site, pack: Pack, slot: Slot | null, visibility: Visibility,
  marker: Point | undefined, onPick: (point: Point) => void, savedCamera?: number[],
  onCamera?: (camera: number[]) => void,
): { fit: () => void; dispose: () => void; north: () => void } {
  const canvas = el("canvas", "three-map");
  canvas.setAttribute("aria-label", "Interactive 3D terrain. Use Plan for numeric and pointer editing.");
  container.append(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0xe7ebe3);
  const built = buildScene(pack, site.terrain);
  const groups = buildOptionGroups(pack, (o, x, y) => designHeightAt(pack, site.terrain, o, x, y));
  for (const [key, group] of groups) {
    group.visible = key === slot;
    built.scene.add(group);
    for (const wall of pack.options?.find(o => o.option === key)?.walls ?? []) {
      if (wall.samples.length) continue;
      const positions: THREE.Vector3[] = [];
      for (let i = 1; i < wall.coords.length; i++) {
        const a = wall.coords[i - 1], b = wall.coords[i];
        const intervals = Math.min(1000, Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]))));
        for (let j = 0; j < intervals; j++) {
          const points = [j / intervals, (j + 1) / intervals].map(t => {
            const e = a[0] + (b[0] - a[0]) * t, n = a[1] + (b[1] - a[1]) * t;
            return toThree(e, n, relativeHeightAt(site.terrain, e, n) + 0.14);
          });
          if (points.every(p => Number.isFinite(p.y))) positions.push(...points);
        }
      }
      group.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(positions),
        new THREE.LineBasicMaterial({ color: 0x553e2f })));
    }
  }
  for (const [key, group] of Object.entries(built.groups)) {
    if (key === "outlines") {
      group.children[0].visible = visibility.parcel;
      group.children[1].visible = visibility.buildings;
    } else group.visible = visibility[key as Layer];
  }
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 5000);
  const controls = new OrbitControls(camera, canvas);
  const compass = el("div", "north-indicator", "↑ N");
  container.append(compass);
  let frame = 0, disposed = false, lost = false;
  const render = () => {
    if (frame || disposed || lost) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!canvas.clientWidth || !canvas.clientHeight) return;
      camera.aspect = canvas.clientWidth / canvas.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
      renderer.render(built.scene, camera);
      const a = built.center.clone().project(camera);
      const b = built.center.clone().add(new THREE.Vector3(0, 0, -10)).project(camera);
      const angle = Math.atan2((b.x - a.x) * canvas.clientWidth, (b.y - a.y) * canvas.clientHeight);
      compass.style.transform = `rotate(${angle}rad)`;
    });
  };
  const position = (north: boolean) => {
    controls.target.copy(built.center);
    camera.position.copy(built.center).addScaledVector(
      new THREE.Vector3(north ? 0 : -0.7, 0.95, 1.15).normalize(), built.radius * 2.92);
    controls.update();
    render();
  };
  position(false);
  if (savedCamera?.length === 6) {
    camera.position.set(savedCamera[0], savedCamera[1], savedCamera[2]);
    controls.target.set(savedCamera[3], savedCamera[4], savedCamera[5]);
    controls.update();
  }
  controls.addEventListener("change", () => {
    onCamera?.([...camera.position.toArray(), ...controls.target.toArray()]);
    render();
  });
  const observer = new ResizeObserver(render);
  observer.observe(container);
  const placeMarker = (p: Point) => {
    const h = relativeHeightAt(site.terrain, ...p);
    if (!Number.isFinite(h)) return;
    built.marker.position.copy(toThree(...p, h + 0.12));
    built.marker.visible = true;
    render();
  };
  if (marker) placeMarker(marker);
  const failure = el("p", "webgl-failure", "3D context was lost. Switch to Plan while it recovers.");
  failure.setAttribute("role", "alert");
  canvas.addEventListener("webglcontextlost", event => { event.preventDefault(); lost = true; container.append(failure); });
  canvas.addEventListener("webglcontextrestored", () => { lost = false; failure.remove(); render(); });
  let down: Point = [0, 0];
  canvas.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("click", e => {
    if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const rect = canvas.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(2 * (e.clientX - rect.left) / rect.width - 1,
      1 - 2 * (e.clientY - rect.top) / rect.height), camera);
    const hit = ray.intersectObject(built.terrain)[0];
    if (hit) {
      const p: Point = [hit.point.x, -hit.point.z];
      placeMarker(p);
      onPick(p);
    }
  });
  return { fit: () => position(false), north: () => position(true), dispose: () => {
    disposed = true;
    cancelAnimationFrame(frame);
    observer.disconnect();
    controls.dispose();
    built.scene.traverse(object => {
      if (!(object instanceof THREE.Mesh || object instanceof THREE.Line || object instanceof THREE.Points)) return;
      object.geometry.dispose();
      for (const material of Array.isArray(object.material) ? object.material : [object.material]) material.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
  } };
}
