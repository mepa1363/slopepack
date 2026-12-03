// The Build panel: the catalogue drawer, the ghost bar, the selected object's numbers and the design list.
import { createMemo, createSignal, For, onCleanup, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { Catalogue } from "../../../hud/Catalogue.tsx";
import { Precise } from "../../../hud/Precise.tsx";
import { TruthChip } from "../../../hud/TruthChip.tsx";
import { preciseRows, type EngineValues } from "../../../hud/precise-model.ts";
import type { CatalogueItem } from "../../../catalog/items.ts";
import type { AppContext } from "../../surface.ts";
import { buildSession, placeNow, sfx } from "./session.ts";

export function Panel(props: { ctx: AppContext }) {
  const { store } = props.ctx;
  const session = buildSession(props.ctx);
  const [state, setState] = createSignal(store.state);
  const [picked, setPicked] = createSignal<string | null>(null);
  const [open, setOpen] = createSignal(false);
  const [muted, setMuted] = createSignal(sfx().muted());
  const [error, setError] = createSignal<string | null>(null);
  onCleanup(store.subscribe(() => setState(store.state)));

  const objects = createMemo(() => state().doc.objects);
  const selected = createMemo(() => objects().find((o) => o.id === state().selection[0]));
  const guard = (fn: () => void): void => {
    try { fn(); setError(null); } catch (e) { setError((e as Error).message); }
  };
  const onPick = (item: CatalogueItem): void => guard(() => {
    if (!session.ground) throw new Error(copy.siteNotLoaded);
    session.ctl.pick(item.kind);
    setPicked(item.id);
    store.setTool("place");
  });
  const cancel = (): void => { session.ctl.cancel(); setPicked(null); store.disarm(); };

  return (
    <div class="yard-build-panel">
      <Catalogue verb="build" picked={picked()} onPick={onPick} />
      <Show when={picked()} fallback={<p class="hint">{copy.buildPickPrompt}</p>}>
        <div class="yard-ghost-bar">
          <button type="button" class="place" onClick={() => guard(() => { if (placeNow(props.ctx)) setPicked(null); })}>
            {copy.placeKind(copy.kindName(session.ctl.picked() ?? ""))}
          </button>
          <button type="button" onClick={cancel}>{copy.ghostCancel}</button>
          <p class="hint">{copy.ghostHint}</p>
        </div>
      </Show>
      <Show when={error()}><p role="alert" class="error">{error()}</p></Show>
      <Show when={selected()} keyed>
        {(o) => (
          <section class="yard-selected">
            <h3>{copy.kindName(o.kind)}</h3>
            <For each={Object.entries(o.params).filter(([k]) => k.endsWith("_m_above_ground") || k === "height_m")}>{([k, p]) => (
              <TruthChip quantity={{ v: p.value as number, status: "designed", unit: "m", sigma: o.provenance.sigma_v_m, method: k }} />
            )}</For>
            <Precise rows={preciseRows(o, (store.sync.engineValues?.[o.id] as EngineValues | undefined))} open={open()} onToggle={() => setOpen(!open())}
              onEdit={(name, v) => guard(() => session.ctl.precise(o.id, name, v))} />
            <button type="button" onClick={() => guard(() => session.ctl.remove(o.id))}>{copy.removeItem}</button>
          </section>
        )}
      </Show>
      <section class="yard-design-list" aria-label={copy.designListLabel}>
        <h3>{copy.designListLabel}</h3>
        <ul>
          <For each={objects()}>{(o) => (
            <li data-id={o.id}>
              <button type="button" aria-pressed={state().selection[0] === o.id ? "true" : "false"}
                onClick={() => { store.select([o.id]); store.setTool("edit"); }}>
                {copy.designRowObject(copy.kindName(o.kind), o.option)}
              </button>
            </li>
          )}</For>
        </ul>
      </section>
      <label class="yard-sound">
        <input type="checkbox" checked={!muted()} onChange={(e) => { sfx().setMuted(!e.currentTarget.checked); setMuted(!e.currentTarget.checked); }} />
        {muted() ? copy.soundOff : copy.soundOn}
      </label>
    </div>
  );
}
