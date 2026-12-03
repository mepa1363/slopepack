// The lazy HUD entry (M2-15, M2-17): everything Solid in Studio lives behind this one dynamic import,
// so Solid, TruthChip and the shell stay out of the first-frame set (ADR 0029).
import { render } from "@solidjs/web";
import { MeasureReadout } from "./MeasureReadout.tsx";
import { measureRows, type Prov } from "./measure-model.ts";
import type { HeightBasis, Measurement } from "../interact/measure.ts";

/** Draw the readout into `node`; the returned function removes it. */
export function mountMeasureReadout(node: HTMLElement, m: Measurement, provFor: (basis: HeightBasis) => Prov | undefined): () => void {
  return render(() => <MeasureReadout rows={measureRows(m, provFor)} />, node);
}
