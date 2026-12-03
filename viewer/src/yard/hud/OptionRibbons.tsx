// OptionRibbons (UI guide §5.2): tabs for A, B and C with a small menu to rename, duplicate or
// delete, as a disclosure list of buttons (Escape closes it and returns focus; leaving it closes it).
// It only calls back; the caller turns a choice into an op (options-model.ts).
import { For, Show, createSignal } from "solid-js";
import * as copy from "./copy.ts";
import type { Slot, Tab } from "./options-model.ts";

export function OptionRibbons(props: {
  tabs: Tab[];
  canAdd: boolean;
  onPick?: (slot: Slot) => void;
  onNew?: () => void;
  onRename?: (slot: Slot) => void;
  onDuplicate?: (slot: Slot) => void;
  onDelete?: (slot: Slot) => void;
}) {
  const [open, setOpen] = createSignal<Slot | null>(null);
  const run = (fn: ((slot: Slot) => void) | undefined, slot: Slot) => { setOpen(null); fn?.(slot); };
  return (
    <nav class="yard-options" aria-label={copy.optionsNavLabel}>
      <For each={props.tabs}>{(t) => (
        <span class="yard-option" onKeyDown={(e) => { if (e.key === "Escape" && open() !== null) { setOpen(null); e.currentTarget.querySelector<HTMLElement>(".menu")?.focus(); } }}
          onFocusOut={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOpen(null); }}>
          <a href="#" aria-current={t.active ? "page" : undefined} onClick={(e) => { e.preventDefault(); props.onPick?.(t.letter); }}>
            <span class="letter">{t.letter}</span><span>{t.name}</span>
          </a>
          <button type="button" class="menu" aria-label={copy.optionMenuLabel(t.letter)} aria-expanded={open() === t.letter ? "true" : "false"} onClick={() => setOpen(open() === t.letter ? null : t.letter)}>⋯</button>
          <Show when={open() === t.letter}>
            <ul class="yard-option-menu">
              <li><button type="button" onClick={() => run(props.onRename, t.letter)}>{copy.optionRename}</button></li>
              <li><button type="button" disabled={!props.canAdd} onClick={() => run(props.onDuplicate, t.letter)}>{copy.optionDuplicate}</button></li>
              <li><button type="button" onClick={() => run(props.onDelete, t.letter)}>{copy.optionDelete}</button></li>
            </ul>
          </Show>
        </span>
      )}</For>
      <Show when={props.canAdd}>
        <button type="button" class="new" onClick={() => props.onNew?.()}>{copy.optionNew}</button>
      </Show>
    </nav>
  );
}
