// The HUD shell (UI guide §5.1–5.3): AppHeader, OptionRibbons and VerbRail. Layout only: no engine
// calls here. Strings come from copy.ts; the project title and fact line are passed in by the caller.
import { For } from "solid-js";
import * as copy from "./copy.ts";

export type Verb = "shape" | "build" | "plant" | "paint" | "light" | "compare";
export const VERBS: { id: Verb; label: string; icon: string }[] = [
  { id: "shape", label: copy.verbShape, icon: "M3 17 L10 9 L14 13 L21 5" },
  { id: "build", label: copy.verbBuild, icon: "M4 20 V10 H20 V20 M2 10 L12 3 L22 10" },
  { id: "plant", label: copy.verbPlant, icon: "M12 21 V11 M12 11 C6 11 5 5 5 4 C11 4 12 8 12 11 M12 14 C18 14 19 8 19 7 C13 7 12 11 12 14" },
  { id: "paint", label: copy.verbPaint, icon: "M4 20 L10 14 M10 14 L18 6 L20 8 L12 16 Z" },
  { id: "light", label: copy.verbLight, icon: "M12 7 A5 5 0 1 0 12 17 A5 5 0 1 0 12 7 M12 1 V3 M12 21 V23 M1 12 H3 M21 12 H23" },
  { id: "compare", label: copy.verbCompare, icon: "M4 6 H10 V18 H4 Z M14 6 H20 V18 H14 Z" },
];

export function AppHeader(props: {
  title: string; fact: string; options: { letter: string; name: string; active: boolean }[];
  onUndo?: () => void; onRedo?: () => void; onExport?: () => void; onPickOption?: (letter: string) => void; onNewOption?: () => void;
}) {
  return (
    <header class="yard-header">
      <span class="yard-wordmark">{copy.wordmark}</span>
      <div class="yard-title"><strong>{props.title}</strong><span class="yard-fact">{props.fact}</span></div>
      <nav class="yard-options" aria-label={copy.optionsNavLabel}>
        <For each={props.options}>{(o) => (
          <a href="#" aria-current={o.active ? "page" : undefined} onClick={(e) => { e.preventDefault(); props.onPickOption?.(o.letter); }}>
            <span class="letter">{o.letter}</span><span>{o.name}</span>
          </a>
        )}</For>
        <button type="button" class="new" onClick={() => props.onNewOption?.()}>{copy.optionNew}</button>
      </nav>
      <span class="spacer" />
      <button type="button" class="yard-round" aria-label={copy.undo} onClick={() => props.onUndo?.()}>↶</button>
      <button type="button" class="yard-round" aria-label={copy.redo} onClick={() => props.onRedo?.()}>↷</button>
      <button type="button" class="yard-export" onClick={() => props.onExport?.()}>{copy.exportForContractor}</button>
    </header>
  );
}

export function VerbRail(props: { active: Verb; onPick: (v: Verb) => void }) {
  return (
    <nav class="yard-rail" aria-label={copy.verbsNavLabel}>
      <For each={VERBS}>{(v, i) => (
        <button type="button" class="yard-verb" aria-pressed={props.active === v.id ? "true" : "false"} aria-keyshortcuts={String(i() + 1)} onClick={() => props.onPick(v.id)}>
          <span class="badge" aria-hidden="true">
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d={v.icon} /></svg>
          </span>
          <span>{v.label}</span>
        </button>
      )}</For>
    </nav>
  );
}
