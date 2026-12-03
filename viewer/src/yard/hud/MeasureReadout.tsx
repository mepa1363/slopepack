// The measure readout (M2-15): one TruthChip per number. Draws what measure-model.ts returns.
import { For } from "solid-js";
import { TruthChip } from "./TruthChip.tsx";
import type { MeasureRow } from "./measure-model.ts";

export function MeasureReadout(props: { rows: MeasureRow[] }) {
  return (
    <dl class="measure-rows">
      <For each={props.rows}>{(row) => <><dt>{row.label}</dt><dd><TruthChip quantity={row.quantity} /></dd></>}</For>
    </dl>
  );
}
