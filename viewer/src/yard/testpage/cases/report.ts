// M5-01: mounts the real Solid CorrectionReport and reports its text and computed style.
import "../../hud/tokens.css";
import { render } from "@solidjs/web";
import { CorrectionReport } from "../../hud/CorrectionReport";
import type { DrawReport } from "../../interact/freehand";
import type { CaseResult } from "../main";

export async function run(): Promise<CaseResult> {
  const report: DrawReport = {
    headline: "Cleaned up a closed shape, 4.0 m by 6.0 m.", closed: true, gap_m: 0.1, kept_raw: false, total_change_m: 0.18,
    corrections: [{ step: "smooth", words: "Smoothed the wobble (up to 0.12 m).", size_m: 0.12 }, { step: "square", words: "Squared the corners.", size_m: 0.06 }],
    flags: ["A corner is 4° off square, so I left it."],
  };
  const host = document.createElement("div");
  document.body.appendChild(host);
  const dispose = render(() => CorrectionReport({ report, cleanup: true, onCleanup: () => {} }), host);
  const text = (sel: string): string[] => [...host.querySelectorAll(sel)].map((n) => n.textContent ?? "");
  const card = host.querySelector(".correction-report")!;
  const style = getComputedStyle(card);
  const buttons = [...host.querySelectorAll("button")] as HTMLButtonElement[];
  const out = {
    headline: text(".correction-headline")[0], changes: text(".correction-changes li"), flags: text(".correction-flag"),
    buttons: buttons.map((b) => b.textContent), pressed: buttons.map((b) => b.getAttribute("aria-pressed") === "true"),
    card: { background: style.backgroundColor, radius: style.borderTopLeftRadius },
    buttonHeights: buttons.map((b) => b.getBoundingClientRect().height),
    flagColor: getComputedStyle(host.querySelector(".correction-flag")!).color,
  };
  dispose();
  host.remove();
  return out;
}
