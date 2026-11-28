import { createEffect, createMemo, createSignal, For, Show } from "solid-js";
import { render } from "@solidjs/web";
import { SegmentedControl, SegmentedControlItem } from "@ui-sdk/solid/segmented-control";
import { Slider, SliderControl, SliderIndicator, SliderThumb, SliderTrack } from "@ui-sdk/solid/slider";
import type { ExplorationLayout, Pack, Terrain } from "./pack";
import { readingAt } from "./probe";
import { along, concepts, isDeck, sampleGround, type Idea, type View } from "./exploration-geometry";

type Selection = { idea: Idea; depth: number; view: View; notes: string; brief?: string };
type Props = {
  pack: Pack;
  terrain: Terrain;
  layout: ExplorationLayout;
  update: (idea: Idea, depth: number, view: View) => void;
};

const views = { terrain: "3D", plan: "Plan", section: "Section" } as const;
const ideas = Object.keys(concepts) as Idea[];
const metres = (n: number) => n.toFixed(1) + " m";
const sigmaMetres = (n: number) => Number(n.toPrecision(1)) + " m";

function startDepth(layout: ExplorationLayout, idea: Idea): number {
  if (idea === "deck") return layout.extended_depth_m;
  if (idea === "hybrid") return layout.hybrid_depth_m;
  return 0;
}

function savedIdea(key: string, layout: ExplorationLayout): Selection | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "null") as Selection | null;
    if (!value || !ideas.includes(value.idea) || !Object.hasOwn(views, value.view) ||
        typeof value.notes !== "string" || (value.brief !== undefined && typeof value.brief !== "string")) return null;
    if (!Number.isFinite(value.depth) || value.depth > startDepth(layout, value.idea) ||
        (isDeck(value.idea) && value.depth < 1)) return null;
    return value;
  } catch {
    return null;
  }
}

function Section(props: { layout: ExplorationLayout; terrain: Terrain; depth: number }) {
  const layout = props.layout;
  const length = layout.extended_depth_m;
  const count = Math.min(500, Math.max(1, Math.ceil(length / (props.terrain.cell / 2))));
  const samples = Array.from({ length: count + 1 }, (_, i) => {
    const d = i * length / count;
    return { d, h: sampleGround(props.terrain, along(layout, d)) };
  });
  const heights = samples.flatMap(s => s.h === null ? [] : [s.h]);
  const top = samples[0]!.h;
  const high = heights.length ? Math.ceil(Math.max(...heights)) : 0;
  const low = Math.floor(Math.min(high - 1, ...heights));
  const scale = 280 / Math.max(length, high - low);
  const x = (d: number) => 42 + d * scale;
  const y = (z: number) => 22 + (high - z) * scale;
  const bottom = y(low) + 8;
  const ground = samples.map((s, i) => {
    if (s.h === null) return "";
    const command = i === 0 || samples[i - 1]!.h === null ? "M" : "L";
    return command + x(s.d) + "," + y(s.h);
  }).join(" ");
  const end = () => sampleGround(props.terrain, along(layout, props.depth));

  return (
    <figure id="explore-profile">
      <svg viewBox={`0 0 ${x(length) + 28} ${bottom + 30}`} role="img" aria-label="Deck centreline section with equal scales on both axes">
        <path d={`M42,22 V${bottom} H${x(length)}`} fill="none" stroke="currentColor" opacity=".35" />
        <path d={ground} fill="none" stroke="var(--explore-ground)" stroke-width="2.5" />
        <Show when={top !== null && props.depth > 0}>
          <line x1={x(0)} x2={x(props.depth)} y1={y(top!)} y2={y(top!)} stroke="var(--explore-deck)" stroke-width="4" />
          <Show when={end() !== null}>
            <line x1={x(props.depth)} x2={x(props.depth)} y1={y(top!)} y2={y(end()!)} stroke="currentColor" stroke-dasharray="3 3" />
          </Show>
        </Show>
        <text x={36} y={y(high) + 4} text-anchor="end">{high} m</text>
        <text x={36} y={y(low) + 4} text-anchor="end">{low} m</text>
        <text x={x(0)} y={bottom + 20} text-anchor="middle">0 m</text>
        <text x={x(length)} y={bottom + 20} text-anchor="middle">{length} m</text>
      </svg>
      <figcaption>Deck centreline · Equal horizontal and vertical scale · Heights relative to the pack’s CGVD2013 origin</figcaption>
    </figure>
  );
}

