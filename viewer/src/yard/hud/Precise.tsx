// The Precise disclosure (UI guide §5.13). Opens with P. Rows come from precise-model.ts.
import { For } from "solid-js";
import * as copy from "./copy.ts";
import type { PreciseRow } from "./precise-model.ts";

export function Precise(props: { rows: PreciseRow[]; open: boolean; onToggle: () => void; onEdit?: (name: string, value: number) => void }) {
  return (
    <section class="yard-precise">
      <button type="button" aria-expanded={props.open ? "true" : "false"} onClick={() => props.onToggle()}>{copy.preciseTitle}</button>
      {props.open && (
        <dl>
          <For each={props.rows}>{(r) => (
            <>
              <dt>{r.label}</dt>
              <dd>
                {r.editable
                  ? <input type="number" step="0.05" value={r.raw} aria-label={r.label} onChange={(e) => { const v = e.currentTarget.valueAsNumber; if (Number.isFinite(v)) props.onEdit?.(r.name, v); }} />
                  : r.value}
              </dd>
            </>
          )}</For>
        </dl>
      )}
    </section>
  );
}
