// Apply a design op to a document (spec 4.3). The same semantics as src/slopepack/design_ops.py;
// tests/fixtures/yard/ops run through both. Pure: the input document is never changed.
import { validateOp } from "./validate.ts";
import { PaintRefused, paintStroke } from "./paint.ts";
import { OpRefused, liveIds, type Doc, type OpCode } from "./document.ts";
import type { DesignOp } from "./ops.ts";
import * as stamps from "./stamps.ts";

type Json = Record<string, any>; // the op and the document are JSON data, checked by the schema
type ParamKind = "number" | "bool" | "text";

/** Param names and types per object kind: the names of objects.py `_PARAMS`. */
export const OBJECT_PARAMS: Record<string, Record<string, ParamKind>> = {
  deck: { length_m: "number", width_m: "number", top_m_above_ground: "number", rail: "bool", rail_height_m: "number" },
  pergola: { length_m: "number", width_m: "number", height_m: "number", post_spacing_m: "number" },
  fire_pit: { diameter_m: "number" },
  planting: { length_m: "number", width_m: "number", species_class: "text", mature_height_m: "number" },
  fence: { height_m: "number" },
  planter: { length_m: "number", width_m: "number", height_m: "number" },
  bench: { length_m: "number", width_m: "number", height_m: "number" },
  shed_pad: { length_m: "number", width_m: "number" },
  play_area: { length_m: "number", width_m: "number" },
};
const OBJECT_MAX_VALUE_M = 100;
const LISTS = ["features", "objects", "stamps", "brushes", "plants"] as const;

const refuse = (code: OpCode, message: string): OpRefused => new OpRefused(code, message);
const isNumber = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

function leavesOf(op: Json): Json[] {
  return op.op === "batch" ? op.ops : [op];
}

/** The op as typed data when it is valid, else OpRefused. */
export function validate(op: unknown): DesignOp {
  const problems = validateOp(op);
  if (problems.length) throw refuse("invalid", problems.join("; "));
  const batch = op as Json;
  if (batch.op === "batch" && batch.ops.some((leaf: Json) => leaf.origin !== batch.origin)) {
    throw refuse("invalid", "Every op in a batch has the batch's origin.");
  }
  for (const leaf of leavesOf(op as Json)) {
    if (leaf.origin !== "chat") continue;
    for (const value of Object.values((leaf.values ?? {}) as Record<string, Json>)) {
      if (value.src === "user" || (value.src === "text" && value.text === undefined)) {
        throw refuse("ungrounded_number", "A chat number needs the user's own words (src `text` and `text`).");
      }
    }
  }
  return op as DesignOp;
}

function checkBounds(geometry: Json): void {
  const c = geometry.coordinates;
  const points: number[][] = geometry.type === "Point" ? [c] : geometry.type === "LineString" ? c : (c as number[][][]).flat();
  for (const [east, north] of points) {
    if (!(east >= 100_000 && east <= 1_000_000 && north >= 0 && north <= 10_000_000)) throw refuse("invalid", "Use projected EPSG:2955 metre coordinates.");
  }
}

function checkParam(kind: string, name: string, value: unknown, strict = true): void {
  const message = stamps.valueProblem(kind, name, value, strict);
  if (message) throw refuse("invalid", message);
}

function problems(list: string[]): void {
  if (list.length) throw refuse("invalid", list[0]);
}

function checkStampCaps(doc: Json): void {
  if (doc.stamps.length > stamps.MAX_STAMPS) throw refuse("invalid", `A design has at most ${stamps.MAX_STAMPS} stamps.`);
}

function checkBrushCaps(doc: Json): void {
  const points = doc.brushes.reduce((sum: number, b: Json) => sum + b.geometry_projected.coordinates.length, 0);
  if (doc.brushes.length > stamps.MAX_BRUSHES || points > stamps.MAX_BRUSH_POINTS_TOTAL) {
    throw refuse("invalid", `A design has at most ${stamps.MAX_BRUSHES} brush strokes and ${stamps.MAX_BRUSH_POINTS_TOTAL} brush points in all.`);
  }
}

const SIZE_PARAMS = ["length_m", "width_m", "diameter_m"];
const blank = (name: unknown): boolean => typeof name !== "string" || name.trim() === "";

const provenance = (op: Json): Json => ({
  source: "studio", method: op.note ?? `design op (${op.origin})`, acquired: op.at, status: "designed", sigma_v_m: null,
});
const param = (value: Json): Json => ({ value: value.v, source: value.src === "default" ? "default" : "user-set" });

function requireOption(doc: Json, slot: string): void {
  if (!Object.hasOwn(doc.options, slot)) throw refuse("no_option", `Option ${slot} does not exist.`);
}

