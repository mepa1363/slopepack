// Run with: node --test tests/yard/shape-session.test.ts
import test from "node:test";
import assert from "node:assert/strict";
import { currentEngine, sessionOf } from "../../src/yard/app/surfaces/shape/session.ts";

const doc = { id: "doc" } as any;
const option = { option: "A" };
const reply = (extra: object = {}) => ({ status: "current", document: { options: [option] }, revision: 5, ...extra }) as any;
function setup(state: Partial<{ doc: any; active: string | null; saveStatus: string }> = {}) {
  const store = { state: { doc, active: "A", saveStatus: "saved", ...state } } as any;
  const session = sessionOf(store);
  Object.assign(session.engine, { reply: reply(), checkedDoc: doc, checkedRevision: 5 });
  return { store, session };
}

test("the engine's numbers are current only for the checked document, saved, at the checked revision", () => {
  const a = setup();
  assert.equal(currentEngine(a.store, a.session), option);
  const b = setup({ doc: { id: "newer" } });
  assert.equal(currentEngine(b.store, b.session), null); // edited since the check
  const c = setup({ saveStatus: "dirty" });
  assert.equal(currentEngine(c.store, c.session), null); // not saved
  const d = setup();
  d.session.engine.reply = reply({ status: "stale" });
  assert.equal(currentEngine(d.store, d.session), null);
  const e = setup();
  e.session.engine.reply = reply({ revision: 6 });
  assert.equal(currentEngine(e.store, e.session), null); // the engine saw another revision
  const f = setup();
  f.session.override = { id: "s", level: 1001 };
  assert.equal(currentEngine(f.store, f.session), null); // a level being dragged is not what was checked
});
