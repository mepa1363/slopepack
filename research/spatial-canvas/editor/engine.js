import Ajv from "ajv";
import { BoxGeometry } from "three";
import revisionSchema from "./revision.schema.json" with { type: "json" };
const ajv = new Ajv({
  strict: true,
  allowUnionTypes: true,
  validateFormats: false,
});
const validLog = ajv.compile(revisionSchema);
const validTransaction = ajv.compile({
  $ref: revisionSchema.$id + "#/definitions/transaction",
});
const validProposal = ajv.compile({
  $ref: revisionSchema.$id + "#/definitions/proposal",
});
import simplify from "simplify-js";
import intersects from "robust-segment-intersect";
import clip from "polygon-clipping";
import fixture from "../fixtures.json" with { type: "json" };

export const sites = Object.freeze({ ...fixture.slope_dz_de });
export const house = fixture.house.footprint;
const kinds = ["deck", "area", "path", "furniture"];
const id = () => crypto.randomUUID();
const copy = structuredClone;
const check = (ok, message) => {
  if (!ok) throw Error(message);
};
const finite = (p, n) =>
  Array.isArray(p) && p.length === n && p.every(Number.isFinite);
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
export const area = (ring) =>
  Math.abs(
    ring.reduce((sum, a, i) => {
      const b = ring[(i + 1) % ring.length];
      return sum + a[0] * b[1] - a[1] * b[0];
    }, 0) / 2,
  );
