// The example surface's panel (APP-01, APP-03): a sun time bar wired to `ctx.ground.setSun` and a button
// that arms the probe tool, whose last pick is shown. It is the template for using `ctx.ground`; the Light
// work (M7) replaces it in place.
import { onCleanup, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { createTimeBar } from "../../../hud/timebar.ts";
import { LOW_SUN_DEG } from "../../../render/sun.ts";
import type { AppContext } from "../../surface.ts";
import { lastPick } from "./probe.ts";

export function Panel(props: { ctx: AppContext }) {
  const apply = (isoDate: string, minutes: number): void => {
    const sun = props.ctx.ground.setSun(isoDate, minutes);
    bar.setNote(sun === null ? copy.timeBarNoSun : sun.altitudeDeg <= 0 ? copy.sunBelowHorizon : sun.altitudeDeg < LOW_SUN_DEG ? copy.sunLow : "");
  };
  const bar = createTimeBar(apply);
  apply(bar.value().isoDate, bar.value().minutes);
  onCleanup(() => bar.dispose());
  return (
    <div class="yard-light">
      <p class="yard-placeholder">{copy.lightPanelPlaceholder}</p>
      {bar.element}
      <button type="button" onClick={() => props.ctx.store.setTool("probe")}>{copy.probeArm}</button>
      <p class="yard-probe" role="status">
        <Show when={lastPick()} fallback={copy.probeNone}>
          {(p) => <output data-east={p().east} data-north={p().north} data-h={p().h}>{copy.probeLabel}: {p().east.toFixed(2)}, {p().north.toFixed(2)}, {p().h.toFixed(2)}</output>}
        </Show>
      </p>
    </div>
  );
}
