// The Plant panel: the catalogue, how to plant, the growth sliders, the sun map and its fit chip, the list.
import { createMemo, createSignal, For, onCleanup, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { Catalogue } from "../../../hud/Catalogue.tsx";
import { GrowthRibbon } from "../../../hud/GrowthRibbon.tsx";
import { checkGlyph, statusBadge } from "../../../hud/badges.ts";
import { height2 } from "../../../hud/format.ts";
import { speciesById } from "../../../catalog/species.ts";
import { SUN_HOURS_PROVENANCE } from "../../../kernel/sunhours.ts";
import type { CatalogueItem } from "../../../catalog/items.ts";
import type { AppContext } from "../../surface.ts";
import { plantSession } from "./session.ts";
import { fitAt } from "./sun.ts";
import { lastError } from "./tools.ts";
import type { PlantMode } from "./controller.ts";

const MODES: [PlantMode, string][] = [["single", copy.plantOne], ["hedge", copy.plantHedge], ["bed", copy.plantFillBed]];
const HINT: Record<PlantMode, string> = { single: copy.plantOneHint, hedge: copy.plantHedgeHint, bed: copy.plantBedHint };
const NEED = { full: copy.sunNeedFull, part: copy.sunNeedPart, shade: copy.sunNeedShade } as const;

export function Panel(props: { ctx: AppContext }) {
  const { store } = props.ctx;
  const s = plantSession(props.ctx);
  const [state, setState] = createSignal(store.state);
  const [species, setSpecies] = createSignal<string | null>(s.ctl.species());
  const [mode, setMode] = createSignal<PlantMode>(s.ctl.mode());
  const [years, setYears] = createSignal(s.years);
  const [month, setMonth] = createSignal(s.month);
  const [sunNote, setSunNote] = createSignal<string | null>(null);
  const [sunOn, setSunOn] = createSignal(s.sun !== null);
  const [sunMap, setSunMap] = createSignal(s.sun);
  const [error, setError] = createSignal<string | null>(lastError.message);
  let runId = 0;
  onCleanup(store.subscribe(() => setState(store.state)));
  const sync = (): void => { setError(lastError.message); };
  lastError.listeners.add(sync);
  onCleanup(() => lastError.listeners.delete(sync));

  const rows = createMemo(() => {
    const counts = new Map<string, number>();
    for (const p of state().doc.plants) counts.set(p.species, (counts.get(p.species) ?? 0) + 1);
    return [...counts].map(([id, n]) => copy.designRowPlants(speciesById(id)?.common ?? id, n));
  });
  const armed = (): boolean => state().tool === "plant";
  const onPick = (item: CatalogueItem): void => {
    if (item.group === "bed") {
      s.ctl.setMode("bed"); setMode("bed");
      const has = state().doc.objects.some((o) => o.kind === "planting");
      lastError.message = has ? null : copy.plantBedNone; setError(lastError.message);
      if (has && s.ctl.species()) store.setTool("plant");
      return;
    }
    s.ctl.pick(item.kind);
    setSpecies(item.kind);
    store.setTool("plant");
    lastError.message = null; setError(null);
  };
  const chooseMode = (m: PlantMode): void => { s.ctl.setMode(m); setMode(m); if (s.ctl.species()) store.setTool("plant"); };
  /** The sun map for the 15th of the chosen month: one day stands for the month, and the chip says which. */
  const dayOfMonth = (m: number): string => `${new Date().getFullYear()}-${String(m + 1).padStart(2, "0")}-15`;
  const runSun = async (): Promise<void> => {
    const inputs = s.ground?.sun;
    if (!inputs) { setSunNote(copy.sunMapHouseUnknown); setSunOn(false); return; }
    const mine = ++runId;
    setSunNote(copy.sunMapWorking);
    try {
      const { runSunMap } = await import("./sun.ts");
      const map = await runSunMap(inputs, dayOfMonth(s.month));
      if (mine !== runId) return; // switched off, or the month changed, while it ran
      s.sun = map; setSunMap(map); setSunNote(null);
    } catch (e) { if (mine === runId) { setSunNote(`${copy.sunMapFailed} ${(e as Error).message}`); setSunOn(false); } }
    s.restyle?.();
  };
  const toggleSun = (on: boolean): void => {
    setSunOn(on);
    if (!on) { runId++; s.sun = null; setSunMap(null); setSunNote(null); s.restyle?.(); return; }
    void runSun();
  };
  const chip = createMemo(() => {
    const map = sunMap();
    const at = state().doc.plants.at(-1);
    const sp = at ? speciesById(at.species) : undefined;
    if (!map || !sp || !at || !s.ground) return null;
    const x = at.geometry_projected.coordinates[0] - s.ground.origin.e, y = at.geometry_projected.coordinates[1] - s.ground.origin.n;
    const fit = fitAt(map, x, y, sp);
    const text = fit.status === "unknown" || fit.low === null || fit.high === null ? copy.sunFitUnknown
      : (fit.status === "pass" ? copy.sunFitPass : copy.sunFitWarning)(copy.sunHoursRange(fit.low.toFixed(1), fit.high.toFixed(1)), NEED[sp.sun]);
    return { name: copy.sunFitChipMonth(sp.common, copy.monthName(s.month)), glyph: checkGlyph(fit.status), badge: statusBadge("inferred"), text };
  });

  return (
    <div class="yard-plant-panel" style={{ "max-width": "26rem", "max-height": "calc(100vh - 8rem)", "overflow-y": "auto" }}>
      <Catalogue verb="plant" picked={species() && armed() ? `plant:${species()}` : null} onPick={onPick} />
      <Show when={!species()}><p class="hint">{copy.plantPickPrompt}</p></Show>
      <div role="group" aria-label={copy.plantModeLabel} class="yard-plant-modes">
        <For each={MODES}>{([m, label]) => <button type="button" aria-pressed={mode() === m ? "true" : "false"} onClick={() => chooseMode(m)}>{label}</button>}</For>
      </div>
      <p class="hint">{HINT[mode()]}</p>
      <Show when={species() && mode() !== "single"}>
        <p class="note">{copy.plantSpacingNote(height2(mode() === "hedge" ? s.ctl.spacing() : Math.sqrt(1 / s.ctl.density())))}</p>
      </Show>
      <Show when={error()}><p role="alert" class="error">{error()}</p></Show>
      <GrowthRibbon years={years()} month={month()} months={Array.from({ length: 12 }, (_, i) => copy.monthName(i))}
        onYears={(y) => { s.years = y; setYears(y); s.restyle?.(); }} onMonth={(m) => { s.month = m; setMonth(m); s.restyle?.(); if (sunOn()) void runSun(); }} />
      <label class="yard-sun-toggle">
        <input type="checkbox" checked={sunOn()} onChange={(e) => { toggleSun(e.currentTarget.checked); }} />
        {copy.sunMapShow}
      </label>
      <Show when={sunNote()}><p class="note">{sunNote()}</p></Show>
      <Show when={chip()} keyed>
        {(c) => (
          <div class="sun-fit-chip" title={copy.sunProvenanceTitle(SUN_HOURS_PROVENANCE.source, SUN_HOURS_PROVENANCE.method)}>
            <span class={`badge badge-${c.badge.style}`} aria-hidden="true">{c.badge.letter}</span>
            <span aria-hidden="true">{c.glyph}</span>
            <span>{copy.plantSunChip(c.name)}: {c.text}</span>
          </div>
        )}
      </Show>
      <section class="yard-design-list" aria-label={copy.designListLabel}>
        <h3>{copy.designListLabel}</h3>
        <ul><For each={rows()}>{(r) => <li>{r}</li>}</For></ul>
      </section>
    </div>
  );
}
