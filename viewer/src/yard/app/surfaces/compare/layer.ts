// The compare scene layer (SURF-compare): a gold outline for the pending chat change (the ghost) and a blue
// one for the document the history scrubber is showing. Redrawn only when one of them changes.
import { BufferAttribute, BufferGeometry, Group, LineBasicMaterial, LineSegments } from "three/webgpu";
import type { Doc } from "../../../doc/document.ts";
import type { AppContext, SceneHost } from "../../surface.ts";
import { stateFor } from "./compare-state.ts";
import { heightAt } from "../../../interact/measure.ts";
import { ghostSegments, outlineSegments, type GroundHeight } from "./plan.ts";

const LIFT = 0.05;
const GHOST = 0xd9a520;
const PREVIEW = 0x4a6f8a;

export function mountCompareLayer(host: SceneHost, ctx: AppContext): () => void {
  const layer = new Group();
  layer.name = "yard-layer-compare";
  host.root.add(layer);
  const { store } = ctx;
  const st = stateFor(store);
  let drawn = false;
  let seen: { doc: Doc; ghost: unknown; preview: Doc | null } | null = null;
  const clear = (): void => {
    for (const child of [...layer.children]) {
      const line = child as LineSegments;
      line.geometry.dispose();
      (line.material as LineBasicMaterial).dispose();
      layer.remove(line);
    }
  };
  const add = (positions: Float32Array, color: number): void => {
    if (positions.length === 0) return;
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new BufferAttribute(positions, 3));
    layer.add(new LineSegments(geometry, new LineBasicMaterial({ color })));
  };
  const redraw = (): void => {
    const ghost = st.ghost();
    const preview = st.preview();
    const doc = store.state.doc;
    if (seen && seen.doc === doc && seen.ghost === ghost && seen.preview === preview) return;
    seen = { doc, ghost, preview };
    if (!drawn && ghost === null && preview === null) return;
    clear();
    const origin: [number, number] = [ctx.ground.origin.e, ctx.ground.origin.n]; // drawn on the measured terrain
    const ground: GroundHeight = (x, north) => { const s = heightAt(ctx.ground.terrain, x, north); return typeof s === "object" ? s.h : null; };
    if (preview) {
      const all = new Set([...preview.features, ...preview.objects, ...preview.stamps, ...preview.plants].map((i) => i.id));
      add(outlineSegments(preview, all, origin, LIFT, ground), PREVIEW);
    }
    if (ghost) add(ghostSegments(ghost, origin, LIFT * 2, ground), GHOST);
    drawn = layer.children.length > 0;
    host.invalidate();
  };
  const offs = [store.subscribe(redraw), st.subscribe(redraw)];
  return () => {
    for (const off of offs) off();
    clear();
    host.root.remove(layer);
  };
}
