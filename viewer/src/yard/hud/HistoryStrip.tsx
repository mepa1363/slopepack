// The history scrubber strip (UI guide §5.14): one dot per op and a range input. Moving the range
// previews the document after k ops (onPreview); releasing it commits (onCommit). Logic: history-model.ts.
import { For } from "solid-js";
import * as copy from "./copy.ts";
import type { Dot, Icon } from "./history-model.ts";

const PATHS: Record<Icon, string> = {
  hand: "M8 12 V5 M11 12 V3 M14 12 V4 M17 13 V7 M8 12 C6 12 5 14 7 17 L10 21 H16 C19 19 19 15 17 13",
  bubble: "M4 5 H20 V16 H11 L6 20 V16 H4 Z",
  sparkle: "M12 3 L14 10 L21 12 L14 14 L12 21 L10 14 L3 12 L10 10 Z",
  gear: "M12 8 A4 4 0 1 0 12 16 A4 4 0 1 0 12 8 M12 2 V5 M12 19 V22 M2 12 H5 M19 12 H22",
};

export function HistoryStrip(props: { dots: Dot[]; cursor: number; onPreview?: (k: number) => void; onCommit?: (k: number) => void }) {
  return (
    <div class="yard-history" role="group" aria-label={copy.historyLabel}>
      <ol class="dots">
        <For each={props.dots}>{(d) => (
          <li class={d.applied ? "applied" : "undone"} title={copy.historyDot(d.index, copy.historyWho(d.origin), d.applied)}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d={PATHS[d.icon]} /></svg>
          </li>
        )}</For>
      </ol>
      <input type="range" min="0" max={props.dots.length} step="1" value={props.cursor} aria-label={copy.historyScrub}
        aria-valuetext={props.cursor === 0 ? copy.historyStart : copy.historyDot(props.cursor, copy.historyWho(props.dots[props.cursor - 1]?.origin ?? "hand"), true)}
        onInput={(e) => props.onPreview?.(Number(e.currentTarget.value))} onChange={(e) => props.onCommit?.(Number(e.currentTarget.value))} />
    </div>
  );
}
