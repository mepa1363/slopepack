// The pairing tool: armed once a point on the photo is waiting, one tap on the 3D ground completes the pair.
// It takes the gesture (so the camera does not orbit under the tap); Escape drops the waiting point.
import type { Tool } from "../../surface.ts";
import { modelPoint } from "../../../hud/photo-pairing.ts";
import { pairingFor } from "./pairing.ts";

export const PAIR_TOOL = "light-pair";
const TAP_PX = 6;
let downAt: { x: number; y: number } | null = null;

export const pairTool: Tool = {
  id: PAIR_TOOL,
  down(e, ctx) {
    if (pairingFor(ctx.store).state().pending === null) return false;
    downAt = { x: e.clientX, y: e.clientY };
    return true;
  },
  up(e, ctx) {
    const start = downAt;
    downAt = null;
    if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > TAP_PX) return;
    const session = pairingFor(ctx.store);
    const hit = ctx.ground.pick(e);
    if (!hit) { session.setOffGround(true); return; }
    session.send({ type: "model", point: modelPoint(hit, ctx.ground.origin.h) });
    ctx.store.setTool(null);
  },
  cancel(ctx) {
    downAt = null;
    pairingFor(ctx.store).send({ type: "undo" });
  },
};
