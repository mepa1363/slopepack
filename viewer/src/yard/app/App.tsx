// The app's HUD: header, verb rail and the active surface's panel (APP-01). Strings: copy.ts.
import { createSignal, onCleanup, Show } from "solid-js";
import * as copy from "../hud/copy.ts";
import { AppHeader, VerbRail } from "../hud/Shell.tsx";
import { ribbonTabs } from "../hud/options-model.ts";
import type { Registry } from "./registry.ts";
import type { AppContext } from "./surface.ts";

export function App(props: { registry: Registry; ctx: AppContext; title: string; fact: string }) {
  const { store } = props.ctx;
  const [state, setState] = createSignal(store.state);
  onCleanup(store.subscribe(() => setState(store.state)));
  const surface = () => props.registry.get(state().verb);
  return (
    <>
      <AppHeader title={props.title} fact={props.fact}
        tabs={ribbonTabs(state().doc, "A")}
        canAdd={false} onUndo={() => store.undo()} onRedo={() => store.redo()} />
      <div class="yard-app-stage">
        <VerbRail active={state().verb} onPick={(v) => store.setVerb(v)} />
        <aside class="yard-panel">
          <Show when={surface()} keyed fallback={<p>{copy.appVerbComingSoon}</p>}>
            {(s) => s.Panel({ ctx: props.ctx })}
          </Show>
        </aside>
      </div>
    </>
  );
}
