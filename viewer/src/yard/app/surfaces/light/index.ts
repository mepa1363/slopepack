// The example surface: registers the Light verb with an empty scene layer and one no-op key. Real
// Light work (M7) edits this folder in place; it is the template for every other surface.
import { Group } from "three/webgpu";
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";

const surface: Surface = {
  verb: "light",
  Panel,
  sceneLayer(host) {
    const layer = new Group();
    layer.name = "yard-layer-light";
    host.root.add(layer);
    return () => { host.root.remove(layer); };
  },
  keys: { x: () => {} },
};
export default surface;
