// The starters card (APP-02, UI guide: ideas to start from). The engine's label and titles are
// shown as written; a starter the engine could not place shows its reason and no button.
import { For, Show } from "solid-js";
import * as copy from "../hud/copy.ts";
import type { Starter, StarterOffer } from "./starters.ts";

export function StarterCard(props: { offer: StarterOffer; onUse: (starter: Starter) => void; onSkip: () => void }) {
  return (
    <section class="yard-starters" aria-label={copy.starterHeading}>
      <h2>{copy.starterHeading}</h2>
      <p class="label">{props.offer.label}</p>
      <ul>
        <For each={props.offer.starters}>{(s) => (
          <li>
            <strong>{s.title}</strong>
            <span class="blurb">{s.blurb}</span>
            <Show when={s.reason === null} fallback={<span class="reason">{s.reason}</span>}>
              <button type="button" onClick={() => props.onUse(s)}>{copy.starterUse}</button>
            </Show>
          </li>
        )}</For>
      </ul>
      <button type="button" class="skip" onClick={() => props.onSkip()}>{copy.starterSkip}</button>
    </section>
  );
}
