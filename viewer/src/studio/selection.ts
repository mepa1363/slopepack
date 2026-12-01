// Which selection a key press or a stored tool acts on. Pure, so it is tested under plain node.
import type { ObjectKind } from "./types.ts";

export type SelectionKind = "object" | "feature";

/**
 * What Delete removes: the most recently chosen selection, and only if it still exists. A selection
 * restored from storage (nothing chosen this time) deletes nothing, and Delete never falls back to
 * the other kind, so it cannot remove something you did not just pick.
 */
export function deleteTarget(
  last: SelectionKind | null, objectId: string | null, featureId: string | null,
): { kind: SelectionKind; id: string } | null {
  if (last === "object" && objectId) return { kind: "object", id: objectId };
  if (last === "feature" && featureId) return { kind: "feature", id: featureId };
  return null;
}

/** A place tool stored for this session is armed only when an option is chosen; else dropped with a hint. */
export function placeToolState(stored: ObjectKind | null, slot: string | null):
  { tool: ObjectKind | null; clear: boolean; hint: string | null } {
  if (stored && slot == null) {
    return { tool: null, clear: true, hint: "Choose or add an option, then pick the object to place." };
  }
  return { tool: stored, clear: false, hint: null };
}
