// The Yard app's entry (APP-01). Studio imports this lazily when the URL has `?ui=yard`, so the
// contractor views never load it. Wires: surfaces (glob) -> registry, project design -> Sync -> store,
// viewport, HUD, key and pointer routing.
import { createSignal } from "solid-js";
import { render } from "@solidjs/web";
import "../hud/tokens.css";
import "../hud/fonts.css";
import { loadYardFonts } from "../hud/fonts.ts";
import "./app.css";
import * as copy from "../hud/copy.ts";
import { Sync } from "../engine/sync.ts";
import { httpTransport } from "../engine/client.ts";
import { loadSite, SiteNotReady } from "./site.ts";
import { App } from "./App.tsx";
import { createRegistry } from "./registry.ts";
import { bindTools, createPointerRouter, routeKey } from "./router.ts";
import { createOptions, localDay } from "./options.ts";
import { createOfferController, fetchOffer } from "./starters.ts";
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
  void loadYardFonts().then(r => { document.documentElement.dataset.yardFonts = r.status; });
  const projectId = activeProject();
  if (projectId === null) { note(root, copy.appNoProject); return async () => {}; }
  const stage = document.createElement("div");
  stage.className = "yard-app-viewport";
  const hud = document.createElement("div");
  hud.className = "yard-app-hud";
  root.append(stage, hud);
  const headers = { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" };
  let viewport: Viewport;
  try {
    const site = await loadSite(
      projectId,
      async <T>(path: string) => {
        const reply = await fetch("/api/v1" + path, { headers });
        if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
        return (await reply.json()) as T;
      },
      async (path) => {
        const reply = await fetch("/api/v1" + path, { headers });
        if (!reply.ok) throw new Error(`${path}: ${reply.status}`);
        return reply.arrayBuffer();
      },
    );
    viewport = await createViewport(stage, location.search, site);
  } catch (error) {
    console.error("Yard viewport failed", error);
    note(hud, error instanceof SiteNotReady ? copy.appSiteNotReady : copy.appLoadFailed);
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
  const store = createStore(sync, viewport.tier);
  const ctx: AppContext = { store, host: viewport.host, ground: viewport.ground };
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
    viewport.setPostLook(store.state.look);
    const stopLook = store.subscribe(() => viewport.setPostLook(store.state.look));
    disposers.push(stopLook);
    await store.load();
  } catch (error) {
    console.error("Yard app failed to load", error);
    note(hud, copy.appLoadFailed);
    return stopAll;
  }
  bindTools(registry, store, ctx);
  const pointer = createPointerRouter(registry, store, ctx);
  const onKey = (e: KeyboardEvent): void => {
    if (routeKey(registry, store, e, e.target as HTMLElement | null, ctx)) { e.preventDefault(); viewport.host.invalidate(); }
  };
  const canvas = viewport.canvas;
  const onDown = (e: PointerEvent): void => {
    if (!pointer.down(e)) return;
    viewport.host.setCameraEnabled(false); // a tool owns this gesture: the camera stays still
    canvas.setPointerCapture(e.pointerId);
  };
  const release = (): void => { if (pointer.taken === null) viewport.host.setCameraEnabled(true); };
  const onMove = (e: PointerEvent): void => pointer.move(e);
  const onUp = (e: PointerEvent): void => { pointer.up(e); release(); };
  const onCancel = (e: PointerEvent): void => { pointer.cancel(e); release(); };
  window.addEventListener("keydown", onKey);
  canvas.addEventListener("pointerdown", onDown);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp);
  canvas.addEventListener("pointercancel", onCancel);
  const mint = (): string => crypto.randomUUID().replaceAll("-", "");
  const deps = { mint, now: () => localDay() };
  const options = createOptions(store, deps);
  // Starters (M6-03): offered while the active option is empty; one batch to apply, one undo to remove.
  const offers = createOfferController(store, (slot) => fetchOffer((url, init) => fetch(url, init), projectId, slot, headers), deps);
  const [offer, setOffer] = createSignal(offers.state());
  const stopOffer = offers.subscribe(() => setOffer(offers.state()));
  const stop = render(() => App({
    registry, ctx, options, title: projectId, fact: "", offer,
    onUseStarter: (s) => offers.use(s), onSkipStarter: () => offers.skip(),
  }), hud);
  return async () => {
    window.removeEventListener("keydown", onKey);
    stopOffer();
    offers.dispose();
    stop();
    await stopAll();
  };
}
