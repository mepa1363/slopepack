// M5-01: mounts the real Solid CorrectionReport and reports its text and computed style.
import "../../hud/tokens.css";
import { render } from "@solidjs/web";
import { CorrectionReport } from "../../hud/CorrectionReport";
import type { DrawPreview } from "../../interact/freehand";
import type { CaseResult } from "../main";

export async function run(): Promise<CaseResult> {
  const preview = (await import("../../../../../tests/fixtures/yard/drawing/reports.json")).default.closed_cleaned as unknown as DrawPreview;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const dispose = render(() => CorrectionReport({ preview, cleanup: true, onCleanup: () => {} }), host);
  const text = (sel: string): string[] => [...host.querySelectorAll(sel)].map((n) => n.textContent ?? "");
  const card = host.querySelector(".correction-report")!;
  const style = getComputedStyle(card);
  const buttons = [...host.querySelectorAll("button")] as HTMLButtonElement[];
  const out = {
    headline: text(".correction-headline")[0], canBe: text(".correction-quiet"), changes: text(".correction-changes li"), flags: text(".correction-flag"),
    buttons: buttons.map((b) => b.textContent), pressed: buttons.map((b) => b.getAttribute("aria-pressed") === "true"),
    card: { background: style.backgroundColor, radius: style.borderTopLeftRadius },
    buttonHeights: buttons.map((b) => b.getBoundingClientRect().height),
  };
  dispose();
  host.remove();
  return out;
}
