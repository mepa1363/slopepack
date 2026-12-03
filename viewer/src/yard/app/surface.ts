// The surface contract (APP-01, docs/YARD_APP.md). A surface is everything one verb adds to the
// app: a panel, an optional scene layer, tools and keys. It is registered by a default export in
// `surfaces/<name>/index.ts`; no shared file lists the surfaces. Types only: no runtime imports.
import type { Component } from "solid-js";
import type { Group } from "three/webgpu";
import type { VerbId } from "../hud/keys.ts";
import type { Store } from "./store.ts";

/** The 3D scene as a surface sees it. `root` is this app's layer group; add and remove children freely. */
export interface SceneHost {
  readonly root: Group;
  /** Ask for a frame after changing anything in `root`. */
  invalidate(): void;
}

export interface AppContext {
  readonly store: Store;
  readonly host: SceneHost;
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
