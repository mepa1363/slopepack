// M9-01: the realistic pavers material loads its KTX2 set at 1k and builds a node PBR material.
import type { CaseContext, CaseResult } from "../main";

export async function run({ adapter, search }: CaseContext): Promise<CaseResult> {
  const res = search.get("res") === "2k" ? "2k" : "1k";
  const { createRealisticMaterials } = await import("../../render/materials/realistic");
  const materials = await createRealisticMaterials(adapter.renderer, res);
  const pavers = materials.get("pavers");
  const tex = materials.texture("pavers", "color");
  const out = {
    materialType: pavers.type,
    textureWidth: (tex.image as { width: number }).width,
    colorSpace: tex.colorSpace,
    kind: pavers.userData.kind,
    hasNormalNode: pavers.normalNode !== null,
  };
  materials.dispose();
  return out;
}
