// The post pipeline's node list per look and quality tier (M9-02). Pure data, so Node tests it and
// post.ts builds exactly this list. The realistic look adds TRAA (and SSR on the high tier); the
// low tier never has either. Stylized is the default look.
import type { Tier } from "./tiers.ts";

export type Look = "stylized" | "realistic";
export const DEFAULT_LOOK: Look = "stylized";

/** The ink outline is the storybook pass. The realistic look leaves it off; the selection ring stays. */
export const stylizedOutline = (look: Look): boolean => look === "stylized";

export type PostNode = "scene" | "gtao" | "ssr" | "velocity" | "traa" | "mask" | "outline" | "smaa";

/** Frames TRAA needs after the last change to converge, so the on-demand loop draws them and then idles. Provisional: not measured. */
export const TRAA_SETTLE_FRAMES = 16;

export function postNodes(look: Look, tier: Tier): PostNode[] {
  if (tier === "low") return ["scene", "mask", "outline"];
  if (look === "stylized") return ["scene", "gtao", "mask", "outline", "smaa"];
  // The outline is composited after TRAA (the ring is not blended into the history), but the mask pass shares TRAA's
  // camera jitter, so the ring can move by up to half a pixel between frames (ADR 0029, M9-02 notes).
  return tier === "high"
    ? ["scene", "gtao", "ssr", "velocity", "traa", "mask", "outline"]
    : ["scene", "gtao", "velocity", "traa", "mask", "outline"];
}
