// The Years and Month controls of the bottom ribbon (UI guide §5.10). Segmented buttons: the active one
// has aria-pressed. The scene reacts through PlantLayer.setYears / setMonth, which touch instances only.
import { For } from "solid-js";
import * as copy from "./copy.ts";
import { GROWTH_YEARS } from "../catalog/growth.ts";

export function GrowthRibbon(props: { years: number; month: number; months: string[]; onYears: (y: number) => void; onMonth: (m: number) => void }) {
  return (
    <div class="yard-growth" role="group" aria-label={copy.growthTitle}>
      <strong>{copy.growthTitle}</strong>
      <For each={[...GROWTH_YEARS]}>{(y) => (
        <button type="button" aria-pressed={props.years === y ? "true" : "false"} onClick={() => props.onYears(y)}>
          {y === 0 ? copy.growthNow : copy.growthYears(y)}
        </button>
      )}</For>
      <select aria-label={copy.growthMonthLabel} value={props.month} onChange={(e) => props.onMonth(e.currentTarget.selectedIndex)}>
        <For each={props.months}>{(name, i) => <option value={i()} selected={i() === props.month}>{name}</option>}</For>
      </select>
      <span class="note">{copy.growthNote}</span>
    </div>
  );
}
