// The Build surface (SURF-build): catalogue, ghost placement with snapping, handles and Precise.
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";
import { buildLayer } from "./layer.ts";
import { editTool, placeTool } from "./tools.ts";
import { buildSession, placeNow } from "./session.ts";

const nudge = (dx: number, dy: number) => (ctx: Parameters<NonNullable<Surface["keys"]>[string]>[0]): void => {
  const s = buildSession(ctx);
  s.ctl.nudge(dx, dy);
  s.redraw?.();
};
const removeSelected = (ctx: Parameters<NonNullable<Surface["keys"]>[string]>[0]): void => {
  const id = ctx.store.state.selection[0];
  if (id) buildSession(ctx).ctl.remove(id);
};

const surface: Surface = {
  verb: "build",
  Panel,
  sceneLayer: buildLayer,
  tools: [placeTool, editTool],
  keys: {
    r: (ctx) => { const s = buildSession(ctx); s.ctl.rotate(); s.redraw?.(); },
    Enter: (ctx) => { placeNow(ctx); },
    ArrowLeft: nudge(-1, 0), ArrowRight: nudge(1, 0), ArrowUp: nudge(0, 1), ArrowDown: nudge(0, -1),
    Delete: removeSelected, Backspace: removeSelected,
  },
};
export default surface;
