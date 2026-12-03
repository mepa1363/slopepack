// The Light surface (M7, M9): the sun and shadow study, the look toggle, Make it real and the photo overlay.
// Time, look, pictures and photos are view state, so Light dispatches no design ops (docs/YARD_APP.md).
import type { Surface } from "../../surface.ts";
import { createLightController } from "./controller.ts";
import { setController } from "./controllers.ts";
import { activeProjectId, createApi, rendererOf } from "./env.ts";
import { Panel } from "./Panel.tsx";
import { loadPlace } from "./place.ts";

const surface: Surface = {
  verb: "light",
  Panel,
  sceneLayer(host, ctx) {
    const controller = createLightController({
      host, store: ctx.store, renderer: rendererOf(ctx), phone: matchMedia("(pointer: coarse)").matches,
    });
    setController(ctx.store, controller);
    const id = activeProjectId();
    if (id !== null) {
      loadPlace(createApi(id)).then((place) => controller.setPlace(place), () => controller.setPlace({ reason: "the lot's place could not be read" }));
    }
    return () => { setController(ctx.store, null); controller.dispose(); };
  },
};
export default surface;
