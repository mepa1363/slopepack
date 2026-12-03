// The Paint surface (M5): the ink tool (a drawn shape, reviewed by the engine, then chosen), the brush
// tool (ground paint classes) and the scene layer (splat blend, near-field grass, wind). All edits go
// through `ctx.store.dispatch`; paint and drawn shapes never change the measured ground.
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";
import { paintLayer } from "./layer.ts";
import { sessionOf } from "./session.ts";
import { brushTool, inkTool } from "./tools.ts";

const surface: Surface = {
  verb: "paint",
  Panel,
  sceneLayer: paintLayer,
  tools: [inkTool, brushTool],
  keys: {
    "[": (ctx) => sessionOf(ctx.store).stepRadius(-1),
    "]": (ctx) => sessionOf(ctx.store).stepRadius(1),
  },
};
export default surface;
