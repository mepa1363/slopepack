// The sun's date and time controls (UI guide §5.10): three study dates and a 06:00-21:00 slider in 30-minute
// steps, in Calgary clock time. Plain DOM until the Solid shell (M2-10) wraps it. Words come from copy.ts.
import * as copy from "./copy.ts";
import { studySlots } from "../render/sun.ts";
import { time24 } from "./format.ts";

export interface TimeBar {
  element: HTMLElement;
  /** A line under the controls ("The sun is low…"); empty text clears it. */
  setNote(text: string): void;
  /** The chosen local date (YYYY-MM-DD) and minutes after midnight. */
  value(): { isoDate: string; minutes: number };
  dispose(): void;
}

const DEFAULT_DATE = "2026-06-21", DEFAULT_MINUTES = 16 * 60;
// The choice survives a scene rebuild (layer toggles, placing objects), as the camera does.
let remembered = { isoDate: DEFAULT_DATE, minutes: DEFAULT_MINUTES };
const dayLabel = (iso: string): string => new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", timeZone: "UTC" });

/** The date and minutes the bar will show next, so the sun can start where the bar starts. */
export const rememberedTime = (): { isoDate: string; minutes: number } => ({ ...remembered });

export function createTimeBar(onChange: (isoDate: string, minutes: number) => void): TimeBar {
  const slots = studySlots();
  const element = document.createElement("div");
  element.className = "time-bar";
  element.setAttribute("role", "group");
  element.setAttribute("aria-label", copy.timeBarLabel);
  const date = document.createElement("select");
  date.setAttribute("aria-label", copy.timeBarDate);
  for (const d of slots.dates) { const o = document.createElement("option"); o.value = d; o.textContent = dayLabel(d); date.append(o); }
  date.value = remembered.isoDate;
  const time = document.createElement("input");
  time.type = "range";
  time.min = String(6 * 60); time.max = String(21 * 60); time.step = "30"; time.value = String(remembered.minutes);
  time.setAttribute("aria-label", copy.timeBarTime);
  const readout = document.createElement("output");
  const note = document.createElement("small");
  note.setAttribute("role", "status");
  const show = (): void => {
    const m = Number(time.value), text = time24(Math.floor(m / 60), m % 60);
    readout.textContent = text;
    time.setAttribute("aria-valuetext", text); // a screen reader says 16:00, not 960
  };
  const changed = (): void => { show(); remembered = { isoDate: date.value, minutes: Number(time.value) }; onChange(date.value, Number(time.value)); };
  date.addEventListener("change", changed);
  time.addEventListener("input", changed);
  show();
  element.append(date, time, readout, note);
  return {
    element,
    setNote: text => { note.textContent = text; },
    value: () => ({ isoDate: date.value, minutes: Number(time.value) }),
    dispose: () => { date.removeEventListener("change", changed); time.removeEventListener("input", changed); element.remove(); },
  };
}