function Explorer(props: Props) {
  const layout = props.layout;
  const origin = props.pack.origin;
  const storageKey = "slopepack:exploration:" + JSON.stringify([origin.e, origin.n, origin.h, layout]);
  const [saved, setSaved] = createSignal(savedIdea(storageKey, layout));
  const [idea, setIdea] = createSignal<Idea>("today");
  const [depths, setDepths] = createSignal({ deck: layout.extended_depth_m, hybrid: layout.hybrid_depth_m });
  const [view, setView] = createSignal<View>("terrain");
  const [step, setStep] = createSignal<"compare" | "brief" | "review">("compare");
  const [notes, setNotes] = createSignal("");
  const [brief, setBrief] = createSignal("");
  const [message, setMessage] = createSignal("");
  const start = readingAt(props.pack, props.terrain, ...layout.deck_start);
  const measured = props.pack.provenance.dem?.measured;
  const depth = () => {
    const current = idea();
    return isDeck(current) ? depths()[current] : 0;
  };
  const depthLimit = () => startDepth(layout, idea());
  const end = createMemo(() => isDeck(idea()) ? readingAt(props.pack, props.terrain, ...along(layout, depth())) : null);

  createEffect(() => [idea(), depth(), view()] as const, values => props.update(...values));

  function choose(next: Idea | null) {
    if (next && next !== idea()) {
      setIdea(next);
      setStep("compare");
      setMessage("");
    }
  }

  function adjustDepth(current: Idea, value: number) {
    if (isDeck(current)) setDepths(d => ({ ...d, [current]: value }));
    setMessage("");
  }

  function save() {
    if (idea() === "today") return;
    const value = { idea: idea(), depth: depth(), view: view(), notes: notes(), brief: brief() };
    setSaved(value);
    try {
      localStorage.setItem(storageKey, JSON.stringify(value));
      setMessage("Idea saved in this browser.");
    } catch {
      setMessage("Idea saved for this session. Browser storage is unavailable.");
    }
  }

  function recall() {
    const value = saved();
    if (!value) return;
    setIdea(value.idea);
    adjustDepth(value.idea, value.depth);
    setView(value.view);
    setNotes(value.notes);
    setBrief(value.brief ?? "");
    setStep("compare");
  }

  return (
    <>
      <div class="explore-controls">
        <header>
          <h1>Explore your backyard</h1>
          <p>See what fits the yard you have.</p>
        </header>
        <div class="explore-actions">
          <button type="button" onClick={() => setStep("brief")}>Brief</button>
          <button type="button" onClick={() => setStep("compare")}>Compare</button>
          <button type="button" disabled={idea() === "today"} onClick={() => setStep("review")}>Review idea</button>
          <Show when={saved()}><button type="button" onClick={recall}>Open saved idea</button></Show>
        </div>
        <Show when={step() === "brief"}>
          <label>What would you like to do here?
            <textarea value={brief()} rows={3} maxlength={500} onInput={e => setBrief(e.currentTarget.value)}
              placeholder="For example, a place to play within sight of the house." />
          </label>
          <p>The design uses draft starting points. Door and fence locations and yard checkpoints still need confirmation.</p>
        </Show>
        <Show when={step() === "review"}>
          <label>Notes<textarea value={notes()} rows={3} maxlength={500} onInput={e => {
            setNotes(e.currentTarget.value);
            setMessage("");
          }} /></label>
          <button type="button" class="explore-primary" onClick={save}>Save idea</button>
          <p role="status">{message()}</p>
        </Show>
        <SegmentedControl<Idea> aria-label="Backyard ideas" class="explore-ideas" value={idea()} onValueChange={choose}>
          <For each={ideas}>{key => <SegmentedControlItem value={key}>{concepts[key].name}</SegmentedControlItem>}</For>
        </SegmentedControl>
        <p>{concepts[idea()].description}</p>
        <SegmentedControl<View> aria-label="Drawing view" class="explore-views" value={view()} onValueChange={v => { if (v) setView(v); }}>
          <For each={Object.keys(views) as View[]}>{key => <SegmentedControlItem value={key}>{views[key]}</SegmentedControlItem>}</For>
        </SegmentedControl>
        <Show when={isDeck(idea())}>
          <Slider<number> value={depth()} min={1} max={depthLimit()} step={0.5} onValueChange={v => adjustDepth(idea(), v)}>
            <p class="explore-depth">Deck depth <strong>{metres(depth())}</strong></p>
            <SliderControl class="explore-slider-control">
              <SliderTrack class="explore-slider-track">
                <SliderIndicator class="explore-slider-indicator" />
                <SliderThumb aria-label="Deck depth" class="explore-slider-thumb" />
              </SliderTrack>
            </SliderControl>
          </Slider>
          <p id="explore-reading" role="status">
            <strong>{layout.width_m} m wide × {metres(depth())} deep</strong><br />
            {start && end()
              ? `At the end of the centreline, modeled ground is about ${metres(Math.abs(start.h - end()!.h))} ${end()!.h > start.h ? "above" : "below"} the deck top.`
              : "Distance from deck top to ground is unknown. The terrain sample is missing."}
          </p>
          <Show when={start && end()}>
            <p class="muted">Ground vertical σ · Start {sigmaMetres(start!.sigma)} ({start!.status}, {start!.prov.sigma_from}) · End {sigmaMetres(end()!.sigma)} ({end()!.status}, {end()!.prov.sigma_from})</p>
          </Show>
        </Show>
        <ul class="explore-key" aria-label="Drawing legend">
          <li data-feature="ground">Existing ground</li>
          <Show when={isDeck(idea())}><li data-feature="deck">Level deck</li></Show>
          <Show when={idea() === "garden" || idea() === "hybrid"}>
            <li data-feature="planting">Planting</li><li data-feature="play">Possible play area</li><li data-feature="route">Possible route</li>
          </Show>
        </ul>
        <footer class="muted">
          <p>{measured?.source} · {measured?.acquired}</p>
          <p>Draft layout · {layout.source} · {layout.date}</p>
          <p>Play safety, access and structural feasibility are unknown pending site checks.</p>
        </footer>
      </div>
      <Show when={view() === "section"}>
        <Section layout={layout} terrain={props.terrain} depth={depth()} />
      </Show>
    </>
  );
}

export function mountExploration(host: HTMLElement, props: Props): void {
  render(() => <Explorer {...props} />, host);
}
