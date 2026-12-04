// The surface contract (APP-01, docs/YARD_APP.md). A surface is everything one verb adds to the
// app: a panel, an optional scene layer, tools and keys. It is registered by a default export in
// `surfaces/<name>/index.ts`; no shared file lists the surfaces. Types only: no runtime imports.
import type { Component } from "solid-js";
import type { Camera, Group, WebGPURenderer } from "three/webgpu";
import type { Pack, Terrain } from "../../pack.ts";
import type { GpuTerrain } from "../render/terrain.ts";
import type { SunDirection } from "../render/sun.ts";
import type { GroundPoint } from "./ground.ts";
import type { VerbId } from "../hud/keys.ts";
import type { Store } from "./store.ts";

/** The 3D scene as a surface sees it. `root` is this app's layer group; add and remove children freely. */
export interface SceneHost {
  readonly root: Group;
  /** Ask for a frame after changing anything in `root`. */
  invalidate(): void;
  /** Turn the camera controls off while a tool owns a gesture (the app does this for you), and back on. */
  setCameraEnabled(on: boolean): void;
}

/** The measured ground under the app (APP-03). Numbers come from `terrain`; `gpuTerrain` is only what is drawn. */
export interface Ground {
  /** The full-resolution terrain: every height, slope and volume is read from here. */
  readonly terrain: Terrain;
  readonly gpuTerrain: GpuTerrain;
  /** Pack origin (EPSG:2955 metres); local = projected - origin. */
  readonly origin: Pack["origin"];
  /** The vertical accuracy (1 sigma, m) of the DEM, the worst of its status classes; null when the pack does not say. */
  readonly sigmaV: number | null;
  /** The app's renderer (WebGPU or the WebGL 2 fallback). Surfaces use it for lazy asset loading (KTX2) and offscreen passes only. */
  readonly renderer: WebGPURenderer;
  /** The camera in use now: Orbit and Walk are perspective, Plan is orthographic. Read it at use, never keep it. */
  readonly camera: Camera;
  /** The ground point under a pointer (ray from the camera through the pointer to the terrain), or null off the ground. */
  pick(e: { clientX: number; clientY: number }): GroundPoint | null;
  /** Aim the sun for a local (Calgary) date and minutes after midnight. Null when the lot's coordinates are not EPSG:2955. */
  setSun(isoDate: string, minutes: number): SunDirection | null;
}

export interface AppContext {
  readonly store: Store;
  readonly host: SceneHost;
  readonly ground: Ground;
}

/** A pointer tool. Return true from `down` to take the gesture. */
export interface Tool {
  readonly id: string;
  down?(e: PointerEvent, ctx: AppContext): boolean;
  move?(e: PointerEvent, ctx: AppContext): void;
  up?(e: PointerEvent, ctx: AppContext): void;
  /** Escape, or a verb change, while this tool is armed. */
  cancel?(ctx: AppContext): void;
}

export interface Surface {
  readonly verb: VerbId;
  readonly Panel: Component<{ ctx: AppContext }>;
  /** Mounted once at start; returns the disposer. Re-draw from `ctx.store.subscribe`. */
  sceneLayer?(host: SceneHost, ctx: AppContext): () => void;
  readonly tools?: readonly Tool[];
  /** Keys that fire while this verb is active (`e.key` values). Reserved keys are refused. */
  readonly keys?: Readonly<Record<string, (ctx: AppContext) => void>>;
}
