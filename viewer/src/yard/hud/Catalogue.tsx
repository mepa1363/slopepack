// The catalogue drawer (UI guide §5.4): what the active verb can place. Every item is a real button
// with its name as text, so a keyboard or screen-reader user reaches it in document order.
import { createMemo, For, Show } from "solid-js";
import * as copy from "./copy.ts";
import { catalogue, type CatalogueItem } from "../catalog/items.ts";
import type { VerbId } from "./keys.ts";

const VERB_LABEL: Record<VerbId, string> = {
  shape: copy.verbShape, build: copy.verbBuild, plant: copy.verbPlant, paint: copy.verbPaint, light: copy.verbLight, compare: copy.verbCompare,
};
const EMPTY: Partial<Record<VerbId, string>> = { light: copy.catalogueEmptyLight, compare: copy.catalogueEmptyCompare };

export function Catalogue(props: { verb: VerbId; picked: string | null; onPick: (item: CatalogueItem) => void }) {
  const items = createMemo(() => catalogue(props.verb));
  return (
    <section class="yard-catalogue" tabindex="-1" aria-label={copy.catalogueLabel(VERB_LABEL[props.verb])} data-verb={props.verb}>
      <Show when={items().length > 0} fallback={<p>{EMPTY[props.verb]}</p>}>
        <ul>
          <For each={items()}>{(item) => (
            <li>
              <button type="button" data-source={item.source} aria-pressed={props.picked === item.id ? "true" : "false"} onClick={() => props.onPick(item)}>
                <Show when={item.thumb}>
                  <svg aria-hidden="true" viewBox="0 0 48 48" width="48" height="48" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d={item.thumb!} /></svg>
                </Show>
                <span class="name">{item.name}</span>{" "}
                <span class="detail">{item.detail}</span>
              </button>
            </li>
          )}</For>
        </ul>
        <Show when={props.verb === "plant"}><p class="starter-note">{copy.speciesStarterNote}</p></Show>
      </Show>
    </section>
  );
}
