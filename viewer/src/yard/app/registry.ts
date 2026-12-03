// The surface registry (APP-01): one surface per verb, no reserved keys.
import { VERB_ORDER, type VerbId } from "../hud/keys.ts";
import type { Surface } from "./surface.ts";

/** Keys the app owns: verbs 1 to 6, undo (z), redo (Z), Escape, and P (the Precise panel, spec §12). Letters are matched case-insensitively. */
export const RESERVED_KEYS: readonly string[] = ["1", "2", "3", "4", "5", "6", "z", "Z", "Escape", "p", "P"];

export interface Registry {
  register(surface: Surface): void;
  get(verb: VerbId): Surface | undefined;
  /** Registered verbs in rail order. */
  verbs(): VerbId[];
}

export function createRegistry(): Registry {
  const surfaces = new Map<VerbId, Surface>();
  return {
    register(surface) {
      if (surfaces.has(surface.verb)) throw new Error(`surface for verb "${surface.verb}" is already registered`);
      for (const key of Object.keys(surface.keys ?? {})) {
        if (RESERVED_KEYS.includes(key) || RESERVED_KEYS.includes(key.toLowerCase())) throw new Error(`surface "${surface.verb}" key "${key}" is reserved`);
      }
      surfaces.set(surface.verb, surface);
    },
    get: (verb) => surfaces.get(verb),
    verbs: () => VERB_ORDER.filter((verb) => surfaces.has(verb)),
  };
}
