// The truth chip: value, range or ±, and a status badge; the popover shows the provenance.
// Draws what chip-model.ts returns and nothing else, so every string is tested there.
import { createSignal, For, Show } from "solid-js";
import { chipModel, type ChipQuantity } from "./chip-model.ts";

export function TruthChip(props: { quantity: ChipQuantity; preview?: boolean }) {
  const [open, setOpen] = createSignal(false);
  const model = () => chipModel(props.quantity, { preview: props.preview });
  return (
    <span class={model().italic ? "truth-chip preview" : "truth-chip"}>
      <button type="button" class="truth-chip-main" aria-expanded={open() ? "true" : "false"} onClick={() => setOpen(!open())}>
        <span class={`badge badge-${model().badge.style}`} title={model().badge.words}>{model().badge.letter}</span>
        <span class="truth-chip-text" style={{ "font-style": model().italic ? "italic" : "normal" }}>{model().text}</span>
      </button>
      <Show when={open()}>
        <dl class="truth-chip-popover">
          <For each={model().popover}>{(row) => <><dt>{row.label}</dt><dd>{row.value}</dd></>}</For>
        </dl>
      </Show>
    </span>
  );
}
