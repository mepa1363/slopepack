// Compare (UI guide §5.15): one card per option with a mini view, and a real table of the engine's
// numbers (compare-model.ts). The views share a camera through CameraLink. Layout only: the caller
// mounts a scene view into each `.compare-view` element. A winner is never named: the engine names none.
import { For } from "solid-js";
import * as copy from "./copy.ts";
import type { Row } from "./compare-model.ts";

export function Compare(props: {
  slots: { letter: string; name: string }[];
  rows: Row[];
  onMountView?: (letter: string, el: HTMLElement) => void;
}) {
  return (
    <section class="yard-compare" aria-label={copy.compareTitle}>
      <h2>{copy.compareTitle}</h2>
      <div class="compare-cards">
        <For each={props.slots}>{(s) => (
          <article class="compare-card">
            <header><span class="letter">{s.letter}</span> <strong>{s.name}</strong></header>
            <div class="compare-view" ref={(el) => props.onMountView?.(s.letter, el)} role="img" aria-label={`${s.name}`} />
          </article>
        )}</For>
      </div>
      <div class="compare-scroll">
        <table>
          <thead>
            <tr><td />
              <For each={props.slots}>{(s) => <th scope="col">{s.letter}. {s.name}</th>}</For>
            </tr>
          </thead>
          <tbody>
            <For each={props.rows}>{(r) => (
              <tr>
                <th scope="row">{r.label}</th>
                <For each={r.cells}>{(c) => <td title={c.badge.words}><span class={`badge ${c.badge.style}`} aria-hidden="true">{c.badge.letter}</span> {c.text}</td>}</For>
              </tr>
            )}</For>
          </tbody>
        </table>
      </div>
      <p class="muted small">{copy.compareFootnote}</p>
    </section>
  );
}
