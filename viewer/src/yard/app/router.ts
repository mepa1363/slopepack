// Key and pointer routing (APP-01). Global keys first (verbs 1-6, undo, redo, Escape), then the
// active surface's keys. Pure functions over the registry and store, so node can test them.
import { isTypingTarget, verbForEvent } from "../hud/keys.ts";
import type { Registry } from "./registry.ts";
import type { AppContext, SceneHost } from "./surface.ts";
import type { Store } from "./store.ts";

export interface KeyLike { key: string; defaultPrevented?: boolean; altKey?: boolean; ctrlKey?: boolean; metaKey?: boolean; shiftKey?: boolean; repeat?: boolean }

const activeTool = (registry: Registry, store: Store) =>
  registry.get(store.state.verb)?.tools?.find((tool) => tool.id === store.state.tool);

/** True when the app handled the key (the caller then calls preventDefault). */
export function routeKey(
  registry: Registry, store: Store, e: KeyLike, target: { tagName?: string; isContentEditable?: boolean } | null, host?: SceneHost,
): boolean {
  if (isTypingTarget(target) || e.defaultPrevented) return false;
  const ctx: AppContext = { store, host: host as SceneHost };
  const verb = verbForEvent(e);
  if (verb) { store.setVerb(verb); return true; }
  if (e.altKey) return false;
  if (e.key === "z" || e.key === "Z") {
    if (e.repeat) return true;
    if (e.shiftKey) store.redo(); else store.undo(); // Shift decides, so Caps Lock cannot turn undo into redo
    return true;
  }
  if (e.key === "Escape") {
    if (store.state.tool === null) return false; // leave Escape to dialogs and fields
    store.disarm();
    return true;
  }
  if (e.ctrlKey || e.metaKey) return false;
  const keys = registry.get(store.state.verb)?.keys;
  const handler = keys?.[e.key] ?? (e.key.length === 1 ? keys?.[e.key.toLowerCase()] : undefined);
  if (!handler) return false;
  handler(ctx);
  return true;
}

/** Make verb changes and Escape cancel the armed tool of the active verb. Call once at start. */
export function bindTools(registry: Registry, store: Store, host: SceneHost): void {
  store.setCancelHook(() => activeTool(registry, store)?.cancel?.({ store, host }));
}

export interface PointerRouter {
  down(e: PointerEvent): boolean;
  move(e: PointerEvent): void;
  up(e: PointerEvent): void;
  /** A browser or system gesture took the pointer away (touch scroll, a call): cancel the tool. */
  cancel(e: PointerEvent): void;
  /** The pointer a tool has taken, or null. While set, other pointers are ignored (a second finger is the camera's). */
  readonly taken: number | null;
}

/** Pointer events to the armed tool of the active verb. `down` returns true when a tool took the gesture
 * (the caller then captures the pointer and keeps the camera still); one pointer is followed until it ends. */
export function createPointerRouter(registry: Registry, store: Store, host: SceneHost): PointerRouter {
  let taken: number | null = null;
  const ctx: AppContext = { store, host };
  return {
    get taken() { return taken; },
    down(e) {
      if (taken !== null || e.isPrimary === false) return false;
      if (!(activeTool(registry, store)?.down?.(e, ctx) ?? false)) return false;
      taken = e.pointerId;
      return true;
    },
    move(e) {
      if (taken === null || e.pointerId !== taken) return;
      activeTool(registry, store)?.move?.(e, ctx);
    },
    up(e) {
      if (taken === null || e.pointerId !== taken) return;
      taken = null;
      activeTool(registry, store)?.up?.(e, ctx);
    },
    cancel(e) {
      if (taken === null || e.pointerId !== taken) return;
      taken = null;
      activeTool(registry, store)?.cancel?.(ctx);
    },
  };
}