function geometryFits(target: string, kind: string, geometry: Json): boolean {
  if (target === "plant") return geometry.type === "Point";
  if (target === "stamp") return geometry.type === ((stamps.LINE_KINDS as readonly string[]).includes(kind) ? "LineString" : "Polygon");
  if (target === "brush") return geometry.type === "LineString";
  return geometry.type === (kind === "fence" ? "LineString" : "Polygon");
}

function checkType(kind: string, name: string, value: unknown, like: ParamKind): void {
  const ok =
    like === "bool" ? typeof value === "boolean"
    : like === "text" ? typeof value === "string" && value.trim() !== ""
    : isNumber(value) && value > 0 && value <= OBJECT_MAX_VALUE_M;
  if (!ok) throw refuse("invalid", `${kind} param \`${name}\` has the wrong type or range.`);
}

function find(doc: Json, id: string): [string, Json] {
  if (doc.tombstones.includes(id)) throw refuse("removed_id", "That item was removed.");
  for (const name of LISTS) {
    const item = doc[name].find((candidate: Json) => candidate.id === id);
    if (item) {
      if (name === "features") throw refuse("not_supported", "Ops do not change terrace, wall or keep features.");
      return [name, item];
    }
  }
  throw refuse("unknown_id", "That item is not in this design.");
}

function bedFits(doc: Json, bed: string, option: string): boolean {
  return doc.objects.some((o: Json) => o.id === bed && o.kind === "planting" && o.option === option);
}

function addStamp(doc: Json, op: Json): void {
  const { kind, values, geometry_projected: geometry } = op;
  let params: Json;
  if (kind === stamps.TERRACE) {
    const table = stamps.STAMP_PARAMS[stamps.TERRACE]!;
    for (const name of Object.keys(values)) if (!Object.hasOwn(table, name)) throw refuse("not_a_param", `\`${name}\` is not a terrace param.`);
    if (!Object.hasOwn(values, "level_m")) throw refuse("invalid", "A terrace stamp needs `level_m`.");
    for (const [name, value] of Object.entries<Json>(values)) checkParam(stamps.TERRACE, name, value.v);
    problems(stamps.outlineProblems(geometry));
    params = stamps.defaultTerraceParams(stamps.edgeCount(geometry.coordinates[0]));
    for (const [name, value] of Object.entries<Json>(values)) params[name] = param(value);
    problems(stamps.terraceProblems(params, geometry));
  } else {
    const table = stamps.STAMP_PARAMS[kind];
    for (const name of Object.keys(values)) if (!Object.hasOwn(table, name)) throw refuse("not_a_param", `\`${name}\` is not a ${kind} param.`);
    params = {};
    for (const name of Object.keys(table)) {
      if (!Object.hasOwn(values, name)) throw refuse("invalid", `${kind} param \`${name}\` is missing.`);
      checkParam(kind, name, values[name].v);
      params[name] = param(values[name]);
    }
    problems(stamps.lineProblems(geometry));
  }
  doc.stamps.push({
    id: op.id, kind, option: op.option, geometry_projected: geometry, params, status: "designed", provenance: provenance(op),
  });
  checkStampCaps(doc);
}

function addBrush(doc: Json, op: Json): void {
  const { values } = op;
  const table = stamps.STAMP_PARAMS[stamps.BRUSH];
  for (const name of Object.keys(values)) if (!Object.hasOwn(table, name)) throw refuse("not_a_param", `\`${name}\` is not a brush param.`);
  if (values.mode?.v === "smooth") throw refuse("not_implemented", "The smooth brush is not built yet.");
  const params: Json = {};
  for (const name of Object.keys(table)) {
    if (!Object.hasOwn(values, name)) throw refuse("invalid", `Brush param \`${name}\` is missing.`);
    checkParam(stamps.BRUSH, name, values[name].v);
    params[name] = param(values[name]);
  }
  doc.brushes.push({
    id: op.id, kind: stamps.BRUSH, option: op.option, geometry_projected: op.geometry_projected, params, status: "designed", provenance: provenance(op),
  });
  checkBrushCaps(doc);
}

