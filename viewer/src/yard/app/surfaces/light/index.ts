// The example surface: registers the Light verb with an empty scene layer, one no-op key and a probe tool
// that shows how a tool uses `ctx.ground.pick`. Real Light work (M7) edits this folder in place; it is the
// template for every other surface.
import { Group } from "three/webgpu";
import type { Surface } from "../../surface.ts";
import { Panel } from "./Panel.tsx";
import { setLastPick } from "./probe.ts";

const surface: Surface = {
  verb: "light",
  Panel,
  sceneLayer(host) {
    const layer = new Group();
    layer.name = "yard-layer-light";
    host.root.add(layer);
    return () => { host.root.remove(layer); };
  },
  tools: [{
    id: "probe",
    down(e, ctx) {
      setLastPick(ctx.ground.pick(e));
      return false; // a click, not a gesture: the camera keeps working
    },
  }],
  keys: { x: () => {} },
};
export default surface;
