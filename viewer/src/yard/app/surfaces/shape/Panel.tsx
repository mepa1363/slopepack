// The Shape panel: pick the level terrace or the rough sketch, set a terrace's level and edges, choose what
// to show on the ground, and read the numbers: previews until the engine's check is current for this very design.
// Strings: hud/copy.ts. The engine's own sentences are shown as written.
import { createMemo, createSignal, For, onCleanup, Show } from "solid-js";
import { TruthChip } from "../../../hud/TruthChip.tsx";
import * as copy from "../../../hud/copy.ts";
import { height2 } from "../../../hud/format.ts";
import { shapeNumbers } from "../../../hud/shape-chips.ts";
import { checksApi, activeProjectId } from "../../../engine/checks.ts";
import { edgeNames, edgesOp, LevelDrag, levelStepOp, mintId, today } from "../../../interact/shape.ts";
import type { Stamp } from "../../../../studio/types.ts";
import type { AppContext } from "../../surface.ts";
import { BRUSH_RADII, BRUSH_STRENGTHS, currentEngine, sessionOf } from "./session.ts";
import { BRUSH_TOOL, finishPad, PAD_TOOL, padTool } from "./tools.ts";
import "./shape.css";

const LEVEL_PX_M = 0.01; // one pixel of the drag strip is a centimetre

