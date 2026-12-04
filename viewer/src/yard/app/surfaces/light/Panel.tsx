// The Light verb's panel (M7, M9, UI guide 5.10, 5.16): the sun bar, the look toggle, Make it real and the photo.
import { createSignal, onSettled, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { createLookToggle } from "../../../hud/look-toggle.ts";
import { createTimeBar } from "../../../hud/timebar.ts";
import type { AppContext } from "../../surface.ts";
import { controllerFor } from "./controllers.ts";
import { activeProjectId, createApi } from "./env.ts";
import { browserPasses } from "./make-real-client.ts";
import { MakeItReal } from "./MakeItReal.tsx";
import { PhotoPanel } from "./PhotoPanel.tsx";

export function Panel(props: { ctx: AppContext }) {
  const controller = controllerFor(props.ctx.store);
  const projectId = activeProjectId();
  const api = projectId === null ? null : createApi(projectId);
  let bar!: HTMLDivElement;
  let toggle!: HTMLDivElement;
  const [reading, setReading] = createSignal(controller?.reading() ?? null);
  const [known, setKnown] = createSignal(controller?.placeKnown() ?? false);
  const note = (): string => {
    const r = reading();
    return r?.note === "below" ? copy.sunBelowHorizon : r?.note === "low" ? copy.sunLow : "";
  };
  onSettled(() => {
    if (!controller) return;
    const timeBar = createTimeBar((isoDate, minutes) => controller.setTime(isoDate, minutes));
    const lookToggle = createLookToggle((look) => controller.setLook(look), props.ctx.store.state.look);
    bar.append(timeBar.element);
    toggle.append(lookToggle.element);
    const stop = controller.subscribe(() => { setReading(controller.reading()); setKnown(controller.placeKnown()); });
    return () => { stop(); timeBar.dispose(); lookToggle.dispose(); };
  });
  return (
    <div class="light-panel">
      <div ref={bar} />
      <Show when={known()} fallback={<p role="status">{copy.sunPlaceUnknown}</p>}>
        <output data-sun-altitude={reading()?.altitudeDeg.toFixed(1) ?? ""} data-sun-azimuth={reading()?.azimuthDeg.toFixed(1) ?? ""}>
          {reading() && reading()!.up ? copy.sunAt(reading()!.altitudeDeg.toFixed(1), reading()!.azimuthDeg.toFixed(1)) : ""}
        </output>
        <p role="status">{note()}</p>
      </Show>
      <div ref={toggle} />
      <Show when={api} keyed>{(a) => (<><MakeItReal api={a} passes={browserPasses(props.ctx)} option={() => props.ctx.store.state.active ?? ""} /><PhotoPanel api={a} ctx={props.ctx} /></>)}</Show>
    </div>
  );
}
