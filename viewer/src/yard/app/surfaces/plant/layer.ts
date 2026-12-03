// Plant scene layer: the designed plants as instanced meshes (one draw call per form), rebuilt only when
// the plant list changes. Years and Month touch instances only (`setYears`, `setMonth`). The hedge line
// shows while dragging. New plants grow in (600 ms; none with reduced motion).
import * as THREE from "three/webgpu";
import type { AppContext, SceneHost } from "../../surface.ts";
import { getMaterial } from "../../../render/materials/stylized.ts";
import { createPlantLayer, type PlantLayer } from "../../../render/vegetation.ts";
import { animateGrowIn, prefersReducedMotion } from "../../../render/juice.ts";
import type { FrameLoop } from "../../../render/loop.ts";
import { plantSession } from "./session.ts";
import { toLocal } from "./ground.ts";

const NURSERY = 0.4;

export function plantLayer(host: SceneHost, ctx: AppContext): () => void {
  const s = plantSession(ctx);
  const root = new THREE.Group();
  root.name = "yard-layer-plant";
  const overlay = new THREE.Group();
  root.add(overlay);
  host.root.add(root);
  const reduced = prefersReducedMotion(typeof matchMedia === "function" ? matchMedia : undefined);
  let layer: PlantLayer | null = null;
  let lastPlants: unknown = null;
  let cancelGrow: (() => void) | null = null;

  const loop = {
    invalidate: () => host.invalidate(),
    tween(step: (now: number) => boolean) {
      let on = true, raf = 0;
      const tick = (now: number): void => { if (!on) return; const more = step(now); host.invalidate(); if (more) raf = requestAnimationFrame(tick); else on = false; };
      raf = requestAnimationFrame(tick);
      return () => { on = false; cancelAnimationFrame(raf); };
    },
  } as unknown as FrameLoop;

  function rebuild(): void {
    const g = s.ground;
    if (!g) return;
    cancelGrow?.();
    layer?.dispose();
    const plants = ctx.store.state.doc.plants.map((p) => {
      const [x, y] = toLocal(g, p.geometry_projected.coordinates as [number, number]);
      return { id: p.id, species: p.species, x, y };
    });
    layer = createPlantLayer(plants, { ground: (x, y) => g.height(x, y), crown: getMaterial("canopy"), trunk: getMaterial("timber") });
    layer.setYears(s.years); layer.setMonth(s.month);
    root.add(layer.group);
    const fresh = new Set([...s.arriving].filter((id) => plants.some((p) => p.id === id)));
    s.arriving = new Set();
    if (fresh.size > 0) {
      const l = layer;
      cancelGrow = animateGrowIn(loop, (k) => { l.setGrowIn(fresh, k); }, NURSERY, reduced);
    }
    host.invalidate();
  }
  function drawOverlay(): void {
    for (const c of [...overlay.children]) { overlay.remove(c); (c as THREE.Line).geometry?.dispose?.(); }
    const g = s.ground;
    if (g && s.dragFrom && s.dragTo) {
      const pts = [s.dragFrom, s.dragTo].map((p) => { const [x, y] = toLocal(g, p); return new THREE.Vector3(x, g.height(x, y) + 0.1, -y); });
      overlay.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: 0xffffff })));
    }
    host.invalidate();
  }
  s.redraw = drawOverlay;
  s.restyle = () => { layer?.setYears(s.years); layer?.setMonth(s.month); host.invalidate(); };

  const off = ctx.store.subscribe(() => {
    if (!layer || ctx.store.state.doc.plants !== lastPlants) { lastPlants = ctx.store.state.doc.plants; rebuild(); }
  });
  lastPlants = ctx.store.state.doc.plants;
  rebuild();
  return () => {
    off(); cancelGrow?.(); layer?.dispose(); layer = null;
    s.redraw = null; s.restyle = null;
    host.root.remove(root);
  };
}
