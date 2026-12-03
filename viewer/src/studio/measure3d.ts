// M2-15: the Studio measure tool's state (two clicks, then a result) and its on-ground markers.
// No Solid here: this is first-frame code. The readout (Solid, TruthChip) is the lazy yard-hud chunk.
import { BufferGeometry, Float32BufferAttribute, Group, Line, LineBasicMaterial, Points, PointsMaterial, Sprite, Vector3 } from "three";
import type { Measurement, Pt } from "../yard/interact/measure.ts";

export interface GroundHit { x: number; y: number; h: number }
export interface MeasureState { active: boolean; a: GroundHit | null; b: GroundHit | null; result: Measurement | null }

export interface MeasureTool {
  readonly state: MeasureState;
  toggle(): void;
  click(hit: GroundHit): void;
  cancel(): void;
}

export function createMeasureTool(o: { measure: (a: Pt, b: Pt) => Measurement; onChange: (s: MeasureState) => void }): MeasureTool {
  const state: MeasureState = { active: false, a: null, b: null, result: null };
  const clear = () => { state.a = null; state.b = null; state.result = null; };
  return {
    state,
    toggle() { state.active = !state.active; if (!state.active) clear(); o.onChange(state); },
    click(hit) {
      if (!state.active) return;
      if (state.a && !state.b) { // the second click
        state.b = hit;
        state.result = o.measure({ x: state.a.x, y: state.a.y }, { x: hit.x, y: hit.y });
      } else { clear(); state.a = hit; } // the first click, or a third one that starts again
      o.onChange(state);
    },
    cancel() { state.active = false; clear(); o.onChange(state); },
  };
}

/** Two dots and the line between them, drawn over everything (data space: x east, y up, z = -north). */
export function buildMeasureOverlay(a: GroundHit, b: GroundHit | null): Group {
  const group = new Group();
  const at = (p: GroundHit) => new Vector3(p.x, p.h + 0.05, -p.y);
  const pts = b ? [a, b] : [a];
  const dots = new BufferGeometry();
  dots.setAttribute("position", new Float32BufferAttribute(pts.flatMap(p => at(p).toArray()), 3));
  const points = new Points(dots, new PointsMaterial({ color: 0xe8590c, size: 10, sizeAttenuation: false, depthTest: false }));
  points.renderOrder = 10;
  group.add(points);
  if (b) {
    const line = new Line(new BufferGeometry().setFromPoints([at(a), at(b)]), new LineBasicMaterial({ color: 0xe8590c, depthTest: false }));
    line.renderOrder = 10;
    group.add(line);
  }
  return group;
}

export function disposeOverlay(group: Group): void {
  group.traverse(o => {
    if (o instanceof Sprite) { o.material.dispose(); return; } // its geometry is shared
    if (o instanceof Points || o instanceof Line) { o.geometry.dispose(); (o.material as { dispose(): void }).dispose(); }
  });
  group.removeFromParent();
}
