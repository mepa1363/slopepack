// The app's 3D viewport (APP-01): renderer adapter, on-demand frame loop and an empty world.
// Terrain, cameras, sun and post arrive in the next PR; surfaces add layers under `host.root`.
import { PerspectiveCamera, Scene, Group } from "three/webgpu";
import { createRenderer, rendererChoice } from "../render/adapter.ts";
import { createLoop } from "../render/loop.ts";
import { createWorld } from "../render/exaggeration.ts";
import type { SceneHost } from "./surface.ts";

export interface Viewport {
  readonly canvas: HTMLCanvasElement;
  readonly host: SceneHost;
  /** Records the mounted layers on the canvas for tests and support (`data-layers`). */
  setLayers(verbs: string[]): void;
  dispose(): Promise<void>;
}

export async function createViewport(container: HTMLElement, search: string): Promise<Viewport> {
  const canvas = document.createElement("canvas");
  canvas.className = "yard-viewport-canvas";
  container.append(canvas);
  const adapter = await createRenderer(canvas, { choice: rendererChoice(search), clearColor: 0xe7ebe3 });
  canvas.dataset.backend = adapter.backend;
  const scene = new Scene();
  const world = createWorld();
  const layers = new Group();
  layers.name = "yard-layers";
  world.add(layers);
  scene.add(world);
  const camera = new PerspectiveCamera(50, 1, 0.1, 2000);
  camera.position.set(30, 30, 30);
  camera.lookAt(0, 0, 0);
  const loop = createLoop(() => {
    adapter.render(scene, camera);
    canvas.dataset.frames = String(loop.frames + 1);
  });
  const resize = (): void => {
    const { clientWidth: w, clientHeight: h } = container;
    if (w === 0 || h === 0) return;
    adapter.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    loop.invalidate();
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();
  loop.invalidate();
  return {
    canvas,
    host: { root: layers, invalidate: () => loop.invalidate() },
    setLayers: (verbs) => { canvas.dataset.layers = [...verbs].sort().join(","); },
    async dispose() {
      observer.disconnect();
      loop.dispose();
      await adapter.dispose({ releaseContext: true });
      canvas.remove();
    },
  };
}