export function Panel(props: { ctx: AppContext }) {
  const { store } = props.ctx;
  const session = sessionOf(store);
  const [tick, bump] = createSignal(0);
  const refresh = (): void => { bump((n) => n + 1); };
  onCleanup(store.subscribe(refresh));
  onCleanup(session.subscribe(refresh));
  const live = () => { tick(); return session; };
  const tool = (): string | null => { tick(); return store.state.tool; };
  const active = (): string | null => { tick(); return store.state.active; };
  const pads = createMemo((): Stamp[] => { tick(); const a = store.state.active; return store.state.doc.stamps.filter((s) => s.option === a); });
  // read from the store at the moment of use: two quick clicks must not act on a stale pad
  const padsNow = (): Stamp[] => store.state.doc.stamps.filter((s) => s.option === store.state.active);
  const selected = (): Stamp | null => { tick(); const id = store.state.selection[0]; const all = padsNow(); return all.find((s) => s.id === id) ?? all[0] ?? null; };
  const selectedId = createMemo((): string | null => selected()?.id ?? null);
  const meta = () => ({ at: today(), opId: mintId() });
  const level = (s: Stamp): number => (tick(), session.override?.id === s.id ? session.override.level : Number(s.params.level_m.value));
  const ring = (s: Stamp): [number, number][] => s.geometry_projected.coordinates[0]!.slice(0, -1) as [number, number][];
  const dispatch = (op: unknown): void => {
    try { store.dispatch(op); session.message = null; } catch (error) { if (!(error instanceof Error)) throw error; session.message = error.message; }
    session.requestPreview(); session.notify();
  };

  // level handle: a drag is one undo step (the ghost follows; the document sees the end)
  let drag: LevelDrag | null = null;
  let dragFrom = 0;
  const startDrag = (e: PointerEvent, s: Stamp): void => {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag = new LevelDrag(Number(s.params.level_m.value), { id: s.id, at: today(), mintId });
    dragFrom = e.clientY;
  };
  const moveDrag = (e: PointerEvent, s: Stamp): void => {
    if (!drag) return;
    const raw = Number(s.params.level_m.value) + (dragFrom - e.clientY) * LEVEL_PX_M;
    session.override = { id: s.id, level: drag.move(raw) };
    session.requestPreview(); session.notify();
  };
  const endDrag = (): void => {
    const op = drag?.end() ?? null;
    drag = null;
    session.override = null;
    if (op) dispatch(op); else { session.requestPreview(); session.notify(); }
  };
  const onKey = (e: KeyboardEvent, s: Stamp): void => {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    dispatch(levelStepOp(s, e.key === "ArrowUp" ? 1 : -1, meta()));
  };

  const numbers = createMemo(() => {
    tick();
    const engine = currentEngine(store, session);
    return shapeNumbers(session.preview, engine, selected()?.id ?? null);
  });
  const checked = (): boolean => { tick(); return currentEngine(store, session) !== null; };
  const stale = (): boolean => { tick(); return session.engine.reply !== null && !checked() && !session.engine.running; };
  const canCheck = (): boolean => { tick(); return pads().length + store.state.doc.brushes.filter((b) => b.option === store.state.active).length > 0 && !session.engine.running; };

  const projectId = activeProjectId(localStorage) ?? ""; // the project this app mounted on, read once
  const runCheck = async (): Promise<void> => {
    const e = session.engine;
    if (e.running) return;
    e.running = true; e.error = null; session.notify();
    try {
      
      const api = checksApi({ fetchImpl: (url, init) => fetch(url, init), projectId, headers: { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" } });
      store.sync.flush();
      await store.sync.whenIdle();
      if (store.sync.status !== "saved") throw new Error(copy.shapeSaveFirst);
      const doc = store.state.doc;
      const revision = await api.revision();
      await api.runCheck(revision);
      const reply = await api.checks();
      if (store.state.doc !== doc) throw new Error(copy.shapeStaleCheck);
      e.reply = reply;
      e.checkedDoc = doc;
      e.checkedRevision = revision;
    } catch (error) {
      if (!(error instanceof Error)) throw error;
      e.error = error.message;
    } finally {
      e.running = false;
    }
    session.requestPreview(); session.notify();
  };

  const setTool = (id: string): void => { padTool.cancel?.(props.ctx); session.pending = null; store.setTool(id); session.notify(); };
  const choose = (patch: (b: typeof session.brush) => void): void => { patch(session.brush); session.notify(); };
  const overlay = (name: "slope" | "cutfill", on: boolean): void => { session.overlay = on ? name : "none"; session.requestPreview(); session.notify(); };
  const toggle = (name: "contours" | "flow", on: boolean): void => { session[name] = on; session.requestPreview(); session.notify(); };
  const noSigma = (): boolean => session.ground?.sigmaV == null;

  return (
    <div class="shape-panel">
      <Show when={active() !== null} fallback={<p>{copy.shapeNoOption}</p>}>
        <div role="group" aria-label={copy.shapeToolsLabel} class="shape-row">
          <button type="button" aria-pressed={tool() === PAD_TOOL ? "true" : "false"} onClick={() => setTool(PAD_TOOL)}>{copy.shapeToolPad}</button>
          <button type="button" aria-pressed={tool() === BRUSH_TOOL ? "true" : "false"} onClick={() => setTool(BRUSH_TOOL)}>{copy.shapeToolBrush}</button>
        </div>
        <Show when={tool() === PAD_TOOL}>
          <p class="shape-note">{copy.shapePadHint}</p>
          <button type="button" onClick={() => finishPad(props.ctx)}>{copy.shapeFinish}</button>
        </Show>
        <Show when={tool() === BRUSH_TOOL}>
          <p class="shape-note">{copy.shapeBrushHint}</p>
          <div role="group" aria-label={copy.shapeBrushModeLabel} class="shape-row">
            <For each={["raise", "lower"] as const}>{(mode) => (
              <button type="button" aria-pressed={live().brush.mode === mode ? "true" : "false"} onClick={() => choose((b) => { b.mode = mode; })}>{copy.shapeBrushMode(mode)}</button>
            )}</For>
          </div>
          <div role="group" aria-label={copy.shapeRadiusLabel} class="shape-row">
            <For each={[...BRUSH_RADII]}>{(r) => (
              <button type="button" aria-pressed={live().brush.radius === r ? "true" : "false"} onClick={() => choose((b) => { b.radius = r; b.touched.radius = true; })}>{copy.shapeStrengthValue(r)}</button>
            )}</For>
          </div>
          <div role="group" aria-label={copy.shapeStrengthLabel} class="shape-row">
            <For each={[...BRUSH_STRENGTHS]}>{(v) => (
              <button type="button" aria-pressed={live().brush.strength === v ? "true" : "false"} onClick={() => choose((b) => { b.strength = v; b.touched.strength = true; })}>{copy.shapeStrengthValue(v)}</button>
            )}</For>
          </div>
        </Show>

        <Show when={pads().length > 0}>
          <div role="group" aria-label={copy.shapePadsLabel} class="shape-row">
            <For each={pads()}>{(pad, i) => (
              <button type="button" aria-pressed={selected()?.id === pad.id ? "true" : "false"} onClick={() => store.select([pad.id])}>{copy.shapePadName(i() + 1)}</button>
            )}</For>
          </div>
        </Show>

        <Show when={selectedId()} keyed>{(_id) => { const pad = selected()!; return (
          <>
            <div role="group" aria-label={copy.shapeLevelLabel} class="shape-row" onKeyDown={(e) => onKey(e, selected()!)}>
              <button type="button" aria-label={copy.shapeLevelDown} onClick={() => dispatch(levelStepOp(selected()!, -1, meta()))}>−</button>
              <div class="shape-drag" tabindex="0" role="slider" aria-label={copy.shapeLevelDrag} aria-valuenow={level(pad)}
                onPointerDown={(e) => startDrag(e, selected()!)} onPointerMove={(e) => moveDrag(e, selected()!)} onPointerUp={endDrag} onPointerCancel={endDrag}>
                {copy.shapeLevelReadout(height2(level(pad)))}
              </div>
              <button type="button" aria-label={copy.shapeLevelUp} onClick={() => dispatch(levelStepOp(selected()!, 1, meta()))}>+</button>
            </div>
            <div role="group" aria-label={copy.shapeEdgesLabel} class="shape-row">
              <For each={edgeNames(ring(pad))}>{(name, k) => {
                const wall = (): boolean => { tick(); return String(selected()?.params.edges.value)[k()] === "w"; };
                return (
                  <button type="button" aria-pressed={wall() ? "true" : "false"} onClick={() => dispatch(edgesOp(selected()!, k(), meta()))}>
                    {wall() ? copy.shapeEdgeWall(name) : copy.shapeEdgeSlope(name)}
                  </button>
                );
              }}</For>
            </div>
          </>
        ); }}</Show>

        <div role="group" aria-label={copy.shapeOverlaysLabel} class="shape-row">
          <label><input type="checkbox" checked={live().overlay === "slope"} onChange={(e) => overlay("slope", e.currentTarget.checked)} />{copy.showSteep}</label>
          <label><input type="checkbox" checked={live().overlay === "cutfill"} disabled={noSigma()} onChange={(e) => overlay("cutfill", e.currentTarget.checked)} />{copy.showDigFill}</label>
          <label><input type="checkbox" checked={live().contours} disabled={noSigma()} onChange={(e) => toggle("contours", e.currentTarget.checked)} />{copy.shapeShowContours}</label>
          <label><input type="checkbox" checked={live().flow} disabled={noSigma()} onChange={(e) => toggle("flow", e.currentTarget.checked)} />{copy.shapeShowWater}</label>
        </div>
        <Show when={noSigma()}><p class="shape-note">{copy.shapeNeedsSigma}</p></Show>

        <Show when={pads().length > 0 || live().preview !== null}>
          <div class="shape-row"><span>{copy.shapeCut}</span><TruthChip quantity={numbers().cut.q} preview={numbers().cut.preview} /></div>
          <div class="shape-row"><span>{copy.shapeFill}</span><TruthChip quantity={numbers().fill.q} preview={numbers().fill.preview} /></div>
          <For each={numbers().walls}>{(w) => (
            <div class="shape-row">
              <span>{copy.shapeWall(edgeNames(ring(selected()!))[w.edge] ?? "")}</span>
              <TruthChip quantity={w.q} preview={w.preview} />
              <Show when={w.permit}>{(words) => <strong role="status">{words()}</strong>}</Show>
            </div>
          )}</For>
        </Show>
        <Show when={numbers().concept}>{(words) => <p class="shape-note">{words()}</p>}</Show>

        <div class="shape-row">
          <button type="button" disabled={!canCheck()} onClick={() => void runCheck()}>{live().engine.running ? copy.shapeChecking : copy.shapeCheck}</button>
          <Show when={checked()}><span class="shape-note">{copy.shapeChecked}</span></Show>
          <Show when={stale()}><span class="shape-note">{copy.shapeStale}</span></Show>
        </div>
        <Show when={live().engine.error}>{(text) => <p role="status">{text()}</p>}</Show>
      </Show>
      <Show when={live().message}>{(text) => <p role="status">{text()}</p>}</Show>
      <Show when={!live().ground}><p>{copy.shapeNoGround}</p></Show>
    </div>
  );
}
