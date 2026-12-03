// The Paint panel: pick the pen or the brush, see the engine's report on a drawn shape, say what it
// becomes. Strings: hud/copy.ts. The engine's own sentences are shown as written.
import { createSignal, For, onCleanup, Show } from "solid-js";
import { PAINT_CLASSES } from "../../../catalog/kinds.ts";
import { CorrectionReport } from "../../../hud/CorrectionReport.tsx";
import * as copy from "../../../hud/copy.ts";
import { decode, CLASSES } from "../../../doc/paint.ts";
import type { DrawnUse } from "../../../interact/drawn-ops.ts";
import type { AppContext } from "../../surface.ts";
import { BRUSH_RADII, mintId, today } from "./brush.ts";
import { groundOf, heightAt2955 } from "./ground.ts";
import { activeOption } from "./preview.ts";
import { sessionOf } from "./session.ts";
import { BRUSH_TOOL, INK_TOOL, reviewAgain } from "./tools.ts";
import { commitUse, reportInput, useChoices, USES } from "./uses.ts";
import { heightAt } from "../../../interact/measure.ts";
import "./paint.css";

export function Panel(props: { ctx: AppContext }) {
  const { store } = props.ctx;
  const session = sessionOf(store);
  const [tick, bump] = createSignal(0);
  const refresh = (): void => { bump((n) => n + 1); };
  onCleanup(store.subscribe(refresh));
  onCleanup(session.subscribe(refresh));
  const live = () => { tick(); return session; };
  const tool = (): string | null => { tick(); return store.state.tool; };
  const names = (): string => {
    tick();
    const paint = store.state.doc.paint as unknown as { runs: [number, number, number, number][] } | null;
    if (!paint) return "";
    const used = new Set(decode(paint.runs).values());
    return CLASSES.filter((_, k) => used.has(k)).map(copy.kindName).join(", ");
  };
  const choose = (use: DrawnUse): void => {
    const r = session.review;
    const ground = groundOf(props.ctx) ?? session.ground;
    if (!r?.preview || !ground) return;
    const words = commitUse(store, r.preview, use, {
      option: activeOption(store.state.doc.options), at: today(), mintId, heightAt: heightAt2955(ground, heightAt),
    });
    session.message = words;
    if (words === null) session.review = null;
    session.notify();
  };
  return (
    <div class="paint-panel">
      <div role="group" aria-label={copy.paintToolsLabel} class="paint-tools">
        <button type="button" aria-pressed={tool() === INK_TOOL ? "true" : "false"} onClick={() => store.setTool(INK_TOOL)}>{copy.paintToolDraw}</button>
        <button type="button" aria-pressed={tool() === BRUSH_TOOL ? "true" : "false"} onClick={() => store.setTool(BRUSH_TOOL)}>{copy.paintToolBrush}</button>
      </div>
      <Show when={tool() === INK_TOOL && !live().review}><p>{copy.paintDrawHint}</p></Show>
      <Show when={tool() === BRUSH_TOOL}>
        <p>{copy.paintBrushHint}</p>
        <div role="group" aria-label={copy.paintClassLabel} class="paint-classes">
          <For each={[...PAINT_CLASSES]}>{(c) => (
            <button type="button" aria-pressed={live().brushClass === c ? "true" : "false"}
              onClick={() => { session.brushClass = c; session.notify(); }}>{copy.kindName(c)}</button>
          )}</For>
        </div>
        <div role="group" aria-label={copy.paintRadius} class="paint-radii">
          <For each={[...BRUSH_RADII]}>{(radius) => (
            <button type="button" aria-pressed={live().radiusM === radius ? "true" : "false"}
              onClick={() => { session.radiusM = radius; session.notify(); }}>{copy.paintRadiusValue(radius)}</button>
          )}</For>
        </div>
      </Show>
      <Show when={live().review}>{(r) => (
        <section class="paint-review">
          <Show when={r().busy && !r().preview}><p>{copy.paintChecking}</p></Show>
          <Show when={r().preview} keyed>{(preview) => (
            <>
              <CorrectionReport preview={reportInput(preview)} cleanup={r().cleanup} busy={r().busy}
                onCleanup={(cleanup) => void reviewAgain(store, cleanup)} />
              <Show when={useChoices(preview).length > 0} fallback={<p>{copy.paintNeedsClosed}</p>}>
                <div role="group" aria-label={copy.paintUseLabel} class="paint-uses">
                  <For each={[...USES]}>{(use) => (
                    <button type="button" disabled={r().busy || !useChoices(preview).includes(use)} onClick={() => choose(use)}>{copy.paintUse(use)}</button>
                  )}</For>
                </div>
                <p>{copy.paintUseLater}</p>
              </Show>
              <button type="button" onClick={() => { session.review = null; session.notify(); }}>{copy.paintDrawAgain}</button>
            </>
          )}</Show>
        </section>
      )}</Show>
      <Show when={live().message}>{(text) => <p role="status">{text()}</p>}</Show>
      <p class="paint-summary">{names() ? copy.paintSummary(names()) : copy.paintNothing}</p>
      <Show when={!live().ground}><p>{copy.paintNoGround}</p></Show>
      <p class="paint-note">{copy.paintDesign}</p>
    </div>
  );
}
