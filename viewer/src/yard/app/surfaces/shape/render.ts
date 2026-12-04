// The Shape surface's drawing code: the graded ghost (heights, overlays, contours, flow), the outline being
// drawn, the selected pad's edges and the wall preview boxes (replaced by the real solids from the worker).
// Imported dynamically by layer.ts so three, the kernel and the solids client stay out of the first load.
// The preview runs on the main thread (a recorded deviation from spec 4.2 and 6.4, ADR 0029 M3-11b notes);
// everything it shows is a preview until the engine's checks.json is current.
import * as THREE from "three";
import type { Doc } from "../../../doc/document.ts";
import { easeLevel, EASE_MS, type Pt } from "../../../interact/shape.ts";
import { contourSegments, cutFillOverlay, flowArrows, pickInterval, slopeOverlay } from "../../../kernel/overlays.ts";
import { absoluteGround, gradePreview, terrainGrid, type GradePreview } from "../../../kernel/preview.ts";
import { sampleBilinear } from "../../../kernel/raster.ts";
import { specsFromDoc } from "../../../kernel/specs.ts";
import type { TerraceSpec } from "../../../kernel/stamps.ts";
import { arrowPositions, contourPositions, lineGeometry } from "../../../render/overlay-lines.ts";
import { wallPose, WALL_THICKNESS_M } from "../../../render/wall-pose.ts";
import { WallSolids } from "../../../render/wall-solids.ts";
import type { Ground, SceneHost } from "../../surface.ts";
import type { Overlay, Override } from "./session.ts";

export interface ShapeInput {
  doc: Doc;
  active: string | null;
  override: Override | null;
  pending: Pt[] | null;
  selected: string | null;
  /** False while a path, berm or steps line is being drawn, so the preview does not close it. */
  pendingClosed: boolean;
  overlay: Overlay;
  contours: boolean;
  flow: boolean;
  /** The engine's wall heights (m) by `<id>:e<i>`, when its numbers are current for this design. */
  engineWalls: Map<string, number> | null;
  /** True for a committed change (ease it, build the real wall solids); false while a handle is dragged. */
  committed: boolean;
}

export interface ShapeDraw { update(input: ShapeInput): GradePreview | null; dispose(): void }

const mm = (v: number): number => Math.round(v * 1000);
const reduced = (): boolean => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

