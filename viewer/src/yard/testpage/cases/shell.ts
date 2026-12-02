// Mounts the HUD shell and reports its layout boxes, so the phone and desktop layouts are measured, not assumed.
import "../../hud/tokens.css";
import { render } from "@solidjs/web";
import { AppHeader, VerbRail } from "../../hud/Shell";
import type { CaseResult } from "../main";

export async function run(): Promise<CaseResult> {
  const host = document.createElement("div");
  host.className = "yard-shell";
  document.body.style.margin = "0";
  document.body.appendChild(host);
  const body = document.createElement("div");
  body.className = "yard-body";
  const stage = document.createElement("div");
  stage.className = "yard-stage";
  stage.innerHTML = '<div class="yard-viewport"></div>';
  render(() => [
    AppHeader({ title: "My backyard", fact: "20 × 32 m", options: [{ letter: "A", name: "Terraces", active: true }, { letter: "B", name: "Patio", active: false }] }),
  ], host);
  host.appendChild(body);
  const rail = document.createElement("div");
  body.appendChild(rail);
  render(() => VerbRail({ active: "shape", onPick: () => {} }), rail);
  body.appendChild(stage);
  await new Promise(r => setTimeout(r, 50));
  const box = (el: Element | null) => { const r = el!.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height, bottom: r.bottom }; };
  const verbs = [...document.querySelectorAll(".yard-verb")].map(box);
  return {
    viewport: [innerWidth, innerHeight],
    scrollWidth: document.documentElement.scrollWidth,
    rail: box(document.querySelector(".yard-rail")),
    verbs,
    smallest: Math.min(...[...document.querySelectorAll("button, .yard-options a")].map(e => Math.min(e.getBoundingClientRect().width, e.getBoundingClientRect().height))),
    current: document.querySelector('[aria-current="page"]')?.textContent,
    pressed: document.querySelectorAll('.yard-verb[aria-pressed="true"]').length,
  };
}
