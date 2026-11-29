import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const root = new URL("../../", import.meta.url);
const json = (path) => JSON.parse(readFileSync(new URL(path, root)));
const digest = (path) =>
  createHash("sha256")
    .update(readFileSync(new URL(path, root)))
    .digest("hex");
const rd = "research/rd-v3/",
  docs = "docs/rd-v3/evidence/";
const fixture = json(rd + "benchmark.json");
const schema = json(rd + "exchange.schema.json");
const Ajv = createRequire(
  new URL("../spatial-canvas/editor/package.json", import.meta.url),
)("ajv");
const ajv = new Ajv({ allowUnionTypes: true, validateFormats: false });
ajv.addSchema(json("research/spatial-canvas/editor/revision.schema.json"));
ajv.addSchema(schema);
const validate = ajv.getSchema(schema.$id + "#/definitions/RenderResult");
const seen = new Set();
for (const row of json(docs + "offline/matched-results.json")) {
  assert.ok(validate(row), ajv.errorsText(validate.errors));
  const q = row.request;
  const entry = Object.values(fixture.sites).find(
    (f) => f.siteHash === q.siteHash,
  );
  assert.equal(q.revisionHash, entry.revisionHash);
  assert.deepEqual(
    q.camera,
    entry.cameras.find((c) => c.id === q.camera.id),
  );
  assert.deepEqual(q.viewport, [960, 540]);
  assert.deepEqual(q.lighting, fixture.lighting);
  for (const p of row.passes) assert.equal(digest(p.path), p.sha256);
  seen.add([q.siteHash, q.camera.id, q.quality].join("/"));
}
assert.equal(seen.size, 72);
const observations = json(rd + "reconstruction/observations.json");
for (const [name, r] of Object.entries(observations.sites)) {
  assert.equal(r.siteHash, fixture.sites[name].siteHash);
  assert.equal(
    digest(rd + "reconstruction/" + r.assetFile),
    r.asset.contentHash,
  );
}
const offline = json(docs + "offline/offline.json").rows;
assert.equal(offline.length, 23);
for (const r of offline) {
  assert.ok(r.importedSunDirectionErrorDeg < 0.05);
  assert.equal(digest(docs + "offline/" + r.image), r.sha256);
}
const accepted = json(rd + "canvas/evidence/journey.json").result;
const saved = json(rd + "canvas/evidence/render.json");
assert.notEqual(accepted.originalHash, accepted.branchHash);
assert.notEqual(accepted.branchHash, accepted.reloadedHash);
assert.equal(accepted.reloadedHash, saved.request.revisionHash);
assert.equal(digest(rd + "canvas/evidence/view.jpg"), saved.passes[0].sha256);
const residential = json(rd + "canvas/evidence/private-replay.json");
assert.equal(residential.page_errors, 0);
for (const field of [
  "private_render_receipt_checked",
  "both_reopened_views_byte_identical",
  "bounded_ground_and_deck_movement_checked",
  "inspection_draws_accepted_ground_and_exits_on_layer_change",
  "rejected_scan_withheld_mesh_and_design_preserved",
])
  assert.equal(residential.deck_concept[field], true);
const ai = json(docs + "local-enhancement/results.json");
assert.equal(ai.external_inference_calls, 0);
assert.equal(ai.rows.length, 6);
for (const r of ai.rows)
  assert.equal(digest(docs + "local-enhancement/" + r.image), r.sha256);
const multiview = json(docs + "multiview/run/results.json");
assert.equal(multiview.rows.length, 3);
for (const r of multiview.rows)
  assert.equal(digest(docs + "multiview/run/" + r.image), r.sha256);
const prod = json(docs + "backends/product-export.json");
const versionControl = json(docs + "backends/webgl-r170.json");
assert.equal(prod.sharedGltfSha256, versionControl.sharedGltfSha256);
assert.equal(prod.rows.length, 3);
assert.deepEqual(prod.camera, versionControl.rows[0].camera);
for (const row of prod.rows) {
  assert.equal(row.geometryHash, versionControl.rows[0].geometryHash);
  assert.equal(row.triangles, 3980);
  assert.ok(row.geometry_error_m < 0.00001);
}
assert.equal(
  digest(docs + "backends/product-export.png"),
  prod.rows[0].rgbSha256,
);
const src = json(docs + "local-enhancement/conditioning.json");
for (const [file, hash] of Object.entries(src.checksums))
  assert.equal(digest(docs + "local-enhancement/" + file), hash);
const full = offline.find(
  (r) => r.site === "moderate" && r.camera.id === "eye-se",
);
const baseline = json(docs + "full-appearance/webgpu-r187.json").rows[0];
for (const mode of ["webgpu-r187", "pathtrace"]) {
  const receipt = json(docs + "full-appearance/" + mode + ".json");
  assert.equal(receipt.sharedGltfSha256, full.gltfSha256);
  assert.equal(receipt.rows.length, 3);
  for (const r of receipt.rows) {
    assert.equal(r.status, "measured");
    assert.deepEqual(r.camera, full.camera);
    assert.deepEqual(r.viewport, [960, 540]);
    for (const field of [
      "siteHash",
      "revisionHash",
      "geometryHash",
      "triangles",
      "view",
      "projection",
      "actualLightEnu",
    ])
      assert.deepEqual(r[field], baseline[field]);
    if (mode === "pathtrace") assert.equal(r.counts.min, 12);
    if (r.repeat === 1)
      assert.equal(
        digest(docs + "full-appearance/" + mode + ".png"),
        r.image.sha256,
      );
  }
}
console.log(
  "Verified 72 matched tier captures, 23 offline render receipts, 9 enhancement runs, 3 production exports, 6 PBR frontend trials, 3 registered observations and editor reload.",
);
