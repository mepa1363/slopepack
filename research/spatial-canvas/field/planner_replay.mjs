// Cross the review boundary with the same schema and history that the browser uses.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { base, History, makeObject, validateObject } from "../editor/engine.js";

const evidence = new URL("../evidence/", import.meta.url);
const planner = JSON.parse(readFileSync(new URL("planner.json", evidence)));
const pending = planner.outputs.find((entry) => entry.pending_review);
const site = base("moderate");
assert.deepEqual(pending.frame.origin_wgs84, site.originWgs84);
const baseline = JSON.stringify(site);
const history = new History(site);
const commands = pending.commands.map((intent) => {
  assert.equal(intent.type, "CreateObject");
  assert.equal(intent.kind, "deck");
  assert.equal(intent.role, "proposed");
  assert.equal(intent.anchor, "terrain:base");
  const value = makeObject(site, intent.kind, intent.footprint, intent.source);
  value.level = intent.top_m;
  validateObject(site, value);
  return { type: "CreateObject", value };
});
assert.equal(history.state.objects.length, 0);
history.commit(commands, "scripted reviewer");
const accepted = structuredClone(history.state);
history.undo();
assert.equal(history.state.objects.length, 0);
history.redo();
assert.deepEqual(history.state, accepted);
assert.deepEqual(History.load(site, history.json()).state, accepted);
assert.equal(JSON.stringify(site), baseline);
writeFileSync(
  new URL("planner-replay.json", evidence),
  JSON.stringify(
    {
      acceptedAfterExplicitReview: true,
      baselineUnchanged: true,
      undoRedoAndReloadExact: true,
      reviewed: history.json(),
    },
    null,
    2,
  ) + "\n",
);
