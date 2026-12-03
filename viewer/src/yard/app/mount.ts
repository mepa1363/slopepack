// The Yard app's entry (APP-01). Studio imports this lazily when the URL has `?ui=yard`, so the
// contractor views never load it. Wires: surfaces (glob) -> registry, project design -> Sync -> store,
// viewport, HUD, key and pointer routing.
import { createSignal } from "solid-js";
import { render } from "@solidjs/web";
import "../hud/tokens.css";
import "./app.css";
import * as copy from "../hud/copy.ts";
import { Sync } from "../engine/sync.ts";
import { httpTransport } from "../engine/client.ts";
import { chooseTier } from "../render/tiers.ts";
import { App } from "./App.tsx";
import { createRegistry } from "./registry.ts";
import { bindTools, createPointerRouter, routeKey } from "./router.ts";
import { createOptions } from "./options.ts";
import { applyStarter, fetchOffer, optionIsEmpty, type StarterOffer } from "./starters.ts";
import { createStore } from "./store.ts";
import { createViewport, type Viewport } from "./viewport.ts";
import type { AppContext, Surface } from "./surface.ts";

// Every surface is a folder with a default-exported Surface. Adding a folder adds a surface.
const modules = import.meta.glob<{ default: Surface }>("./surfaces/*/index.ts", { eager: true });

function activeProject(): string | null {
  try {
    const last = JSON.parse(localStorage.getItem("sp-active") ?? "null") as { id?: string } | null;
    return last?.id ?? null;
  } catch {
    return null;
  }
}

const note = (root: HTMLElement, text: string): void => {
  const p = document.createElement("p");
  p.className = "yard-note";
  p.textContent = text;
  root.replaceChildren(p);
};

export async function mountYardApp(root: HTMLElement): Promise<() => Promise<void>> {
  root.replaceChildren();
  root.className = "yard-app";
  const projectId = activeProject();
  if (projectId === null) { note(root, copy.appNoProject); return async () => {}; }
  const stage = document.createElement("div");
  stage.className = "yard-app-viewport";
  const hud = document.createElement("div");
  hud.className = "yard-app-hud";
  root.append(stage, hud);
  let viewport: Viewport;
  try {
    viewport = await createViewport(stage, location.search);
  } catch (error) {
    console.error("Yard viewport failed", error);
    note(hud, copy.appLoadFailed);
    return async () => {};
  }
  const registry = createRegistry();
  for (const module of Object.values(modules)) if (module.default) registry.register(module.default);
  const sync = new Sync({
    transport: httpTransport({
      fetchImpl: (url, init) => fetch(url, init),
      projectId,
      headers: { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" },
    }),
    storage: localStorage,
    clock: window,
    key: `yard-design-${projectId}`,
  });
  const store = createStore(sync, chooseTier({
    backend: viewport.canvas.dataset.backend === "webgpu" ? "webgpu" : "webgl2",
    phone: matchMedia("(pointer: coarse)").matches,
    deviceMemory: (navigator as { deviceMemory?: number }).deviceMemory,
    microBenchMs: undefined,
  }));
  const ctx: AppContext = { store, host: viewport.host };
  const disposers: (() => void)[] = [];
  const stopAll = async (): Promise<void> => {
    for (const dispose of disposers.splice(0)) dispose();
    await viewport.dispose();
  };
  try {
    for (const verb of registry.verbs()) {
      const dispose = registry.get(verb)?.sceneLayer?.(viewport.host, ctx);
      if (dispose) disposers.push(dispose);
    }
    viewport.setLayers(registry.verbs());
    await store.load();
  } catch (error) {
    console.error("Yard app failed to load", error);
    note(hud, copy.appLoadFailed);
    return stopAll;
  }
  bindTools(registry, store, viewport.host);
  const pointer = createPointerRouter(registry, store, viewport.host);
  const onKey = (e: KeyboardEvent): void => {
    if (routeKey(registry, store, e, e.target as HTMLElement | null, viewport.host)) { e.preventDefault(); viewport.host.invalidate(); }
  };
  const canvas = viewport.canvas;
  const onDown = (e: PointerEvent): void => { if (pointer.down(e)) canvas.setPointerCapture(e.pointerId); };
  const onMove = (e: PointerEvent): void => pointer.move(e);
  const onUp = (e: PointerEvent): void => pointer.up(e);
  const onCancel = (e: PointerEvent): void => pointer.cancel(e);
  window.addEventListener("keydown", onKey);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onCancel);
  const mint = (): string => crypto.randomUUID().replaceAll("-", "");
  const deps = { mint, now: () => new Date().toISOString().slice(0, 10) };
  const options = createOptions(store, deps);
  // Starters (M6-03): offered while the active option is empty; one batch to apply, one undo to remove.
  const [offer, setOffer] = createSignal<StarterOffer | null>(null);
  const skipped = new Set<string>();
  let offerKey = "";
  const headers = { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" };
  const refreshOffer = (): void => {
    // A new project has no option at all: the engine offers starters for A, which a starter creates.
    const slot = store.state.active ?? "A";
    const wanted = !skipped.has(slot) && optionIsEmpty(store.state.doc, slot);
    // The engine decides from its own copy of the design, so ask only once our edits have reached it.
    if (wanted && store.state.saveStatus !== "saved") return;
    const key = `${slot}:${wanted}`;
    if (key === offerKey) return;
    offerKey = key;
    if (!wanted) { setOffer(null); return; }
    fetchOffer((url, init) => fetch(url, init), projectId, slot, headers)
      .then((o) => { if (offerKey === key) setOffer(o.offered ? o : null); })
      .catch((error) => { console.error("starters unavailable", error); setOffer(null); });
  };
  const stopOffer = store.subscribe(refreshOffer);
  refreshOffer();
  const stop = render(() => App({
    registry, ctx, options, title: projectId, fact: "", offer,
    onUseStarter: (s) => applyStarter(store, s, deps),
    onSkipStarter: () => { skipped.add(store.state.active ?? "A"); offerKey = ""; setOffer(null); },
  }), hud);
  return async () => {
    window.removeEventListener("keydown", onKey);
    stopOffer();
    stop();
    await stopAll();
  };
}
