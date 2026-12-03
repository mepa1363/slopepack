// What a drawn shape can become. The user picks after drawing; only the uses the document can build
// today are offered. The engine's own kinds (deck, pergola, ...) are not shown next to them.
import { drawnShapeOp, type DrawnContext as DrawContext, type DrawnUse } from "../../../interact/drawn-ops.ts";
import type { DrawPreview } from "../../../interact/freehand.ts";
import type { ReportInput } from "../../../hud/correction-report-model.ts";
import type { Store } from "../../store.ts";

export const USES: readonly DrawnUse[] = ["bed", "path", "patio", "lawn", "fence"];

/** The uses this shape can become now: a closed stroke can be a patio or a lawn. */
export function useChoices(preview: DrawPreview): DrawnUse[] {
  return preview.geometry.type === "Polygon" ? ["patio", "lawn"] : [];
}

/** The report's input with the uses in place of the engine's kinds (the engine's words stay as written). */
export function reportInput(preview: DrawPreview): ReportInput {
  return { report: preview.report, allowed_kinds: useChoices(preview) };
}

/** Make the shape. Returns words when it cannot be made (nothing changes), null when it was. */
export function commitUse(store: Store, preview: DrawPreview, use: DrawnUse, ctx: DrawContext): string | null {
  try {
    store.dispatch(drawnShapeOp(preview, use, ctx));
    return null;
  } catch (error) {
    if (error instanceof Error) return error.message;
    throw error;
  }
}
