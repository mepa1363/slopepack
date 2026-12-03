// Plant scene layer: the designed plants of the active option as instanced meshes (one draw call per
// form), rebuilt only when that plant list changes. Years and Month touch instances only. New plants
// grow in (600 ms; none with reduced motion) and only when a placement asked for it, never on undo.
import * as THREE from "three/webgpu";
import type { AppContext, SceneHost } from "../../surface.ts";
import { getMaterial } from "../../../render/materials/stylized.ts";
import { createPlantLayer, type PlantLayer } from "../../../render/vegetation.ts";
import { animateGrowIn, prefersReducedMotion } from "../../../render/juice.ts";
import type { FrameLoop } from "../../../render/loop.ts";
import { activeOption } from "./controller.ts";
import { plantSession } from "./session.ts";
import { toLocal } from "./ground.ts";

const NURSERY = 0.4;
const GROUND_RETRY_MS = 250;
const GROUND_RETRIES = 80;

export function plantLayer(host: SceneHost, ctx: AppContext): () => void {
  const s = plantSession(ctx);
  const root = new THREE.Group();
  root.name = "yard-layer-plant";
  const overlay = new THREE.Group();
  root.add(overlay);
  host.root.add(root);
  const reduced = prefersReducedMotion(typeof matchMedia === "function" ? matchMedia : undefined);
  const lineMat = new THREE.LineBasicMaterial({ color: 0xffffff });
  let layer: PlantLayer | null = null;
  let lastKey = "";
  let shownIds = new Set<string>();
  let cancelGrow: (() => void) | null = null;
  let disposed = false;

  const loop = {
    invalidate: () => host.invalidate(),
    tween(step: (now: number) => boolean) {
      let on = true, raf = 0;
      const tick = (now: number): void => { if (!on) return; const more = step(now); host.invalidate(); if (more) raf = requestAnimationFrame(tick); else on = false; };
      raf = requestAnimationFrame(tick);
      return () => { on = false; cancelAnimationFrame(raf); };
    },
  } as unknown as FrameLoop;

  const option = (): string => activeOption(ctx.store);
  const mine = () => ctx.store.state.doc.plants.filter((p) => p.option === option());
  const keyOf = (plants: ReturnType<typeof mine>): string => plants.map((p) => `${p.id}:${p.species}:${p.geometry_projected.coordinates.join(",")}`).join("|");

  function rebuild(): void {
    const g = s.ground;
    if (!g) return;
    const list = mine();
    lastKey = keyOf(list);
    cancelGrow?.(); cancelGrow = null;
    layer?.dispose();
    const plants = list.map((p) => {
      const [x, y] = toLocal(g, p.geometry_projected.coordinates as [number, number]);
      return { id: p.id, species: p.species, x, y };
    });
    layer = createPlantLayer(plants, { ground: (x, y) => g.height(x, y), crown: getMaterial("canopy"), trunk: getMaterial("timber") });
    layer.setYears(s.years); layer.setMonth(s.month);
    root.add(layer.group);
    const fresh = s.growNext ? new Set(plants.map((p) => p.id).filter((id) => !shownIds.has(id))) : new Set<string>();
    shownIds = new Set(plants.map((p) => p.id));
    if (fresh.size > 0) {
      const l = layer;
      cancelGrow = animateGrowIn(loop, (k) => { l.setGrowIn(fresh, k); }, NURSERY, reduced);
    }
    host.invalidate();
  }
  function drawOverlay(): void {
    for (const c of [...overlay.children]) { overlay.remove(c); (c as THREE.Line).geometry.dispose(); }
    const g = s.ground;
    if (g && s.dragFrom && s.dragTo) {
      const pts = [s.dragFrom, s.dragTo].map((p) => { const [x, y] = toLocal(g, p); return new THREE.Vector3(x, g.height(x, y) + 0.1, -y); });
      overlay.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), lineMat));
    }
    host.invalidate();
  }
  s.redraw = drawOverlay;
  s.restyle = () => { layer?.setYears(s.years); layer?.setMonth(s.month); host.invalidate(); };

  const off = ctx.store.subscribe(() => { if (!layer || keyOf(mine()) !== lastKey) rebuild(); });
  const retry = (n: number): void => {
    if (disposed || layer) return;
    if (s.ground) { rebuild(); return; }
    if (n < GROUND_RETRIES) setTimeout(() => { retry(n + 1); }, GROUND_RETRY_MS);
  };
  retry(0);
  return () => {
    disposed = true;
    off(); cancelGrow?.(); layer?.dispose(); layer = null;
    for (const c of [...overlay.children]) { overlay.remove(c); (c as THREE.Line).geometry.dispose(); }
    lineMat.dispose();
    s.redraw = null; s.restyle = null;
    host.root.remove(root);
  };
}
