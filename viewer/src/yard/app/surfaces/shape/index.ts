// The Shape surface (M3-11b): level terraces (a pad with a level, wall or gentle-slope edges) and rough
// sketch strokes (concept, never checked), with the grading preview and the engine's numbers beside it.
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";
import { shapeLayer } from "./layer.ts";
import { bermTool, brushTool, padTool, pathTool, stepsTool } from "./tools.ts";

const surface: Surface = {
  verb: "shape",
  Panel,
  sceneLayer: shapeLayer,
  tools: [padTool, pathTool, stepsTool, bermTool, brushTool],
};
export default surface;
