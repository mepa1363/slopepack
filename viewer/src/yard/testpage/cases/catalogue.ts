// Mounts the catalogue drawer for a verb (?verb=build) and reports what a keyboard and a screen reader see:
// the role, the accessible name and the focus order of every item. Keys 1 to 6 switch the verb.
import "../../hud/tokens.css";
import { createSignal } from "solid-js";
import { render } from "@solidjs/web";
import { Catalogue } from "../../hud/Catalogue";
import { isTypingTarget, verbForEvent, VERB_ORDER, type VerbId } from "../../hud/keys";
import { VERBS } from "../../hud/Shell";
import type { CaseContext, CaseResult } from "../main";

export async function run({ canvas, search }: CaseContext): Promise<CaseResult> {
  canvas.style.display = "none";
  const host = document.createElement("div");
  document.body.appendChild(host);
  const [verb, setVerb] = createSignal<VerbId>((search.get("verb") as VerbId) ?? "build");
  const [picked, setPicked] = createSignal<string | null>(null);
  addEventListener("keydown", e => {
    if (isTypingTarget(e.target as HTMLElement)) return;
    const v = verbForEvent(e);
    if (v) setVerb(v);
  });
  render(() => Catalogue({ get verb() { return verb(); }, get picked() { return picked(); }, onPick: i => setPicked(i.id) }), host);
  (window as unknown as { __catalogue: () => unknown }).__catalogue = () => {
    const buttons = [...host.querySelectorAll("button")];
    return {
      verb: host.querySelector("section")?.getAttribute("data-verb"),
      label: host.querySelector("section")?.getAttribute("aria-label"),
      items: buttons.map(b => ({
        tag: b.tagName, role: b.getAttribute("role"), name: (b.querySelector(".name")?.textContent ?? "").trim(), full: (b.textContent ?? "").trim(), tabindex: b.tabIndex,
        hidden: !!b.closest("[aria-hidden='true']"), pressed: b.getAttribute("aria-pressed"),
        source: b.getAttribute("data-source"), thumbHidden: b.querySelector("svg")?.getAttribute("aria-hidden") ?? null,
      })),
    };
  };
  await new Promise(r => setTimeout(r, 50));
  return { shellVerbs: VERBS.map(v => v.id), keyVerbs: [...VERB_ORDER] };
}
