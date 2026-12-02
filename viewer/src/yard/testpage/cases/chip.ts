// Mounts the real Solid TruthChip and reports its DOM text, so the component is checked, not only its model.
import { render } from "@solidjs/web";
import { TruthChip } from "../../hud/TruthChip";
import type { CaseResult } from "../main";

export async function run(): Promise<CaseResult> {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const q = { v: 3.6, lo: 3.1, hi: 4.1, status: "designed" as const, unit: "m³" as const, prov: ["Design"], method: "cut and fill" };
  const dispose = render(() => [TruthChip({ quantity: q }), TruthChip({ quantity: q, preview: true })], host);
  const chips = [...host.querySelectorAll(".truth-chip")];
  const out = chips.map(c => ({
    text: c.querySelector(".truth-chip-text")!.textContent,
    badge: c.querySelector(".badge")!.textContent,
    italic: getComputedStyle(c.querySelector(".truth-chip-text")!).fontStyle,
  }));
  const button = chips[0].querySelector("button") as HTMLButtonElement;
  const closed = button.getAttribute("aria-expanded");
  button.click();
  await new Promise(r => setTimeout(r, 0));
  const popover = chips[0].querySelector(".truth-chip-popover");
  const result = {
    out, closed, open: button.getAttribute("aria-expanded"), label: button.getAttribute("aria-label"),
    popover: popover ? [...popover.querySelectorAll("dt,dd")].map(n => n.textContent) : null,
    controls: button.getAttribute("aria-controls") === popover?.id,
  };
  dispose();
  host.remove();
  return result;
}
