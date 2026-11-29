import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
const require = createRequire(
  new URL("../../spatial-canvas/editor/package.json", import.meta.url),
);
const Ajv = require("ajv"),
  here = new URL("./", import.meta.url),
  root = new URL("../../../", here);
const json = (path, base = here) =>
  JSON.parse(readFileSync(new URL(path, base), "utf8"));
const sha = (url) =>
  createHash("sha256").update(readFileSync(url)).digest("hex");
const schema = json("../exchange.schema.json"),
  rev = json("../../spatial-canvas/editor/revision.schema.json");
const ajv = new Ajv({ strict: false });
ajv.addSchema(rev);
ajv.addSchema(schema, "lab");
const validate = (name, records) => {
  const check = ajv.compile({ $ref: "lab#/definitions/" + name });
  for (const row of records)
    assert.ok(check(row), JSON.stringify(check.errors));
};
const evidence = "docs/rd-v3/ws3-rendering/evidence/";
const result = json(evidence + "render-results.json", root);
const sources = json("./assets/sources.json"),
  assets = json("./assets/manifest.json"),
  materials = json("./assets/materials.json");
validate("RenderResult", result);
validate("AssetManifest", assets);
validate("MaterialSpec", materials);
for (const row of result)
  for (const pass of row.passes)
    assert.equal(sha(new URL(pass.path, root)), pass.sha256);
for (const asset of assets) {
  const source = sources.find((s) => s.id === asset.id);
  assert.equal(
    sha(new URL("./assets/" + source.path, here)),
    asset.contentHash,
  );
  assert.deepEqual(
    materials.find((m) => m.id === asset.id.split("/")[0]).repeatM,
    source.dimensionsM,
  );
}
const summary = json(evidence + "summary.json", root);
assert.equal(summary.projectionMatrixMaxDifference, 0);
assert.equal(result.length, 64);
console.log(
  result.length +
    " verified renders; " +
    assets.length +
    " asset hashes; " +
    materials.length +
    " metric material specifications",
);
