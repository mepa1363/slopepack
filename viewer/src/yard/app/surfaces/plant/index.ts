// The Plant surface (SURF-build): single, hedge and bed planting, growth sliders, sun map and fit chips.
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";
import { plantLayer } from "./layer.ts";
import { plantTool } from "./tools.ts";

const surface: Surface = {
  verb: "plant",
  Panel,
  sceneLayer: plantLayer,
  tools: [plantTool],
  keys: {},
};
export default surface;
