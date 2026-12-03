// The Precise disclosure (UI guide §5.13, spec §11): engine param names, the absolute CGVD2013
// level with its sigma, and the provenance record. Pure: strings come from copy.ts and format.ts.
// A value the engine has not answered is the words "Not known", never a dash or a zero.
import type { Doc } from "../doc/document.ts";
import type { UpdateOp } from "../doc/ops.ts";
import * as copy from "./copy.ts";
import { height2, heightSigma } from "./format.ts";

type DraftObject = Doc["objects"][number];
/** Sizes change the footprint, so they are edited with the edge handles (apply.ts needs both together). */
const SIZE_PARAMS = ["length_m", "width_m", "diameter_m"];
export interface PreciseRow { name: string; label: string; value: string; editable: boolean; /** The unformatted number of an editable row. */ raw?: number }
export interface EngineValues { floor_level_m?: number | null; sigma_v_m?: number | null }

export function preciseRows(o: DraftObject, engine: EngineValues | undefined): PreciseRow[] {
  const rows: PreciseRow[] = Object.entries(o.params).map(([name, p]): PreciseRow => ({
    name, label: name, raw: typeof p.value === "number" ? p.value : undefined, editable: typeof p.value === "number" && !SIZE_PARAMS.includes(name),
    value: typeof p.value === "number" ? height2(p.value) : String(p.value),
  }));
  if (o.kind === "deck") {
    rows.push({
      name: "floor_level_m", label: "floor_level_m", editable: false,
      value: engine?.floor_level_m == null ? copy.unknown(copy.preciseEngineNotKnown) : heightSigma(engine.floor_level_m, engine.sigma_v_m),
    });
  }
  const sigma = engine?.sigma_v_m ?? o.provenance.sigma_v_m;
  rows.push(
    { name: "source", label: copy.preciseLabelSource, value: o.provenance.source, editable: false },
    { name: "method", label: copy.preciseLabelMethod, value: o.provenance.method, editable: false },
    { name: "acquired", label: copy.preciseLabelDate, value: o.provenance.acquired, editable: false },
    { name: "status", label: copy.preciseLabelStatus, value: o.provenance.status, editable: false },
    { name: "sigma_v_m", label: copy.preciseLabelSigma, value: sigma == null ? copy.unknown(copy.preciseEngineNotKnown) : height2(sigma), editable: false },
  );
  return rows;
}

/** A typed number becomes one `update` op, src "user". Sizes are refused here: use the handles. */
export function preciseEditOp(o: DraftObject, name: string, value: number, meta: { opId: string; at: string }): UpdateOp {
  if (SIZE_PARAMS.includes(name)) throw new Error("Change a size with the handles on the object.");
  if (!(name in o.params) || !Number.isFinite(value)) throw new Error(`${name} cannot be set to that.`);
  return { op: "update", op_id: meta.opId, origin: "hand", at: meta.at, id: o.id, values: { [name]: { v: value, src: "user" } } };
}