function add(doc: Json, op: Json): void {
  const { target, id, kind, values } = op;
  requireOption(doc, op.option);
  if (doc.tombstones.includes(id) || liveIds(doc as Doc).has(id)) throw refuse("id_reused", "That id is already used or was removed.");
  if (target === "stamp" && kind !== stamps.TERRACE && !(stamps.LINE_KINDS as readonly string[]).includes(kind)) throw refuse("not_supported", `A ${kind} stamp is not supported yet.`);
  if (target === "brush" && kind !== stamps.BRUSH) throw refuse("not_supported", `\`${kind}\` is not a brush kind.`);
  if (target === "object" && !Object.hasOwn(OBJECT_PARAMS, kind)) throw refuse("not_supported", `\`${kind}\` is not an object kind.`);
  if (!geometryFits(target, kind, op.geometry_projected)) throw refuse("missing_geometry", `A ${target} needs a geometry of the right type.`);
  checkBounds(op.geometry_projected);
  if (target === "object") {
    const expected = OBJECT_PARAMS[kind];
    for (const name of Object.keys(values)) if (!Object.hasOwn(expected, name)) throw refuse("not_a_param", `\`${name}\` is not a ${kind} param.`);
    const params: Json = {};
    for (const [name, like] of Object.entries(expected)) {
      if (!Object.hasOwn(values, name)) throw refuse("invalid", `${kind} param \`${name}\` is missing.`);
      checkType(kind, name, values[name].v, like);
      params[name] = param(values[name]);
    }
    doc.objects.push({
      id, kind, option: op.option, heading_deg: op.heading_deg ?? 0, geometry_projected: op.geometry_projected,
      params, status: "designed", provenance: provenance(op),
    });
  } else if (target === "stamp") {
    addStamp(doc, op);
  } else if (target === "brush") {
    addBrush(doc, op);
  } else {
    if (Object.keys(values).length) throw refuse("not_a_param", "A plant has no params yet.");
    const bed = op.bed_id ?? null;
    if (bed !== null && !bedFits(doc, bed, op.option)) throw refuse("invalid", "A plant's bed must be a planting bed in the same option.");
    doc.plants.push({
      id, option: op.option, species: kind, geometry_projected: op.geometry_projected, bed_id: bed,
      params: {}, status: "designed", provenance: provenance(op),
    });
  }
}

function update(doc: Json, op: Json): void {
  const [list, item] = find(doc, op.id);
  const values: Record<string, Json> = op.values ?? {};
  if (!["option", "geometry_projected", "heading_deg", "bed_id"].some((key) => key in op) && Object.keys(values).length === 0) {
    throw refuse("invalid", "An update must change something.");
  }
  if ("option" in op) {
    requireOption(doc, op.option);
    const inBed = list === "plants" && item.bed_id != null;
    const hasPlants = list === "objects" && doc.plants.some((p: Json) => p.bed_id === item.id);
    if (op.option !== item.option && (inBed || hasPlants)) throw refuse("invalid", "A bed and its plants stay in one option.");
    item.option = op.option;
  }
  if ("geometry_projected" in op) {
    const kind = list === "stamps" ? item.kind : list === "plants" ? "plant" : item.kind;
    const target = list === "stamps" ? "stamp" : list === "plants" ? "plant" : list === "brushes" ? "brush" : "object";
    if (!geometryFits(target, kind, op.geometry_projected)) throw refuse("missing_geometry", "That geometry does not fit this item.");
    checkBounds(op.geometry_projected);
    item.geometry_projected = op.geometry_projected;
    item.provenance = { ...item.provenance, sigma_v_m: null }; // a new place: no ground sigma
  }
  if ("heading_deg" in op) {
    if (list !== "objects") throw refuse("invalid", "Only an object has a heading.");
    item.heading_deg = op.heading_deg;
  }
  if ("bed_id" in op) {
    if (list !== "plants") throw refuse("invalid", "Only a plant has a bed.");
    if (!bedFits(doc, op.bed_id, item.option)) throw refuse("invalid", "A plant's bed must be a planting bed in the same option.");
    item.bed_id = op.bed_id;
  }
  const sized = Object.keys(values).some((key) => SIZE_PARAMS.includes(key.replace(/^delta_/, "")));
  if (list === "objects" && sized && !("geometry_projected" in op)) throw refuse("invalid", "A new size needs the new footprint in the same op.");
  for (const key of Object.keys(values)) {
    const isDelta = key.startsWith("delta_");
    const base = isDelta ? key.slice("delta_".length) : key;
    if (isDelta && Object.hasOwn(values, base)) throw refuse("invalid", `\`${base}\` and \`${key}\` in one update.`);
    if (!Object.hasOwn(item.params, base)) throw refuse("not_a_param", `\`${base}\` is not a param of this item.`);
    const old = item.params[base].value;
    let next = values[key].v;
    if (isDelta) {
      if (!isNumber(old)) throw refuse("invalid", `\`${base}\` is not a number.`);
      if (!isNumber(next)) throw refuse("invalid", `\`${key}\` must be a number.`);
      next = old + next;
    }
    if (list === "objects") checkType(item.kind, base, next, typeof old === "boolean" ? "bool" : typeof old === "string" ? "text" : "number");
    else if (list === "stamps" || list === "brushes") {
      if (list === "brushes" && base === "mode" && next === "smooth") throw refuse("not_implemented", "The smooth brush is not built yet.");
      checkParam(item.kind, base, next);
    } else if (!isNumber(next)) throw refuse("invalid", `\`${base}\` must be a number.`);
    item.params[base] = { value: next, source: values[key].src === "default" && !isDelta ? "default" : "user-set" };
  }
  if (list === "stamps") {
    if (item.kind === stamps.TERRACE) {
      const strict = "geometry_projected" in op || "edges" in values; // an old long outline stays
      problems(stamps.terraceProblems(item.params, item.geometry_projected, strict));
    } else problems(stamps.lineProblems(item.geometry_projected));
  }
  else if (list === "brushes") checkBrushCaps(doc);
  if ("note" in op) item.provenance = { ...item.provenance, method: op.note, acquired: op.at };
}

