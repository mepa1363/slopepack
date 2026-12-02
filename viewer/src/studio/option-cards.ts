// The homeowner's Compare cards: one per option, with soil to add (a range), usable area and the
// check counts. Every number is read from the engine's checks document (ADR 0028); none is computed
// here. No three.js import: this stays out of the lazy 3D chunk.
import type { ChecksDoc } from "../pack";
import type { WorkspaceContext } from "./context";
import { summaryLines } from "./summary-text.ts";
import type { Slot } from "./types";
import { action, el } from "./ui";

const SLOTS: Slot[] = ["A", "B", "C"];

export function optionCards(ctx: WorkspaceContext, data: ChecksDoc | null): HTMLElement {
  const names = ctx.draft.draft.options;
  const slots = SLOTS.filter(s => names[s]);
  const cards = slots.map(slot => {
    const checked = data?.options.find(o => o.option === slot);
    const summary = checked?.summary;
    const card = el("section", "option-card", el("h2", "", `${slot}. ${names[slot]}`));
    const objects = ctx.draft.draft.objects.filter(o => o.option === slot).length;
    if (!summary) {
      card.append(el("p", "muted", objects || ctx.draft.draft.features.some(f => f.option === slot)
        ? "Run checks to see this option's numbers." : "Nothing in this option yet."));
    } else {
      const lines = summaryLines(summary);
      card.append(el("dl", "option-summary",
        el("div", "", el("dt", "", "Soil to add"), el("dd", "", lines.soil)),
        el("div", "", el("dt", "", "Usable area"), el("dd", "", lines.usable)),
        el("div", "", el("dt", "", "Checks"), el("dd", "", lines.checks))));
      if (lines.placeholderNote) card.append(el("p", "muted small", lines.placeholderNote));
    }
    card.append(action("Ask for a change", () => { ctx.option(slot); ctx.open("Design"); }, "quiet"));
    return card;
  });
  return el("div", "option-cards",
    el("p", "muted", "Each one was checked against your real slope. Soil amounts are ranges, not single numbers."),
    el("div", "option-card-row", ...cards));
}
