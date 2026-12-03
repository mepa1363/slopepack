// Build scene layer: the placed objects (rebuilt only when the document changes), the ghost outline
// and the handles of the selected object. The heavy builders load lazily on the first object.
import * as THREE from "three/webgpu";
import type { AppContext, SceneHost } from "../../surface.ts";
import { animatePlacement, prefersReducedMotion } from "../../../render/juice.ts";
import type { FrameLoop } from "../../../render/loop.ts";
import { buildSession } from "./session.ts";
import { toLocal } from "./ground.ts";

const GHOST_COLOUR = 0xffffff;
const HANDLE_COLOUR = 0xffd24a;
const toThree = (x: number, y: number, h: number): THREE.Vector3 => new THREE.Vector3(x, h, -y);

/** The part of FrameLoop the juice curves use, driven by requestAnimationFrame and the host's invalidate. */
function tweenLoop(host: SceneHost): FrameLoop {
  return {
    invalidate: () => host.invalidate(),
    tween(step: (now: number) => boolean) {
      let on = true, raf = 0;
      const tick = (now: number): void => {
        if (!on) return;
        const more = step(now);
        host.invalidate();
        if (more) raf = requestAnimationFrame(tick); else on = false;
      };
      raf = requestAnimationFrame(tick);
      return () => { on = false; cancelAnimationFrame(raf); };
    },
  } as unknown as FrameLoop;
}

export function buildLayer(host: SceneHost, ctx: AppContext): () => void {
  const session = buildSession(ctx);
  const layer = new THREE.Group();
  layer.name = "yard-layer-build";
  const objects = new THREE.Group();
  const overlay = new THREE.Group();
  layer.add(objects, overlay);
  host.root.add(layer);
  const loop = tweenLoop(host);
  const reduced = prefersReducedMotion(typeof matchMedia === "function" ? matchMedia : undefined);
  let lastDoc: unknown = null;
  let lastSelection: unknown = null;
  let cancelPop: (() => void) | null = null;
  let disposed = false;

  const clear = (g: THREE.Group): void => {
    for (const c of [...g.children]) {
      g.remove(c);
      c.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose?.();
      });
    }
  };

  async function rebuildObjects(): Promise<void> {
    const ground = session.ground;
    if (!ground) return;
    const doc = ctx.store.state.doc;
    const { toLocalObjects, buildObjects } = await import("../../../../studio/objects3d.ts");
    if (disposed || doc !== ctx.store.state.doc) return;
    const origin = ground.origin;
    const slots = (["A", "B", "C"] as const).filter((s) => s in doc.options);
    const supported = new Set(["deck", "pergola", "fire_pit", "planting", "fence"]);
    const shown = doc.objects.filter((o) => supported.has(o.kind));
    const local = slots.flatMap((s) => toLocalObjects(shown, origin, s));
    const built = buildObjects(local, (x, y) => ground.height(x, y), { selected: ctx.store.state.selection[0] ?? null, floors: {} });
    clear(objects);
    objects.add(built.group);
    const id = session.lastPlaced;
    if (id) {
      session.lastPlaced = null;
      const g = built.group.children.find((c) => c.userData.objectId === id);
      if (g) {
        cancelPop?.();
        cancelPop = animatePlacement(loop, (k) => { g.scale.setScalar(k); }, reduced);
      }
    }
    host.invalidate();
  }

  function drawOverlay(): void {
    clear(overlay);
    const ground = session.ground;
    if (!ground) return;
    const ring = session.ctl.ghostFootprint();
    if (ring) {
      const pts = ring.map((p) => { const [x, y] = toLocal(ground, p); return toThree(x, y, ground.height(x, y) + 0.1); });
      overlay.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: GHOST_COLOUR })));
    }
    const id = ctx.store.state.selection[0];
    if (id && ctx.store.state.doc.objects.some((o) => o.id === id)) {
      for (const h of session.ctl.handles(id)) {
        const [x, y] = toLocal(ground, h.at);
        const m = new THREE.Mesh(new THREE.SphereGeometry(0.16, 10, 8), new THREE.MeshBasicMaterial({ color: HANDLE_COLOUR }));
        m.position.copy(toThree(x, y, ground.height(x, y) + 0.35));
        overlay.add(m);
      }
    }
    host.invalidate();
  }
  session.redraw = drawOverlay;

  const off = ctx.store.subscribe(() => {
    const s = ctx.store.state;
    if (s.doc !== lastDoc || s.selection !== lastSelection) {
      const docChanged = s.doc !== lastDoc;
      lastDoc = s.doc; lastSelection = s.selection;
      void rebuildObjects().catch((e) => console.warn("could not draw the objects", e));
      if (!docChanged) drawOverlay();
    }
    drawOverlay();
  });
  void rebuildObjects().catch((e) => console.warn("could not draw the objects", e));

  return () => {
    disposed = true;
    off();
    cancelPop?.();
    session.redraw = null;
    clear(objects); clear(overlay);
    host.root.remove(layer);
  };
}
