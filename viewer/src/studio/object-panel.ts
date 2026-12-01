// The Design panel for placed objects: the library, and each object's engine values and checks.
// Every number and every pass, fail or unknown here is read from the engine's checks document; this
// module computes none of them. A check on a placeholder rule is labelled "placeholder" and shows
// the indicative result next to `unknown`.
import type { ObjectCheck, ObjectRuleCheck, Quantity } from "../pack";
import { groundSigmaText } from "./structures-view.ts";
import { KIND_LABEL, OBJECT_LIBRARY, ROTATE_STEP_DEG } from "./objects3d.ts";
import type { DraftObject, ObjectKind } from "./types";
import { action, el } from "./ui";

export const CHECK_LABEL: Record<string, string> = {
  inside_lot: "Inside the lot",
  clear_of_house: "Clear of the house",
  ground_under_object: "Measured ground under it",
  deck_above_ground: "Deck floor above the ground",
  deck_min_setback: "Setback from the lot line",
  deck_rail_height: "Rail height",
  pergola_max_height: "Pergola height",
  fire_pit_clear_of_house: "Fire pit clear of the house",
  fire_pit_clear_of_fence: "Fire pit clear of a fence",
};

const UNIT: Record<string, string> = { m: "m", m2: "m²", m3: "m³", pct: "%", count: "" };

/** A value with its uncertainty or range; an unknown value says why. Never a bare number. */
export function quantityText(q: Quantity | null): string {
  if (!q) return "not applicable";
  if (q.value == null) return `unknown · ${q.reason ?? "no data"}`;
  const unit = UNIT[q.unit] ?? q.unit;
  const range = q.sigma != null ? ` ± ${q.sigma.toFixed(2)}` : q.low != null && q.high != null ? ` (${q.low.toFixed(2)} to ${q.high.toFixed(2)})` : "";
  return `${q.value.toFixed(2)}${range} ${unit}${q.status === "inferred" ? " · inferred ground" : ""}`.trim();
}

/** "pass", "fail" or "unknown", and for a placeholder rule the word placeholder with the indicative result. */
export function checkBadges(c: ObjectRuleCheck): { status: string; placeholder: string | null } {
  return {
    status: c.status,
    placeholder: c.rule_status === "placeholder" ? `placeholder${c.indicative ? ` · would be ${c.indicative}` : ""}` : null,
  };
}

export interface PanelInput {
  slot: string | null;
  objects: DraftObject[];
  checks: ObjectCheck[] | null;
  /** "current" when the checks match the draft, else the panel says they are out of date. */
  checksStatus: "missing" | "current" | "stale";
  placing: ObjectKind | null;
  selected: string | null;
  /** Freehand drawing is armed (ADR 0024). */
  drawing: boolean;
  onDraw: () => void;
  onTool: (kind: ObjectKind | null) => void;
  onSelect: (id: string | null) => void;
  onTurn: (id: string, deltaDeg: number) => void;
  onDelete: (id: string) => void;
  /** Ground sigma under each object, from the checks provenance (never from the draft). */
  groundSigma: Record<string, number | null>;
}

export function libraryPanel(input: PanelInput): HTMLElement {
  const buttons: HTMLButtonElement[] = OBJECT_LIBRARY.map(item => {
    const b = action(item.label, () => input.onTool(input.placing === item.kind ? null : item.kind),
      input.placing === item.kind ? "active-option" : "", input.slot == null);
    b.setAttribute("aria-pressed", String(input.placing === item.kind));
    b.title = item.hint;
    b.dataset.kind = item.kind;
    return b;
  });
  const draw = action("Draw shape", input.onDraw, input.drawing ? "active-option" : "", input.slot == null);
  draw.setAttribute("aria-pressed", String(input.drawing));
  draw.title = "Sketch an outline on the 3D yard, then say what it is.";
  draw.dataset.kind = "draw";
  buttons.push(draw);
  const active = OBJECT_LIBRARY.find(i => i.kind === input.placing);
  return el("section", "object-library", el("h2", "", "Place"),
    el("div", "tool-buttons place-library", ...buttons),
    el("p", "tool-note muted", input.slot == null ? "Choose an option first: objects belong to an option."
      : active ? `${active.hint} Escape stops placing.` : "Choose an object, then click the 3D yard. Drag an object to move it; drag the round handle to turn it."));
}

function ruleRow(c: ObjectRuleCheck): HTMLElement {
  const badges = checkBadges(c);
  return el("li", `object-check ${c.status}`,
    el("span", `chip ${c.status}`, c.status),
    el("strong", "", CHECK_LABEL[c.name] ?? c.name),
    badges.placeholder ? el("span", "badge placeholder", badges.placeholder) : null,
    el("small", "muted", c.reason));
}

function valueRows(o: ObjectCheck): [string, Quantity | null][] {
  return [
    ["Footprint", o.footprint_area_m2], ["Length", o.length_m], ["Ground height", o.ground_height_m],
    ["Ground drop across it", o.ground_drop_m], ["Floor level", o.floor_level_m],
    ["Clearance, lowest", o.clearance_min_m], ["Clearance, far end", o.clearance_far_end_m],
    ["Soil to add", o.soil_to_add_m3],
  ].filter(([, q]) => q != null) as [string, Quantity | null][];
}

export function objectsPanel(input: PanelInput): HTMLElement {
  const section = el("section", "evidence objects-panel", el("h3", "", "Placed objects"));
  if (input.slot == null) { section.append(el("p", "muted small", "Choose an option to place objects.")); return section; }
  if (!input.objects.length) {
    section.append(el("p", "muted small", "Nothing placed in this option yet."));
    return section;
  }
  if (input.checksStatus !== "current") {
    section.append(el("p", "warning small", "Checks are missing or out of date. Use Check drawing to run them."));
  }
  const byId = new Map((input.checks ?? []).map(c => [c.id, c]));
  input.objects.forEach((o, i) => {
    const checked = input.checksStatus === "current" ? byId.get(o.id) : undefined;
    const picked = input.selected === o.id;
    const card = el("article", `object-card ${picked ? "selected" : ""}`,
      el("div", "row", action(`${KIND_LABEL[o.kind]} ${i + 1}`, () => input.onSelect(picked ? null : o.id), `feature-select ${picked ? "selected-view" : ""}`),
        el("span", "badge designed", "Designed by you")),
      el("small", "muted", `${Object.values(o.params).some(p => p.source === "user-set") ? "Size from your drawing; other values are defaults." : "Sizes are defaults (none typed)."} ${groundSigmaText(input.checksStatus, input.groundSigma[o.id])} Placed ${o.provenance.acquired}.`));
    if (picked) {
      card.append(el("div", "button-row",
        action("Turn left", () => input.onTurn(o.id, -ROTATE_STEP_DEG), "quiet"),
        action("Turn right", () => input.onTurn(o.id, ROTATE_STEP_DEG), "quiet"),
        action("Delete", () => input.onDelete(o.id), "quiet danger")));
    }
    if (checked) {
      card.append(el("dl", "object-values", ...valueRows(checked).map(([name, q]) =>
        el("div", "", el("dt", "", name), el("dd", "", quantityText(q))))),
        el("ul", "object-checks", ...checked.checks.map(ruleRow)));
    }
    section.append(card);
  });
  return section;
}
