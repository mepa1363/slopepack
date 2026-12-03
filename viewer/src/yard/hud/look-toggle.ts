// The Stylized <-> Realistic toggle (UI guide §5.5 pill style, M9-02): one unchecked checkbox, so Stylized is
// the default. Plain DOM until the Solid shell (M2-10) wraps it. It only reports the choice; render/look.ts applies it.
import * as copy from "./copy.ts";
import type { Look } from "../render/post-plan.ts";

export interface LookToggle {
  element: HTMLElement;
  dispose(): void;
}

/** `apply` resolves when the look is on screen; a rejection puts the checkbox back and says so. */
export function createLookToggle(apply: (look: Look) => Promise<void>, initial: Look = "stylized"): LookToggle {
  const element = document.createElement("div");
  element.className = "look-toggle";
  const label = document.createElement("label");
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = initial === "realistic";
  const text = document.createElement("span");
  text.textContent = copy.lookRealistic;
  const note = document.createElement("small");
  note.setAttribute("role", "status");
  label.append(box, text);
  element.append(label, note);
  let busy = false;
  const onChange = async (): Promise<void> => {
    const want: Look = box.checked ? "realistic" : "stylized";
    if (busy) { box.checked = !box.checked; return; } // ignore changes while a switch is loading; keeps keyboard focus
    busy = true;
    box.setAttribute("aria-busy", "true");
    note.textContent = want === "realistic" ? copy.lookLoading : "";
    try {
      await apply(want);
      note.textContent = "";
    } catch (error) {
      console.error("look switch failed", error);
      box.checked = want !== "realistic";
      note.textContent = copy.lookFailed;
    } finally {
      busy = false;
      box.removeAttribute("aria-busy");
    }
  };
  box.addEventListener("change", onChange);
  return { element, dispose: () => box.removeEventListener("change", onChange) };
}
