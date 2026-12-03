// The Stylized <-> Realistic toggle (UI guide §5.5 pill style, M9-02): one unchecked checkbox, so Stylized is
// the default. Plain DOM until the Solid shell (M2-10) wraps it. It only reports the choice; render/look.ts applies it.
import * as copy from "./copy.ts";
import type { Look } from "../render/post-plan.ts";

export interface LookToggle {
  element: HTMLElement;
  dispose(): void;
}

/** `apply` resolves when the look is on screen; a rejection puts the checkbox back and says so. */
export function createLookToggle(apply: (look: Look) => Promise<void>): LookToggle {
  const element = document.createElement("label");
  element.className = "look-toggle";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = false;
  const text = document.createElement("span");
  text.textContent = copy.lookRealistic;
  const note = document.createElement("small");
  note.setAttribute("role", "status");
  element.append(box, text, note);
  const onChange = async (): Promise<void> => {
    const want: Look = box.checked ? "realistic" : "stylized";
    box.disabled = true;
    note.textContent = want === "realistic" ? copy.lookLoading : "";
    try {
      await apply(want);
      note.textContent = "";
    } catch (error) {
      console.error("look switch failed", error);
      box.checked = want !== "realistic";
      note.textContent = copy.lookFailed;
    } finally {
      box.disabled = false;
    }
  };
  box.addEventListener("change", onChange);
  return { element, dispose: () => box.removeEventListener("change", onChange) };
}
