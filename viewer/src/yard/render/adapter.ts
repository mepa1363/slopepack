// Renderer adapter (spec §8.1, ADR 0029 decision 2): WebGPURenderer from three/webgpu with its
// automatic WebGL 2 fallback. `?renderer=webgl` forces the WebGL 2 backend. The default is
// DEFAULT_CHOICE, the one switch the M0 bake-off can flip.
import { WebGPURenderer } from "three/webgpu";
import type { Camera, Scene } from "three/webgpu";

export type Backend = "webgpu" | "webgl2";
export type RendererChoice = "auto" | "webgl";

export const DEFAULT_CHOICE: RendererChoice = "auto";

export function rendererChoice(search: string): RendererChoice {
  return new URLSearchParams(search).get("renderer") === "webgl" ? "webgl" : "auto";
}

/** Read this after `init()`: the WebGL fallback replaces `renderer.backend`. */
export function backendOf(renderer: { backend: unknown }): Backend {
  return (renderer.backend as { isWebGPUBackend?: boolean }).isWebGPUBackend === true ? "webgpu" : "webgl2";
}

export interface LostInfo {
  api: string;
  message: string;
}

export interface RenderAdapter {
  readonly renderer: WebGPURenderer;
  readonly backend: Backend;
  setSize(width: number, height: number): void;
  setPixelRatio(ratio: number): void;
  render(scene: Scene, camera: Camera): void;
  onLost(listener: (info: LostInfo) => void): void;
  dispose(options?: { releaseContext?: boolean }): Promise<void>;
}

export interface AdapterOptions {
  choice?: RendererChoice;
  antialias?: boolean;
  clearColor?: number;
  maxPixelRatio?: number;
  /** A three.js Inspector, set before init(). Dev tooling only. */
  inspector?: WebGPURenderer["inspector"];
}

export async function createRenderer(canvas: HTMLCanvasElement, options: AdapterOptions = {}): Promise<RenderAdapter> {
  const { choice = DEFAULT_CHOICE, antialias = true, clearColor, maxPixelRatio = 2, inspector } = options;
  const renderer = new WebGPURenderer({ canvas, antialias, forceWebGL: choice === "webgl" });
  if (inspector) renderer.inspector = inspector;
  await renderer.init();
  // A device that was already lost when init() returned is reported to nobody (the listener is not
  // installed yet) and WebGPURenderer would skip every frame, so it is a failed build, not a renderer.
  if ((renderer as unknown as { _isDeviceLost?: boolean })._isDeviceLost === true) {
    await renderer.dispose();
    throw new Error("the GPU device was already lost when the renderer was created");
  }
  renderer.setPixelRatio(Math.min(devicePixelRatio, maxPixelRatio));
  if (clearColor !== undefined) renderer.setClearColor(clearColor);
  const backend = backendOf(renderer);
  const listeners: ((info: LostInfo) => void)[] = [];
  const defaultLost = renderer.onDeviceLost;
  let disposing = false;
  renderer.onDeviceLost = info => {
    if (disposing) return; // releasing the context on purpose is not a loss
    defaultLost.call(renderer, info);
    for (const listener of listeners) listener({ api: info.api, message: info.message });
  };
  return {
    renderer,
    backend,
    setSize: (width, height) => renderer.setSize(width, height, false),
    setPixelRatio: ratio => renderer.setPixelRatio(ratio),
    render: (scene, camera) => renderer.render(scene, camera),
    onLost: listener => void listeners.push(listener),
    async dispose({ releaseContext = true } = {}) {
      listeners.length = 0;
      disposing = true;
      if (releaseContext) {
        if (backend === "webgl2") {
          (renderer.getContext() as WebGL2RenderingContext).getExtension("WEBGL_lose_context")?.loseContext();
        } else {
          (renderer.backend as { device?: { destroy(): void } }).device?.destroy();
        }
      }
      await renderer.dispose();
    },
  };
}
