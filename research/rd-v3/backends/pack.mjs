// node research/rd-v3/backends/pack.mjs /tmp/rd3-l4/moderate/appearance.gltf
import { createHash } from "node:crypto";
import { readFile, writeFile, stat } from "node:fs/promises";
import { NodeIO, PropertyType } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup } from "@gltf-transform/functions";
const file = process.argv[2];
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS);
const digest = (v) => createHash("sha256").update(v).digest("hex");
function snapshot(doc) {
  const accessor = (a) => [
    a.getType(),
    a.getNormalized(),
    digest(
      Buffer.from(
        a.getArray().buffer,
        a.getArray().byteOffset,
        a.getArray().byteLength,
      ),
    ),
  ];
  const nodes = doc
    .getRoot()
    .listNodes()
    .map((n) => {
      const attrs = (p) =>
        p
          .listSemantics()
          .sort()
          .map((s) => [s, accessor(p.getAttribute(s))]);
      const instance = n.getExtension("EXT_mesh_gpu_instancing");
      return [
        n.getName(),
        n.getWorldMatrix(),
        instance ? attrs(instance) : null,
        n
          .getMesh()
          ?.listPrimitives()
          .map((p) => [
            p.getMode(),
            attrs(p),
            p.getIndices() ? accessor(p.getIndices()) : null,
          ]),
      ];
    });
  return nodes;
}
const samples = [];
for (let i = 0; i < 3; i++) {
  const start = performance.now(),
    doc = await io.read(file),
    control = snapshot(doc);
  const direct = await io.writeBinary(doc);
  await doc.transform(
    dedup({ propertyTypes: [PropertyType.ACCESSOR, PropertyType.TEXTURE] }),
  );
  const packed = await io.writeBinary(doc);
  const reloaded = await io.readBinary(packed);

  const replay = snapshot(reloaded);
  const changes = [];
  const geometryOnly = (rows) =>
    rows.filter(([, , , primitives]) => primitives !== undefined);
  const controlHash = digest(JSON.stringify(geometryOnly(control)));
  const replayHash = digest(JSON.stringify(geometryOnly(replay)));
  if (controlHash !== replayHash) throw Error("Mesh changed in packed GLB");
  if (control.length !== replay.length) throw Error("Unexpected node count");
  for (let k = 0; k < control.length; k++) {
    const delta = Math.max(
      ...control[k][1].map((x, i) => Math.abs(x - replay[k][1][i])),
    );
    if (delta > 0)
      changes.push({
        node: k,
        name: control[k][0],
        maxMatrixElementDelta: delta,
      });
    if (delta > 1e-12) throw Error("Node transform changed materially");
  }

  samples.push({
    rawJsonBytes: (await stat(file)).size,
    baselineGlbBytes: direct.byteLength,
    dedupGlbBytes: packed.byteLength,
    geometryHash: controlHash,
    nonMeshMatrixRoundoff: changes,
    packedSha256: digest(packed),
    roundTripMs: performance.now() - start,
  });
}
const result = {
  sourceSha256: digest(await readFile(file)),
  package: "@gltf-transform/{core,extensions,functions} 4.5.1",
  samples,
};
await writeFile(
  new URL("../../../docs/rd-v3/evidence/gltf-transform.json", import.meta.url),
  JSON.stringify(result, null, 2) + "\n",
);
