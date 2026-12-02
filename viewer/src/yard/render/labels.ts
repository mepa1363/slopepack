// CSS2D labels (spec §8.6): DOM text pinned to three.js positions, so it stays crisp and
// selectable. Import it with the first label. (CSS2DRenderer is ~1 kB gzip and the studio build
// groups all of `three/` into one chunk, so it is not separately lazy.)
import type * as THREE from "three";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";

export interface LabelLayer {
  add(element: HTMLElement, at: THREE.Vector3): CSS2DObject;
  remove(label: CSS2DObject): void;
  render(scene: THREE.Scene, camera: THREE.Camera): void;
  resize(width: number, height: number): void;
  dispose(): void;
}

export function createLabelLayer(parent: HTMLElement): LabelLayer {
  const renderer = new CSS2DRenderer();
  const dom = renderer.domElement;
  dom.className = "yard-labels";
  dom.style.cssText = "position:absolute;inset:0;pointer-events:none;overflow:hidden";
  parent.appendChild(dom);
  renderer.setSize(parent.clientWidth, parent.clientHeight);
  const objects = new Set<CSS2DObject>();
  return {
    add(element, at) {
      element.style.pointerEvents = "auto";
      const label = new CSS2DObject(element);
      label.position.copy(at);
      objects.add(label);
      return label;
    },
    remove(label) { objects.delete(label); label.removeFromParent(); label.element.remove(); },
    render(scene, camera) {
      for (const o of objects) if (!o.parent) scene.add(o);
      renderer.render(scene, camera);
    },
    resize: (w, h) => renderer.setSize(w, h),
    dispose() { for (const o of objects) { o.removeFromParent(); o.element.remove(); } objects.clear(); dom.remove(); },
  };
}
