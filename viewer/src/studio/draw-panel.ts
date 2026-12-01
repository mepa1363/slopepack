// The review panel for a freehand stroke: what the engine changed, in words, then what the shape is.
// Every sentence and number comes from the engine's report; nothing is computed here.
import type { DrawPreview } from "./drawing.ts";
import { KIND_LABEL } from "./objects3d.ts";
import type { ObjectKind } from "./types.ts";
import { action, el } from "./ui.ts";

export interface DrawPanelInput {
  drawing: boolean;
  /** The reviewed stroke, or null while waiting for the user to draw. */
  preview: DrawPreview | null;
  cleanup: boolean;
  error: string | null;
  busy: boolean;
  onKind: (kind: ObjectKind) => void;
  onCleanup: (cleanup: boolean) => void;
  /** Forget this stroke and draw another; the pen stays armed. */
  onAgain: () => void;
  /** Put the pen down: stop drawing. */
  onStop: () => void;
}

export function drawPanel(input: DrawPanelInput): HTMLElement {
  const section = el("section", "evidence draw-panel", el("h3", "", "Draw a shape"));
  if (!input.drawing && !input.preview && !input.error) { section.hidden = true; return section; }
  const p = input.preview;
  if (input.error) section.append(el("p", "warning small", input.error));
  if (!p) {
    section.append(el("p", "muted small", input.error ? "Draw it again on the 3D yard." : "Press on the 3D yard, draw the outline and let go. Escape stops."));
    section.append(action("Stop drawing", input.onStop, "quiet"));
    return section;
  }
  section.append(el("p", "draw-headline", p.report.headline));
  if (p.report.corrections.length) {
    section.append(el("ul", "draw-changes small", ...p.report.corrections.map(c => el("li", "", c.words))));
  }
  for (const flag of p.report.flags) section.append(el("p", "warning small", flag));
  section.append(el("div", "button-row",
    action("Use cleaned shape", () => input.onCleanup(true), input.cleanup ? "active-option" : "quiet", input.busy),
    action("Keep my stroke", () => input.onCleanup(false), input.cleanup ? "quiet" : "active-option", input.busy)));
  section.append(el("p", "small", "What is it?"),
    el("div", "tool-buttons place-library", ...p.allowed_kinds.map(kind => {
      const b = action(KIND_LABEL[kind], () => input.onKind(kind), "", input.busy);
      b.dataset.kind = kind;
      return b;
    })),
    el("p", "muted small", p.closed
      ? "A closed shape can be a deck, pergola, fire pit or planting bed. Sizes come from your drawing."
      : "The ends are not within 0.5 m of each other, so this can only be a fence."),
    el("div", "button-row", action("Draw again", input.onAgain, "quiet"), action("Stop drawing", input.onStop, "quiet")));
  return section;
}
