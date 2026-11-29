import assert from "node:assert/strict";
import test from "node:test";
import Ajv from "../spatial-canvas/editor/node_modules/ajv/dist/ajv.js";
import { base, History } from "../spatial-canvas/editor/engine.js";
import { contentHash } from "./identity.mjs";
import fixture from "./benchmark.json" with { type: "json" };
import schema from "./exchange.schema.json" with { type: "json" };
import edits from "../spatial-canvas/editor/revision.schema.json" with { type: "json" };
const ajv = new Ajv({ allowUnionTypes: true, validateFormats: false });
ajv.addSchema(edits);
ajv.addSchema(schema);
export const validate = (kind, value) => {
  const check = ajv.getSchema(schema.$id + "#/definitions/" + kind);
  assert.ok(check(value), ajv.errorsText(check.errors));
};
for (const [name, entry] of Object.entries(fixture.sites)) {
  test(
    name + " metric identity, camera and actual command replay",
    async () => {
      const { site, revision, cameras } = entry;
      validate("SiteModel", site);
      validate("DesignRevision", revision);
      assert.equal(await contentHash(site), entry.siteHash);
      assert.equal(await contentHash(revision), entry.revisionHash);
      const engineSite = base(name),
        history = new History(engineSite);
      const commands = revision.objects.map((value) => ({
        type: "CreateObject",
        value,
      }));
      for (const cmd of commands) validate("SceneCommand", cmd);
      history.commit(commands);
      assert.deepEqual(history.state.objects, revision.objects);
      assert.equal(
        new Set(revision.objects.map((o) => o.id)).size,
        revision.objects.length,
      );
      assert.equal(
        Math.hypot(
          ...revision.objects[0].points[1].map(
            (v, i) => v - revision.objects[0].points[0][i],
          ),
        ),
        4,
      );
      for (const c of cameras) {
        validate("CameraBookmark", c);
        assert.ok(c.far > c.near);
        if (c.id.startsWith("eye-"))
          assert.ok(Math.abs(c.eye[2] - c.eye[0] * site.slope - 1.65) < 1e-12);
        const [e, n, u] = c.eye;
        const xyz = [e, u, -n];
        assert.deepEqual([xyz[0], -xyz[2], xyz[1]], c.eye);
      }
      history.undo();
      assert.equal(history.state.objects.length, 0);
      history.redo();
      const reloaded = History.load(
        engineSite,
        JSON.parse(JSON.stringify(history.json())),
      );
      assert.equal(
        await contentHash({ ...revision, objects: reloaded.state.objects }),
        entry.revisionHash,
      );
      assert.throws(() =>
        history.commit([{ type: "DeleteProposedObject", id: "house" }]),
      );
      assert.equal(await contentHash(site), entry.siteHash);
    },
  );
}
test("reject invalid provenance, units, rendering identity and missing output hashes", () => {
  const { site, siteHash, revisionHash, cameras } = fixture.sites.moderate;
  assert.throws(() => validate("SiteModel", { ...site, units: "ft" }));
  assert.throws(() =>
    validate("AssetManifest", { id: "unknown", license: "" }),
  );
  const request = {
    schema: 1,
    siteHash,
    revisionHash,
    camera: cameras[2],
    viewport: [1920, 1080],
    lighting: fixture.lighting,
    quality: "L2",
    rendererVersion: "test",
  };
  validate("RenderRequest", request);
  assert.throws(() =>
    validate("RenderResult", {
      request,
      passes: [{ kind: "rgb", path: "art.jpg" }],
      durationMs: 1,
      warnings: [],
    }),
  );
  assert.throws(() =>
    validate("RenderRequest", { ...request, revisionHash: "unknown" }),
  );
});
