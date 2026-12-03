// The app's HUD: header (options, undo, save status), verb rail, the active surface's panel and the
// starters card (APP-01, APP-02). Strings: copy.ts.
import { createSignal, onCleanup, Show } from "solid-js";
import * as copy from "../hud/copy.ts";
import { AppHeader, VerbRail } from "../hud/Shell.tsx";
import { freeSlot, ribbonTabs } from "../hud/options-model.ts";
import type { Options } from "./options.ts";
import type { Registry } from "./registry.ts";
import { StarterCard } from "./StarterCard.tsx";
import type { OfferState, Starter } from "./starters.ts";
import type { AppContext } from "./surface.ts";

const STATUS_WORDS = { saved: copy.saveSaved, dirty: copy.saveDirty, saving: copy.saveSaving, retrying: copy.saveRetrying, offline: copy.saveOffline };

export function App(props: {
  registry: Registry; ctx: AppContext; options: Options; title: string; fact: string;
  offer: () => OfferState; onUseStarter: (s: Starter) => void; onSkipStarter: () => void;
}) {
  const { store } = props.ctx;
  const [state, setState] = createSignal(store.state);
  onCleanup(store.subscribe(() => setState(store.state)));
  const surface = () => props.registry.get(state().verb);
  const rename = (slot: "A" | "B" | "C") => {
    const name = window.prompt(copy.optionRenamePrompt, state().doc.options[slot] ?? "");
    if (name !== null && name.trim() !== "") props.options.rename(slot, name);
  };
  return (
    <>
      <AppHeader title={props.title} fact={props.fact}
        tabs={ribbonTabs(state().doc, state().active)} canAdd={freeSlot(state().doc) !== null}
        onPickOption={(s) => props.options.pick(s)} onNewOption={() => props.options.create()}
        onRenameOption={rename} onDuplicateOption={(s) => props.options.duplicate(s)} onDeleteOption={(s) => props.options.remove(s)}
        onUndo={() => store.undo()} onRedo={() => store.redo()} />
      <p class="yard-save" role="status" data-status={state().saveStatus}>{STATUS_WORDS[state().saveStatus]}</p>
      <div class="yard-app-stage">
        <VerbRail active={state().verb} onPick={(v) => store.setVerb(v)} />
        <aside class="yard-panel">
          <Show when={surface()} keyed fallback={<p>{copy.appVerbComingSoon}</p>}>
            {(s) => s.Panel({ ctx: props.ctx })}
          </Show>
        </aside>
        <Show when={props.offer().offer} keyed>
          {(offer) => <StarterCard offer={offer} onUse={props.onUseStarter} onSkip={props.onSkipStarter} />}
        </Show>
        <Show when={props.offer().failed}><p class="yard-note" role="alert">{copy.starterFailed}</p></Show>
      </div>
    </>
  );
}
