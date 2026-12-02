// Mounts the real Solid TruthChip and reports its DOM text, so the component is checked, not only its model.
import { render } from "@solidjs/web";
import { TruthChip } from "../../hud/TruthChip";
import type { CaseResult } from "../main";

export function run(): CaseResult {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const q = { v: 3.6, lo: 3.1, hi: 4.1, status: "designed", unit: "m³" as const, prov: ["Design"], method: "cut and fill" };
  const dispose = render(() => [TruthChip({ quantity: q }), TruthChip({ quantity: q, preview: true })], host);
  const chips = [...host.querySelectorAll(".truth-chip")];
  const out = chips.map(c => ({
    text: c.querySelector(".truth-chip-text")!.textContent,
    badge: c.querySelector(".badge")!.textContent,
    italic: getComputedStyle(c.querySelector(".truth-chip-text")!).fontStyle,
  }));
  (chips[0].querySelector("button") as HTMLButtonElement).click();
  return { out, dispose: typeof dispose };
}
