// The example surface's panel (APP-01): a no-op that proves a surface mounts. The Light PR replaces it.
import * as copy from "../../../hud/copy.ts";
import type { AppContext } from "../../surface.ts";

export function Panel(_props: { ctx: AppContext }) {
  return <p class="yard-placeholder">{copy.lightPanelPlaceholder}</p>;
}
