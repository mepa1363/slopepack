import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Pack, Point } from "../pack";
import { designHeightAt } from "../options";
import { formatHeight, relativeHeightAt } from "../probe";
import { buildMassing, type MassingLabel, type MassingLayer } from "./massing.ts";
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
  // House, trees and fences from the pack's structures section (empty or absent: nothing is added).
  const labelLayer = el("div", "massing-labels");
  const noteList = el("ul", "massing-notes");
  noteList.hidden = true;
  const massingLabels: { label: MassingLabel; node: HTMLElement }[] = [];
  if (pack.structures) {
    const massing = buildMassing(pack.structures, pack.layers.footprints,
      (x, y) => relativeHeightAt(site.terrain, x, y), formatHeight, { showOutsideTrees: visibility.neighbourTrees });
    const shown: Record<MassingLayer, boolean> = { house: visibility.house, trees: visibility.trees, fences: visibility.fences };
    for (const layer of ["house", "trees", "fences"] as MassingLayer[]) {
      massing[layer].visible = shown[layer];
      built.scene.add(massing[layer]);
    }
    if (massing.notes.length) {
      // What could not be drawn, in words, so a missing item is never silent.
      noteList.append(...massing.notes.map(text => el("li", "", text)));
      noteList.hidden = false;
    }
    for (const label of massing.labels) {
      if (!shown[label.layer]) continue;
      const node = el("span", `massing-label ${label.tone}`, label.text);
      labelLayer.append(node);
      massingLabels.push({ label, node });
    }
  }
  container.append(labelLayer, noteList);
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
      for (const { label, node } of massingLabels) {
        const p = label.anchor.clone().project(camera);
        const visible = p.z > -1 && p.z < 1;
        node.hidden = !visible;
        if (visible) node.style.transform =
          `translate(${(p.x + 1) / 2 * canvas.clientWidth}px, ${(1 - p.y) / 2 * canvas.clientHeight}px) translate(-50%, -100%)`;
      }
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
  // Disposing this scene calls forceContextLoss, which fires webglcontextlost on the old canvas
  // after a newer scene may already be mounted in the same container. A disposed scene must not
  // raise the banner: the listeners come off in dispose, and a late event is ignored.
  const onContextLost = (event: Event) => {
    event.preventDefault();
    if (disposed) return;
    lost = true;
    container.append(failure);
  };
  const onContextRestored = () => { if (disposed) return; lost = false; failure.remove(); render(); };
  canvas.addEventListener("webglcontextlost", onContextLost);
  canvas.addEventListener("webglcontextrestored", onContextRestored);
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
    canvas.removeEventListener("webglcontextlost", onContextLost);
    canvas.removeEventListener("webglcontextrestored", onContextRestored);
    failure.remove();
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
