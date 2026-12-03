// Plant controller (SURF-build): single, hedge and bed planting as ops through `store.dispatch`.
// Spacing and density start from the species' mature spread (a default, labelled so in the panel);
// a placement the document refuses throws with the reason and changes nothing.
import type { Store } from "../../store.ts";
import * as copy from "../../../hud/copy.ts";
import { speciesById } from "../../../catalog/species.ts";
import { bedMassOp, hedgeOp, singlePlantOp } from "../../../doc/plants.ts";
import type { HouseFrame, Pt } from "../../../interact/snap.ts";

export interface SiteInfo { frame: HouseFrame | null; segments: [Pt, Pt][] }
export interface PlantDeps { store: Store; mint: () => string; today: () => string; site: SiteInfo }
export type PlantMode = "single" | "hedge" | "bed";
type Slot = "A" | "B" | "C";

const SPACING_STEP_M = 0.05;
const SPACING_MIN_M = 0.3;
/** Starting spacing for a hedge: half the mature spread, on the 0.05 m grid, never under 0.3 m. */
export function defaultSpacing(spread: number): number {
  return Math.max(SPACING_MIN_M, Math.round(spread * 0.5 / SPACING_STEP_M) * SPACING_STEP_M);
}
/** Starting density for a bed: one plant per spread squared (plants/m2). */
export function defaultDensity(spread: number): number {
  return 1 / (spread * spread);
}

/** The option being edited: the app's `active` when it has one, else the first that exists, else A. */
export function activeOption(store: Store): Slot {
  const a = (store.state as unknown as { active?: Slot }).active;
  return a ?? ((["A", "B", "C"] as const).find((k) => Object.hasOwn(store.state.doc.options, k)) ?? "A");
}

export function createPlantController(deps: PlantDeps) {
  const { store, mint, today } = deps;
  let species: string | null = null;
  let mode: PlantMode = "single";
  const meta = () => ({ origin: "hand", at: today() });
  const option = (): Slot => {
    const a = activeOption(store);
    if (!Object.hasOwn(store.state.doc.options, a)) {
      store.dispatch({ op: "set_option", op_id: mint(), origin: "hand", at: today(), action: "create", slot: a, name: `Option ${a}` });
    }
    return a;
  };
  const need = (): string => {
    if (!species) throw new Error(copy.pickPlantFirst);
    return species;
  };
  const spread = (): number => speciesById(need())!.mature_spread_m;
  const countOf = (op: unknown): number => ((op as { op: string; ops?: unknown[] }).op === "batch" ? (op as { ops: unknown[] }).ops.length : 1);

  return {
    pick(id: string): void {
      if (!speciesById(id)) throw new Error(copy.notInCatalogue(id));
      species = id;
    },
    species: (): string | null => species,
    setMode(m: PlantMode): void { mode = m; },
    mode: (): PlantMode => mode,
    spacing: (): number => defaultSpacing(spread()),
    density: (): number => defaultDensity(spread()),
    cancel(): void { species = null; },

    single(at: Pt): void {
      store.dispatch(singlePlantOp({ species: need(), option: option(), at }, mint, meta()));
    },
    /** A hedge from `a` to `b` at the starting spacing. Returns how many plants. */
    hedge(a: Pt, b: Pt): number {
      const op = hedgeOp({ species: need(), option: option(), line: [a, b], spacing_m: defaultSpacing(spread()) }, mint, meta());
      store.dispatch(op);
      return countOf(op);
    },
    /** Mass planting inside a bed at the starting density. Returns how many plants. */
    fillBed(bedId: string): number {
      const op = bedMassOp(store.state.doc, { bed_id: bedId, species: need(), density_per_m2: defaultDensity(spread()) }, mint, meta());
      store.dispatch(op);
      return countOf(op);
    },
  };
}
export type PlantController = ReturnType<typeof createPlantController>;
