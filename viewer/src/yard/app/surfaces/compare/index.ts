// The compare surface (SURF-compare, milestone M6): Compare, the history strip and chat, in one panel.
import type { Surface } from "../../surface.ts";
import { mountCompareLayer } from "./layer.ts";
import { Panel } from "./Panel.tsx";

const surface: Surface = { verb: "compare", Panel, sceneLayer: mountCompareLayer };
export default surface;
