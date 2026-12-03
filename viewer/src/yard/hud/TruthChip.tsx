// The truth chip: value, range or ±, and a status badge; the popover shows the provenance.
// Draws what chip-model.ts returns and nothing else, so every string is tested there.
import { createMemo, createSignal, For, Show } from "solid-js";
import * as copy from "./copy.ts";
import { chipModel, type ChipQuantity } from "./chip-model.ts";

export function TruthChip(props: { quantity: ChipQuantity; preview?: boolean }) {
  const [open, setOpen] = createSignal(false);
  const model = createMemo(() => chipModel(props.quantity, { preview: props.preview }));
  const id = `chip-pop-${Math.random().toString(36).slice(2, 8)}`;
  return (
    <div class={model().italic ? "truth-chip preview" : "truth-chip"} onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
      <button type="button" class="truth-chip-main" aria-expanded={open() ? "true" : "false"} aria-controls={id}
        aria-label={copy.chipAriaLabel(model().badge.words, model().text)} onClick={() => setOpen(!open())}>
        <span class={`badge badge-${model().badge.style}`} aria-hidden="true">{model().badge.letter}</span>
        <span class="truth-chip-text" style={{ "font-style": model().italic ? "italic" : "normal" }}>{model().text}</span>
      </button>
      <Show when={open()}>
        <dl class="truth-chip-popover" id={id}>
          <For each={model().popover}>{(row) => <><dt>{row.label}</dt><dd>{row.value}</dd></>}</For>
        </dl>
      </Show>
    </div>
  );
}
