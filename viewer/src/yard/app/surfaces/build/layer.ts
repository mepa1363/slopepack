// Build scene layer: the placed objects of the active option (rebuilt only when the document changes),
// the ghost outline and the handles of the selected object. The heavy builders load lazily.
import * as THREE from "three/webgpu";
import type { AppContext, SceneHost } from "../../surface.ts";
import { animatePlacement, prefersReducedMotion } from "../../../render/juice.ts";
import type { FrameLoop } from "../../../render/loop.ts";
import { getSpec } from "../../../render/materials/registry.ts";
import { OBJECT_DEFAULTS } from "../../../catalog/defaults.ts";
import { activeOption } from "./controller.ts";
import { buildSession } from "./session.ts";
import { toLocal } from "./ground.ts";

const GHOST_COLOUR = 0xffffff;
const HANDLE_COLOUR = 0xffd24a;
const GROUND_RETRY_MS = 250;
const GROUND_RETRIES = 80;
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

/** The WebGPU renderer draws no `LineLoop`: close each one into a `Line` (the Studio builders use loops for outlines). */
function closeLoops(root: THREE.Object3D): void {
  const loops: THREE.LineLoop[] = [];
  root.traverse((o) => { if ((o as THREE.LineLoop).isLineLoop) loops.push(o as THREE.LineLoop); });
  for (const loop of loops) {
    const pos = loop.geometry.getAttribute("position");
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i < pos.count; i++) pts.push(new THREE.Vector3().fromBufferAttribute(pos, i));
    if (pts.length > 0) pts.push(pts[0].clone());
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), loop.material);
    line.position.copy(loop.position); line.quaternion.copy(loop.quaternion); line.scale.copy(loop.scale);
    line.userData = loop.userData;
    loop.geometry.dispose();
    loop.parent?.add(line);
    loop.parent?.remove(loop);
  }
}

interface Instance { at: THREE.Vector3; scale: THREE.Vector3; turn: number }
interface Part { kind: string; name: string; geometry: THREE.BufferGeometry; unlit?: boolean }
type ParamBag = Record<string, { value: number | boolean | string }>;

function num(params: ParamBag, name: string, fallback: number): number {
  const v = params[name]?.value;
  return typeof v === "number" && Number.isFinite(v) ? v : fallback;
}
const fallback = (kind: "fence" | "pergola" | "fire_pit", name: string): number => {
  const v = OBJECT_DEFAULTS[kind][name];
  return typeof v === "number" ? v : 0;
};
const lambert = (kind: string, side: THREE.Side): THREE.MeshLambertMaterial =>
  new THREE.MeshLambertMaterial({ color: getSpec(kind, "stylized").base, side });

function addInstances(group: THREE.Group, name: string, kind: string, items: Instance[], segments: number | null): void {
  if (items.length === 0) return;
  const geometry = segments == null ? new THREE.BoxGeometry(1, 1, 1) : new THREE.CylinderGeometry(1, 1, 1, segments);
  const mesh = new THREE.InstancedMesh(geometry, lambert(kind, THREE.FrontSide), items.length);
  mesh.name = name;
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 1, 0);
  items.forEach((item, i) => mesh.setMatrixAt(i, m.compose(item.at, q.setFromAxisAngle(up, item.turn), item.scale)));
  mesh.instanceMatrix.needsUpdate = true;
  group.add(mesh);
}

function addParts(group: THREE.Group, parts: Part[], flame: number): void {
  for (const part of parts) {
    const material = part.unlit ? new THREE.MeshBasicMaterial({ color: flame }) : lambert(part.kind, THREE.DoubleSide);
    const mesh = new THREE.Mesh(part.geometry, material);
    mesh.name = part.name;
    group.add(mesh);
  }
}

function objectGroup(id: string, kind: string): THREE.Group {
  const g = new THREE.Group();
  g.name = kind;
  g.userData.objectId = id;
  g.userData.objectKind = kind;
  return g;
}