export function base(site = "moderate") {
  check(Object.hasOwn(sites, site), "Unknown fixture");
  return {
    schema: 1,
    id: "yard-" + site + "-v1",
    site,
    slope: sites[site],
    originWgs84: [...fixture.frame.origin_wgs84],
    horizontal: "local tangent EN",
    vertical: "synthetic relative height",
    units: "m",
    frame: "east,north,up",
    bounds: [...fixture.bounds_m],
    sources: ["generated plane and house / v1"],
    confidence: "synthetic",
    existing: ["terrain", "house"],
  };
}
export function samplePoints(stroke) {
  check(
    Array.isArray(stroke.samples) && stroke.samples.length > 0,
    "Empty stroke",
  );
  check(
    stroke.samples.every(
      (s) => s.hit?.surface === "terrain" && finite(s.hit.enu, 3),
    ),
    "This mark needs a continuous terrain anchor",
  );
  const raw = stroke.samples.map((s) => ({ x: s.hit.enu[0], y: s.hit.enu[1] }));
  return simplify(raw, 0.06, true).map(({ x, y }) => [x, y]);
}
export function suggest(stroke) {
  if (!stroke.samples.every((s) => s.hit?.surface === "terrain")) return "note";
  const p = samplePoints(stroke);
  return p.length >= 4 && distance(p[0], p.at(-1)) < 0.65 ? "deck" : "path";
}
export function makeObject(
  site,
  kind,
  points,
  source = "sketch",
  strokeId = null,
) {
  const footprint = copy(points);
  if (
    ["deck", "area"].includes(kind) &&
    footprint.length > 2 &&
    distance(footprint[0], footprint.at(-1)) < 0.65
  )
    footprint.pop();
  const z = Math.max(...footprint.map((p) => p[0] * site.slope));
  return {
    id: id(),
    kind,
    points: footprint,
    level: kind === "deck" ? z + 0.3 : null,
    width: 0.8,
    material: kind === "deck" ? "cedar" : "stone",
    locked: false,
    source,
    strokeId,
    anchor: {
      surface: "terrain",
      version: site.id,
      frame: "ENU",
      reference:
        kind === "deck"
          ? "level relative to fixture datum"
          : "sample local ground",
    },
  };
}
function pathClear(p, q, radius) {
  const xmin = -10 - radius,
    xmax = -4 + radius,
    ymin = 3 - radius,
    ymax = 9 + radius;
  const inside = (pt) =>
    pt[0] >= xmin && pt[0] <= xmax && pt[1] >= ymin && pt[1] <= ymax;
  const ext = [
    [xmin, ymin],
    [xmax, ymin],
    [xmax, ymax],
    [xmin, ymax],
  ];
  return (
    !inside(p) &&
    !inside(q) &&
    !ext.some((a, i) => intersects(a, ext[(i + 1) % 4], p, q))
  );
}
export function validateObject(site, o) {
  check(validProposal(o), "Invalid proposal schema, material, level or lock");
  check(
    (o.kind === "deck") === (o.level !== null),
    "Only decks carry object levels",
  );
  check(
    o.gradeLevel === undefined ||
      (o.kind === "area" && Number.isFinite(o.gradeLevel)),
    "Grade preview requires a finite area level",
  );
  check(
    kinds.includes(o.kind) &&
      Array.isArray(o.points) &&
      o.points.length <= 2048,
    "Unsupported object",
  );
  check(
    o.anchor?.surface === "terrain" && o.anchor?.version === site.id,
    "Stale or unresolved anchor. Reattach on current terrain.",
  );
  check(
    Number.isFinite(o.width) && o.width > 0 && o.width <= 8,
    "Invalid width",
  );
  check(
    o.points.every((p) => finite(p, 2)),
    "Invalid point",
  );
  const margin =
    o.kind === "furniture" ? 0.65 : o.kind === "path" ? o.width / 2 : 0;
  check(
    o.points.every(
      ([x, y]) => Math.abs(x) <= 12 - margin && Math.abs(y) <= 10 - margin,
    ),
    "Crosses the site boundary",
  );
  if (o.kind === "furniture") {
    check(
      o.points.length === 1 && pathClear(o.points[0], o.points[0], margin),
      "Furniture overlaps the house",
    );
    return;
  }
  check(
    o.points.length >= (o.kind === "path" ? 2 : 3),
    "Add more distinct points",
  );
  const closed = o.kind !== "path";
  const edges = o.points
    .map((p, i) => [p, o.points[(i + 1) % o.points.length]])
    .slice(0, closed ? undefined : -1);
  check(
    edges.every(([a, b]) => distance(a, b) > 0.001),
    "Repeated point",
  );
  check(
    edges.every(([a, b]) => pathClear(a, b, margin)),
    "Overlaps the existing house",
  );
  if (closed) {
    check(area(o.points) > 0.03, "Footprint has no usable area");
    for (let i = 0; i < edges.length; i++)
      for (let j = i + 2; j < edges.length; j++) {
        if (i === 0 && j === edges.length - 1) continue;
        check(
          !intersects(...edges[i], ...edges[j]),
          "Footprint crosses itself",
        );
      }
    check(
      !clip.intersection([o.points], [house]).length,
      "Contains existing house",
    );
  }
  if (o.kind === "deck")
    check(
      Number.isFinite(o.level) &&
        o.level >= Math.max(...o.points.map((p) => p[0] * site.slope)) - 1e-8,
      "Deck intersects terrain",
    );
}
// Use the same BoxGeometry triangle ordering as the displayed house.
const unitHouse = new BoxGeometry(1, 1, 1);
function validHit(site, hit) {
  if (hit === null) return true;
  const {
      enu: [x, y, z],
      surface,
      version,
      triangle,
      normal,
    } = hit,
    eps = 0.002;
  if (version !== site.id || Math.abs(Math.hypot(...normal) - 1) > 0.01)
    return false;
  if (
    hit.barycentric &&
    Math.abs(hit.barycentric.reduce((a, b) => a + b, 0) - 1) > 1e-5
  )
    return false;
  if (surface === "terrain") {
    const cell = Math.floor(triangle / 2);
    const u = (x + 12) * 2 - (cell % 48);
    const v = (10 - y) * 2 - Math.floor(cell / 48);
    const weights =
      triangle % 2 ? [1 - v, 1 - u, u + v - 1] : [1 - u - v, v, u];
    if (hit.barycentric?.some((b, i) => Math.abs(b - weights[i]) > 0.004))
      return false;
    // Historical samples sometimes stored an approximate up-vector on mild grades.
    const alignment =
      (-site.slope * normal[0] + normal[2]) / Math.hypot(site.slope, 1);
    if (alignment < (hit.barycentric ? 0.9999 : 0.99)) return false;
    const inTriangle =
      u >= -eps &&
      u <= 1 + eps &&
      v >= -eps &&
      v <= 1 + eps &&
      (triangle % 2 ? u + v >= 1 - eps : u + v <= 1 + eps);
    return (
      inTriangle &&
      triangle < 3840 &&
      Math.abs(x) <= 12 + eps &&
      Math.abs(y) <= 10 + eps &&
      Math.abs(z - x * site.slope) <= eps &&
      !(x > -10 + eps && x < -4 - eps && y > 3 + eps && y < 9 - eps)
    );
  }
  const bottom = -10 * site.slope;
  if (triangle >= 12) return false;
  const ids = Array.from({ length: 3 }, (_, i) =>
    unitHouse.index.getX(triangle * 3 + i),
  );
  const n = unitHouse.attributes.normal;
  const first = ids[0];
  if (
    normal[0] * n.getX(first) -
      normal[1] * n.getZ(first) +
      normal[2] * n.getY(first) <
    0.9999
  )
    return false;
  if (hit.barycentric) {
    const attr = unitHouse.attributes.position;
    const point = [-7, 6, (4 + bottom) / 2];
    ids.forEach((index, i) => {
      const w = hit.barycentric[i];
      point[0] += w * 6 * attr.getX(index);
      point[1] -= w * 6 * attr.getZ(index);
      point[2] += w * (4 - bottom) * attr.getY(index);
    });
    if (Math.hypot(point[0] - x, point[1] - y, point[2] - z) > eps)
      return false;
  }
  const faceOffsets = [x + 4, x + 10, z - 4, z - bottom, y - 3, y - 9];
  return (
    triangle < 12 &&
    Math.abs(faceOffsets[Math.floor(triangle / 2)]) <= eps &&
    x >= -10 - eps &&
    x <= -4 + eps &&
    y >= 3 - eps &&
    y <= 9 + eps &&
    z >= bottom - eps &&
    z <= 4 + eps &&
    Math.min(
      Math.abs(x + 10),
      Math.abs(x + 4),
      Math.abs(y - 3),
      Math.abs(y - 9),
      Math.abs(z - 4),
      Math.abs(z - bottom),
    ) <= eps
  );
}
function empty(site) {
  return {
    schema: 1,
    baselineId: site.id,
    revision: "original",
    parent: null,
    objects: [],
    strokes: [],
    review: {
      id: "canopy-1",
      class: "shrub",
      status: "candidate",
      source: "synthetic semantic proposal",
    },
    camera: "oblique",
    removals: [],
  };
}
function apply(site, state, cmd) {
  const val = cmd.value;
  const idx = state.objects.findIndex((o) => o.id === cmd.id);
  const object = state.objects[idx];
  switch (cmd.type) {
    case "AddStroke":
      check(
        typeof val.id === "string" &&
          !state.strokes.some((s) => s.id === val.id) &&
          Array.isArray(val.samples) &&
          val.samples.length > 0 &&
          val.samples.length <= 16000,
        "Invalid stroke",
      );
      check(
        val.baselineId === site.id &&
          val.samples.every((s) => validHit(site, s.hit)),
        "Stroke hit lies outside its declared surface or baseline",
      );
      if (val.workPlane)
        check(
          Math.abs(val.workPlane.point[2] - val.workPlane.height) < 1e-6,
          "Work plane and point disagree",
        );
      if (val.interpretation === "unanchored geographic input")
        check(
          val.samples.every(
            (s) =>
              s.hit === null &&
              finite(s.lngLat, 2) &&
              Math.abs(s.lngLat[0]) <= 180 &&
              Math.abs(s.lngLat[1]) <= 90,
          ),
          "Geographic input cannot claim 3D hits",
        );
      state.strokes.push(copy(val));
      break;
    case "ResolveStroke": {
      const stroke = state.strokes.find((s) => s.id === cmd.id);
      check(
        stroke &&
          ["deck", "area", "path", "ink", "note", "plane-note"].includes(val),
        "Missing stroke or invalid interpretation",
      );
      stroke.interpretation = val;
      break;
    }
    case "CreateObject":
      check(
        typeof val.id === "string" &&
          !state.objects.some((o) => o.id === val.id) &&
          !site.existing.includes(val.id),
        "Duplicate ID",
      );
      if (val.strokeId) {
        const s = state.strokes.find((s) => s.id === val.strokeId);
        check(s, "Missing stroke");
        samplePoints(s);
      }
      if (val.footprintStrokeId)
        check(
          state.strokes.some(
            (s) =>
              s.id === val.footprintStrokeId &&
              s.interpretation === "unanchored geographic input",
          ),
          "Missing geographic footprint source",
        );
      validateObject(site, val);
      state.objects.push(copy(val));
      break;
    case "UpdateObject":
    case "MoveObject":
    case "SetMaterial": {
      check(object, "Select a proposal");
      const keys = Object.keys(val);
      check(
        keys.length > 0 &&
          keys.every((k) =>
            ["points", "level", "width", "material", "locked"].includes(k),
          ),
        "Invalid update",
      );
      check(
        !object.locked || (keys.length === 1 && val.locked === false),
        "Object is locked",
      );
      const next = { ...object, ...copy(val) };
      check(
        typeof next.locked === "boolean" &&
          ["cedar", "stone", "gravel"].includes(next.material),
        "Invalid material or lock",
      );
      validateObject(site, next);
      state.objects[idx] = next;
      break;
    }
    case "GradeArea":
      check(
        object?.kind === "area" && !object.locked && Number.isFinite(val),
        "Select an unlocked proposed area",
      );
      object.gradeLevel = val;
      break;
    case "DeleteProposedObject":
      check(object && !object.locked, "Select an unlocked proposal");
      state.objects.splice(idx, 1);
      break;
    case "ProposeExistingRemoval":
      check(site.existing.includes(cmd.id), "Unknown existing ID");
      state.removals.push({ id: cmd.id, status: "proposed" });
      break;
    case "ReviewFeature":
      check(
        ["tree canopy", "shrub", "reject"].includes(val),
        "Invalid feature review",
      );
      state.review = {
        ...state.review,
        class: val === "reject" ? state.review.class : val,
        status: val === "reject" ? "rejected" : "reviewed inference",
      };
      break;
    case "SetCamera":
      check(
        ["top", "oblique", "eye", "reverse"].includes(val),
        "Unknown camera",
      );
      state.camera = val;
      break;
    case "BranchRevision":
      check(
        typeof val.id === "string" && state.revision === val.parent,
        "Invalid branch",
      );
      state.parent = val.parent;
      state.revision = val.id;
      break;
    default:
      throw Error("Unsupported command");
  }
}
export class History {
  constructor(site, log = [], cursor = log.length, validateSupport = null) {
    this.validateSupport = validateSupport;
    this.site = Object.freeze({
      ...site,
      existing: Object.freeze([...site.existing]),
    });
    this.log = copy(log);
    this.cursor = cursor;
    check(
      Number.isInteger(cursor) && cursor >= 0 && cursor <= log.length,
      "Invalid history cursor",
    );
    this.state = this.replay(cursor);
    if (cursor < log.length) this.replay(log.length);
  }
  apply(state, command) {
    apply(this.site, state, command);
    if (
      this.validateSupport &&
      ["CreateObject", "UpdateObject", "MoveObject", "GradeArea"].includes(
        command.type,
      )
    ) {
      const id =
        command.type === "CreateObject" ? command.value.id : command.id;
      this.validateSupport(state.objects.find((o) => o.id === id));
    }
  }
  replay(count) {
    const s = empty(this.site);
    for (const tx of this.log.slice(0, count))
      for (const cmd of tx.commands) this.apply(s, cmd);
    return s;
  }
  commit(commands, actor = "homeowner") {
    check(
      Array.isArray(commands) && commands.length > 0,
      "Empty command batch",
    );
    const tx = {
      actor,
      at: new Date().toISOString(),
      commands: copy(commands),
    };
    check(validTransaction(tx), "Invalid command transaction");
    const next = copy(this.state);
    for (const cmd of commands) this.apply(next, cmd);
    this.log = this.log.slice(0, this.cursor);
    this.log.push(tx);
    this.cursor++;
    this.state = next;
  }
  get undoFloor() {
    return (
      this.log.findLastIndex((tx) =>
        tx.commands.some((cmd) => cmd.type === "BranchRevision"),
      ) + 1
    );
  }
  undo() {
    if (this.cursor > this.undoFloor) this.state = this.replay(--this.cursor);
  }
  redo() {
    if (this.cursor < this.log.length) this.state = this.replay(++this.cursor);
  }
  fork(name) {
    const other = new History(
      this.site,
      this.log.slice(0, this.cursor),
      this.cursor,
      this.validateSupport,
    );
    other.commit([
      {
        type: "BranchRevision",
        value: { id: name, parent: this.state.revision },
      },
    ]);
    return other;
  }
  json() {
    return {
      schema: 1,
      baselineId: this.site.id,
      log: this.log,
      cursor: this.cursor,
    };
  }
  static load(site, data, validateSupport = null) {
    check(
      validLog(data) && data.baselineId === site.id,
      "Unknown schema or stale baseline",
    );
    return new History(site, data.log, data.cursor, validateSupport);
  }
}