export function createShapeDraw(host: SceneHost, ground: Ground): ShapeDraw {
  const t = ground.terrain;
  const g = terrainGrid(t);
  const h0 = ground.origin.h;
  const existing = absoluteGround(t, h0);
  const sigma = ground.sigmaV;
  const group = new THREE.Group();
  group.name = "yard-shape";
  host.root.add(group);
  const solids = new WallSolids();
  const solidCache = new Map<string, Promise<THREE.BufferGeometry>>();
  const lineMaterial = (color: number) => new THREE.LineBasicMaterial({ color });
  const materials = {
    contour: lineMaterial(0x6b5a3a), flow: lineMaterial(0x1f6fb2), wall: lineMaterial(0xb03a2e), slope: lineMaterial(0x2e8b57), pending: lineMaterial(0x111111),
  };
  const solidMaterial = new THREE.MeshStandardMaterial({ color: 0xb9b2a5 });
  const boxMaterial = new THREE.MeshStandardMaterial({ color: 0xb9b2a5, transparent: true, opacity: 0.55 });
  const segments = (positions: Float32Array, material: THREE.LineBasicMaterial): THREE.LineSegments => {
    const mesh = new THREE.LineSegments(lineGeometry(positions), material);
    mesh.frustumCulled = false;
    return mesh;
  };
  let dynamic: THREE.Object3D[] = []; // rebuilt every update
  const clearDynamic = (): void => {
    for (const o of dynamic) {
      group.remove(o);
      if (!o.userData.cached) o.traverse((c) => { (c as THREE.Mesh).geometry?.dispose?.(); }); // a worker solid is shared by its cache key
    }
    dynamic = [];
  };
  const shown = Float32Array.from(t.z);
  let ease: { from: Float32Array; to: Float32Array; start: number } | null = null;
  let token = 0;
  let frame = 0;
  const canvas = (): HTMLElement | null => document.querySelector("canvas.yard-viewport-canvas");

  const applyHeights = (): void => { ground.gpuTerrain.setHeights(shown); host.invalidate(); };
  const stepEase = (): void => {
    frame = 0;
    if (!ease) return;
    const ms = performance.now() - ease.start;
    const done = ms >= EASE_MS;
    for (let i = 0; i < shown.length; i++) shown[i] = easeLevel(ease.from[i]!, ease.to[i]!, ms);
    applyHeights();
    if (done) ease = null;
    else frame = requestAnimationFrame(stepEase);
  };
  const setTarget = (to: Float32Array, animate: boolean): void => {
    if (frame) { cancelAnimationFrame(frame); frame = 0; }
    ease = null;
    if (animate && !reduced()) {
      ease = { from: Float32Array.from(shown), to, start: performance.now() };
      frame = requestAnimationFrame(stepEase);
      return;
    }
    shown.set(to);
    applyHeights();
  };

  const update = (input: ShapeInput): GradePreview | null => {
    clearDynamic();
    token++;
    const mine = token;
    let preview: GradePreview | null = null;
    let terraces: TerraceSpec[] = [];
    if (input.active !== null) {
      let specs = specsFromDoc(input.doc, input.active, [ground.origin.e, ground.origin.n]);
      if (input.override) specs = specs.map((s) => ("ring" in s && s.id === input.override!.id ? { ...s, level_m: input.override!.level } : s));
      terraces = specs.filter((s): s is TerraceSpec => "ring" in s);
      preview = specs.length ? gradePreview({ existing, grid: g, specs }) : null;
    }
    const design = preview?.design ?? existing;
    const target = new Float32Array(design.length);
    for (let i = 0; i < target.length; i++) target[i] = design[i]! - h0; // NaN stays NaN, as the terrain's own
    setTarget(preview ? target : Float32Array.from(t.z), input.committed);
    const local = new Float64Array(design.length);
    for (let i = 0; i < local.length; i++) local[i] = design[i]! - h0;

    // overlays: slope and dig/fill are exclusive; both are read from the design surface
    let overlay: Overlay = input.overlay;
    if (overlay === "cutfill" && (sigma === null || !preview)) overlay = "none";
    const rgba = overlay === "slope" ? slopeOverlay(design, g, t.status, t.deriveStatus)
      : overlay === "cutfill" ? cutFillOverlay(existing, design, preview!.role, sigma!, g) : null;
    ground.gpuTerrain.setOverlay(rgba);

    let contourCount = 0;
    let arrowCount = 0;
    if (input.contours && sigma !== null) {
      const interval = pickInterval(sigma);
      if (interval !== null) {
        const segs = contourSegments(design, g, interval, sigma).map((s) => ({ ...s, level: s.level - h0 }));
        contourCount = segs.length;
        const lines = segments(contourPositions(segs), materials.contour);
        group.add(lines); dynamic.push(lines);
      }
    }
    if (input.flow && sigma !== null) {
      const arrows = flowArrows(design, g, Math.max(1, Math.round(2 / g.cell)), sigma);
      arrowCount = arrows.length;
      const lines = segments(arrowPositions(local, g, arrows, 1.0), materials.flow);
      group.add(lines); dynamic.push(lines);
    }

    const zLocal = Float64Array.from(t.z);
    const lift = (x: number, y: number): number => { const z = sampleBilinear(zLocal, g, x, y); return (Number.isFinite(z) ? z : 0) + 0.08; };
    const openLine = (pts: Pt[], material: THREE.LineBasicMaterial): void => {
      if (pts.length < 2) return;
      const flat: number[] = [];
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i]!, b = pts[i + 1]!;
        flat.push(a[0], lift(a[0], a[1]), -a[1], b[0], lift(b[0], b[1]), -b[1]);
      }
      const lines = segments(Float32Array.from(flat), material);
      group.add(lines); dynamic.push(lines);
    };
    if (input.pending && input.pending.length >= 2) {
      const pts = input.pending.map(([e, n]) => [e - ground.origin.e, n - ground.origin.n] as Pt);
      if (input.pendingClosed) {
        const flat: number[] = [];
        for (let i = 0; i < pts.length; i++) { const a = pts[i]!, b = pts[(i + 1) % pts.length]!; flat.push(a[0], lift(a[0], a[1]), -a[1], b[0], lift(b[0], b[1]), -b[1]); }
        const lines = segments(Float32Array.from(flat), materials.pending);
        group.add(lines); dynamic.push(lines);
      } else openLine(pts, materials.pending);
    }
    if (input.active !== null)
      for (const s of input.doc.stamps) {
        if (s.option !== input.active || s.kind === "terrace" || s.geometry_projected.type !== "LineString") continue;
        const pts = s.geometry_projected.coordinates.map(([e, n]) => [e - ground.origin.e, n - ground.origin.n] as Pt);
        openLine(pts, s.kind === "berm" ? materials.slope : s.kind === "steps" ? materials.wall : materials.pending);
      }

    // the selected pad's edges: walls in red, gentle slopes in green
    const selected = terraces.find((s) => s.id === input.selected);
    if (selected) {
      const wallEdges: number[] = [], slopeEdges: number[] = [];
      const edges = selected.edges ?? "w".repeat(selected.ring.length);
      const y = selected.level_m - h0 + 0.1;
      for (let i = 0; i < selected.ring.length; i++) {
        const a = selected.ring[i]!, b = selected.ring[(i + 1) % selected.ring.length]!;
        (edges[i] === "w" ? wallEdges : slopeEdges).push(a[0], y, -a[1], b[0], y, -b[1]);
      }
      for (const [flat, material] of [[wallEdges, materials.wall], [slopeEdges, materials.slope]] as const) {
        if (!flat.length) continue;
        const lines = segments(Float32Array.from(flat), material);
        group.add(lines); dynamic.push(lines);
      }
    }

    // walls: a preview box per wall edge now; the real solid replaces it when the worker answers
    let solidCount = 0;
    if (preview)
      for (const [id, w] of preview.walls) {
        const h = input.engineWalls?.get(id) ?? w.maxHeight;
        if (h === null || h === undefined || h < 0.01) continue;
        const [sid, edge] = id.split(":e");
        const pad = terraces.find((s) => s.id === sid);
        if (!pad) continue;
        const i = Number(edge);
        const a = pad.ring[i]!, b = pad.ring[(i + 1) % pad.ring.length]!;
        const groundMid = sampleBilinear(existing, g, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
        const top = (Number.isFinite(groundMid) ? Math.max(pad.level_m, groundMid) : pad.level_m) - h0;
        const pose = wallPose(a, b, top - h);
        const box = new THREE.Mesh(new THREE.BoxGeometry(pose.length, h, WALL_THICKNESS_M), boxMaterial);
        box.position.set(pose.position[0], pose.position[1] + h / 2, pose.position[2]);
        box.rotation.y = pose.rotationY;
        group.add(box); dynamic.push(box);
        if (!input.committed) continue;
        const key = `${mm(pose.length)}|${mm(h)}`;
        let promise = solidCache.get(key);
        if (!promise) { promise = solids.wall(pose.length, WALL_THICKNESS_M, h).then((s) => s.geometry); solidCache.set(key, promise); }
        void promise.then((geometry) => {
          if (mine !== token) return;
          const mesh = new THREE.Mesh(geometry, solidMaterial); // the solid is z-up: length x, thickness y, height z
          mesh.rotation.x = -Math.PI / 2;
          mesh.position.set(-pose.length / 2, 0, WALL_THICKNESS_M / 2);
          const holder = new THREE.Group();
          holder.add(mesh);
          holder.userData.cached = true;
          holder.position.set(pose.position[0], pose.position[1], pose.position[2]);
          holder.rotation.y = pose.rotationY;
          group.remove(box); box.geometry.dispose(); dynamic = dynamic.filter((o) => o !== box);
          group.add(holder); dynamic.push(holder);
          solidCount++;
          const el = canvas();
          if (el) el.dataset.wallSolids = String(solidCount);
          host.invalidate();
        }, (error: unknown) => {
          solidCache.delete(key);
          const el = canvas();
          if (el) el.dataset.wallSolidsError = error instanceof Error ? error.message : String(error);
        });
      }
    const el = canvas();
    if (el) {
      el.dataset.overlay = overlay;
      el.dataset.sigmaV = sigma === null ? "unknown" : String(sigma);
      el.dataset.contours = String(contourCount);
      el.dataset.flowArrows = String(arrowCount);
      if (!input.committed || solidCount === 0) el.dataset.wallSolids = el.dataset.wallSolids && input.committed ? el.dataset.wallSolids : "0";
    }
    host.invalidate();
    return preview;
  };

  return {
    update,
    dispose() {
      token++;
      if (frame) cancelAnimationFrame(frame);
      clearDynamic();
      ground.gpuTerrain.setHeights(t.z);
      ground.gpuTerrain.setOverlay(null);
      for (const p of solidCache.values()) void p.then((geometry) => { geometry.dispose(); }, () => undefined);
      solidCache.clear();
      solids.dispose();
      for (const m of Object.values(materials)) m.dispose();
      solidMaterial.dispose(); boxMaterial.dispose();
      host.root.remove(group);
      host.invalidate();
    },
  };
}