function remove(doc: Json, op: Json): void {
  const [list, item] = find(doc, op.id);
  if (list === "objects" && doc.plants.some((plant: Json) => plant.bed_id === item.id)) {
    throw refuse("bed_in_use", "Remove the plants in this bed first.");
  }
  doc[list] = doc[list].filter((candidate: Json) => candidate.id !== item.id);
  doc.tombstones.push(item.id);
}

function setOption(doc: Json, op: Json): void {
  const { action, slot } = op;
  if (action === "create") {
    if (Object.hasOwn(doc.options, slot) || blank(op.name)) throw refuse("invalid", "Create needs a free slot and a name.");
    doc.options[slot] = op.name;
  } else if (action === "rename") {
    requireOption(doc, slot);
    if (blank(op.name)) throw refuse("invalid", "Rename needs a name.");
    doc.options[slot] = op.name;
  } else if (action === "delete") {
    requireOption(doc, slot);
    for (const list of LISTS) {
      doc.tombstones.push(...doc[list].filter((i: Json) => i.option === slot).map((i: Json) => i.id));
      doc[list] = doc[list].filter((i: Json) => i.option !== slot);
    }
    delete doc.options[slot];
  } else {
    const source = op.from_slot;
    if (source === undefined) throw refuse("invalid", "Copy needs `from_slot`.");
    requireOption(doc, source);
    if (Object.hasOwn(doc.options, slot)) throw refuse("invalid", `Option ${slot} already exists.`);
    const idMap: Record<string, string> = op.id_map ?? {};
    const originals: [string, Json][] = LISTS.flatMap((list) => doc[list].filter((i: Json) => i.option === source).map((i: Json): [string, Json] => [list, i]));
    const wanted = originals.map(([, i]) => i.id).sort();
    const given = Object.keys(idMap).sort();
    if (wanted.length !== given.length || wanted.some((id, n) => id !== given[n])) throw refuse("invalid", "`id_map` must name every copied item once.");
    const fresh = Object.values(idMap);
    const taken = new Set([...liveIds(doc as Doc), ...doc.tombstones]);
    if (new Set(fresh).size !== fresh.length || fresh.some((id) => taken.has(id))) throw refuse("id_reused", "A copied item needs a new, unused id.");
    doc.options[slot] = op.name ?? Array.from(`${doc.options[source]} copy`).slice(0, 256).join("");
    for (const [list, item] of originals) {
      const clone = structuredClone(item);
      clone.id = idMap[item.id];
      clone.option = slot;
      if (list === "plants" && clone.bed_id != null && Object.hasOwn(idMap, clone.bed_id)) clone.bed_id = idMap[clone.bed_id];
      doc[list].push(clone);
    }
    checkStampCaps(doc);
    checkBrushCaps(doc);
  }
}

function paintOp(doc: Json, op: Json): void {
  if (op.origin === "chat") throw refuse("ungrounded_number", "Chat cannot paint yet: a stroke's numbers have no grounding rule.");
  const stroke = op.stroke;
  try {
    doc.paint = paintStroke(doc.paint, stroke.points, stroke.radius_m, stroke.paint_class, stroke.mode ?? "brush");
  } catch (err) {
    if (err instanceof PaintRefused) throw refuse("invalid", err.message);
    throw err;
  }
}

function applyLeaf(doc: Json, op: Json): void {
  switch (op.op) {
    case "paint": return paintOp(doc, op);
    case "add": return add(doc, op);
    case "update": return update(doc, op);
    case "remove": return remove(doc, op);
    case "set_option": return setOption(doc, op);
  }
}

/** The document after `op`, as a new object; `doc` is not changed. A batch applies all of its
 * ops or none. Throws OpRefused. */
export function applyOp(doc: Doc, op: unknown): Doc {
  const data = validate(op) as Json;
  const work = structuredClone(doc) as Json;
  for (const leaf of leavesOf(data)) applyLeaf(work, leaf);
  return work as Doc;
}