/** Remove everything in `g` and free its geometry and materials. */
const own = <T extends THREE.Object3D>(o: T): T => { o.userData.ownGeometry = true; return o; };
function clear(g: THREE.Object3D, shared = false): void {
  for (const c of [...g.children]) {
    g.remove(c);
    c.traverse((o) => {
      const m = o as THREE.Mesh;
      if (shared) { if (m.userData.ownGeometry) m.geometry.dispose(); return; } // shared resources are freed once, on unmount
      m.geometry?.dispose?.();
      const mat = m.material as THREE.Material | THREE.Material[] | undefined;
      if (Array.isArray(mat)) mat.forEach((x) => x.dispose()); else mat?.dispose?.();
    });
  }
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
  // Overlay resources are made once: a pointer move only builds a new line geometry.
  const ghostMat = new THREE.LineBasicMaterial({ color: GHOST_COLOUR });
  const handleMat = new THREE.MeshBasicMaterial({ color: HANDLE_COLOUR });
  const ringMat = new THREE.LineBasicMaterial({ color: HANDLE_COLOUR });
  const dot = new THREE.SphereGeometry(0.16, 10, 8);
  let lastDoc: unknown = null;
  let cancelPop: (() => void) | null = null;
  let generation = 0;
  let disposed = false;
  let drawnWithGround = false;

  async function rebuildObjects(): Promise<void> {
    const ground = session.ground;
    if (!ground) return;
    const mine = ++generation;
    const doc = ctx.store.state.doc;
    const [{ toLocalObjects, buildObjects }, fence, pergola, pit] = await Promise.all([
      import("../../../../studio/objects3d.ts"),
      import("../../../scene/builders/fence.ts"),
      import("../../../scene/builders/pergola.ts"),
      import("../../../scene/builders/firepit.ts"),
    ]);
    if (disposed || mine !== generation) return; // a newer rebuild owns the scene
    drawnWithGround = true;
    const slot = activeOption(ctx.store);
    const supported = new Set(["deck", "pergola", "fire_pit", "planting", "fence"]);
    const local = toLocalObjects(doc.objects.filter((o) => supported.has(o.kind)), ground.origin, slot);
    const heightAt = (x: number, y: number): number => ground.height(x, y);
    // Deck and planting still come from the studio group, which draws the deck with the deck builder.
    // Fence, pergola and fire pit are drawn here so their builders stay out of the studio scene chunk.
    const built = buildObjects(local.filter((o) => o.kind === "deck" || o.kind === "planting"), heightAt, { selected: null, floors: {} });
    for (const o of local) {
      const params = o.params as ParamBag;
      if (o.kind === "fence" && o.line) {
        const fenceInput = {
          line: o.line, height: num(params, "height_m", fallback("fence", "height_m")),
          follow: params.follow?.value === "step" ? "step" as const : "rake" as const,
          panelM: num(params, "panel_m", fence.FENCE_PANEL_M),
        };
        const layout = fence.fenceLayout(fenceInput, heightAt);
        const made = fence.buildFence(fenceInput, layout);
        const g = objectGroup(o.id, o.kind);
        addParts(g, made.parts, 0);
        addInstances(g, "posts", "timber", made.posts, 5);
        built.group.add(g);
      } else if (o.kind === "pergola" && o.ring) {
        const pergolaInput = {
          ring: o.ring, headingDeg: o.heading_deg,
          height: num(params, "height_m", fallback("pergola", "height_m")),
          postSpacing: num(params, "post_spacing_m", fallback("pergola", "post_spacing_m")),
        };
        const layout = pergola.pergolaLayout(pergolaInput, heightAt);
        const made = pergola.buildPergola(pergolaInput, layout);
        const g = objectGroup(o.id, o.kind);
        addInstances(g, "posts", "pergola", made.posts, 6);
        addInstances(g, "beams", "pergola", made.beams, null);
        addInstances(g, "rafters", "pergola", made.rafters, null);
        built.group.add(g);
      } else if (o.kind === "fire_pit" && o.ring && o.ring.length > 0) {
        const centre: [number, number] = [
          o.ring.reduce((s, p) => s + p[0], 0) / o.ring.length,
          o.ring.reduce((s, p) => s + p[1], 0) / o.ring.length,
        ];
        const layout = pit.pitLayout({ centre, diameter: num(params, "diameter_m", fallback("fire_pit", "diameter_m")) }, heightAt);
        const g = objectGroup(o.id, o.kind);
        addParts(g, pit.buildPit(layout).parts, pit.FLAME_COLOUR);
        built.group.add(g);
      }
    }
    closeLoops(built.group);
    cancelPop?.(); cancelPop = null;
    clear(objects);
    objects.add(built.group);
    const id = session.lastPlaced;
    if (id) {
      session.lastPlaced = null;
      const g = built.group.children.find((c) => c.userData.objectId === id);
      const o = doc.objects.find((x) => x.id === id);
      if (g && o) {
        // pivot the pop about the object's own centre, not the origin of the scene
        const rotate = session.ctl.handles(id).find((h) => h.type === "rotate");
        const [cx, cy] = toLocal(ground, rotate?.at ?? [ground.origin.e, ground.origin.n]);
        const pivot = new THREE.Group();
        pivot.position.copy(toThree(cx, cy, ground.height(cx, cy)));
        g.position.sub(pivot.position);
        built.group.remove(g);
        pivot.add(g);
        built.group.add(pivot);
        cancelPop = animatePlacement(loop, (k) => { pivot.scale.setScalar(k); }, reduced);
      }
    }
    host.invalidate();
  }

  function drawOverlay(): void {
    clear(overlay, true);
    const ground = session.ground;
    if (!ground) return;
    const ring = session.ctl.ghostFootprint();
    if (ring) {
      const pts = ring.map((p) => { const [x, y] = toLocal(ground, p); return toThree(x, y, ground.height(x, y) + 0.1); });
      overlay.add(own(new THREE.Line(new THREE.BufferGeometry().setFromPoints([...pts, pts[0]]), ghostMat))); // Line, not LineLoop: the WebGPU renderer has no LineLoop
    }
    const id = ctx.store.state.selection[0];
    if (id && ctx.store.state.doc.objects.some((o) => o.id === id && o.option === activeOption(ctx.store))) {
      for (const h of session.ctl.handles(id)) {
        const [x, y] = toLocal(ground, h.at);
        if (h.type === "rotate") {
          const pts = Array.from({ length: 48 }, (_, i) => {
            const a = (2 * Math.PI * i) / 48;
            const px = x + h.radius * Math.cos(a), py = y + h.radius * Math.sin(a);
            return toThree(px, py, ground.height(px, py) + 0.1);
          });
          overlay.add(own(new THREE.Line(new THREE.BufferGeometry().setFromPoints([...pts, pts[0]]), ringMat)));
        } else {
          const m = new THREE.Mesh(dot, handleMat);
          m.position.copy(toThree(x, y, ground.height(x, y) + 0.35));
          overlay.add(m);
        }
      }
    }
    host.invalidate();
  }
  session.redraw = drawOverlay;

  const retry = (n: number): void => {
    if (disposed || drawnWithGround) return;
    if (session.ground) { void rebuildObjects().catch((e) => console.warn("could not draw the objects", e)); drawOverlay(); return; }
    if (n < GROUND_RETRIES) setTimeout(() => { retry(n + 1); }, GROUND_RETRY_MS);
  };

  const off = ctx.store.subscribe(() => {
    const s = ctx.store.state;
    if (s.doc !== lastDoc) {
      lastDoc = s.doc;
      void rebuildObjects().catch((e) => console.warn("could not draw the objects", e));
    }
    drawOverlay();
  });
  lastDoc = ctx.store.state.doc;
  retry(0);

  return () => {
    disposed = true;
    off();
    cancelPop?.();
    session.redraw = null;
    clear(objects); clear(overlay, true);
    ghostMat.dispose(); handleMat.dispose(); ringMat.dispose(); dot.dispose();
    host.root.remove(layer);
  };
}
