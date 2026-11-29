import * as THREE from "three";
import {
  base,
  History,
  makeObject,
  suggest,
  samplePoints,
  area,
  validateObject,
} from "./engine.js";
import { studio } from "./scene.js";
import {
  benchmarkFor,
  installStudy,
  seedStudy,
  validatorFor,
  downloadView,
} from "./v3-session.js";
const $ = (id) => document.getElementById(id);
const site = base(
  new URLSearchParams(location.search).get("site") || "moderate",
);
const v3 = new URLSearchParams(location.search).get("study") === "v3";
let study;
const coverageGuard = v3 ? validatorFor(site) : null;
let key =
  (v3 ? "canvas-rd-v3:" + benchmarkFor(site).siteHash + ":" : "canvas-rd-v2:") +
  site.id;
let storageNotice = "";
const canvas = $("world"),
  art = studio(canvas, site);
let histories = new Map([
    ["original", new History(site, [], 0, coverageGuard)],
  ]),
  active = "original",
  thumbs = {},
  renders = {},
  selected = null;
let pending = null,
  gesture = null,
  mapDraft = null,
  assetDraft = null,
  mode = "sketch",
  view = "site",
  unmount = null,
  appearance = null;
const siteVisible = () => view === "site" || view === "embedded";
const contacts = new Set();
const history = () => histories.get(active);
const state = () => history().state;
const speak = (text) => {
  $("message").textContent = text;
};
const label = (k) =>
  k === "original" ? "Original study" : "Alternative " + k.split("-").at(-1);
const object = () => state().objects.find((o) => o.id === selected);
function boardThumbnail() {
  return v3 ? art.geometryThumbnail() : art.thumbnail();
}
function save() {
  if (key === null) return;
  try {
    localStorage.setItem(
      key,
      JSON.stringify({
        schema: v3 ? 2 : 1,
        active,
        records: [...histories].map(([k, h]) => [k, h.json()]),
        thumbs,
        renders,
      }),
    );
  } catch {
    storageNotice = "Storage full. Export this session before closing.";
    $("evidence").textContent = storageNotice;
  }
}
function restore() {
  const stored = JSON.parse(localStorage.getItem(key));
  if (stored) {
    const records = new Map(
      stored.records.map(([k, d]) => [k, History.load(site, d, coverageGuard)]),
    );
    if (!records.has(stored.active)) throw Error("Unknown active branch");
    histories = records;
    active = stored.active;
    thumbs = !v3 || stored.schema === 2 ? stored.thumbs || {} : {};
    renders = v3
      ? Object.fromEntries(
          Object.entries(stored.renders || {}).filter(
            ([, r]) => r.referenceProfile === "mesh-v1",
          ),
        )
      : stored.renders || {};
  }
}
if (v3) seedStudy(history(), benchmarkFor(site));
try {
  restore();
} catch {
  key += ":recovery";
  storageNotice = "Saved design needs review. Working in recovery storage.";
  try {
    restore();
  } catch {
    key = null;
    storageNotice =
      "Saved designs need review. Export this session before closing.";
  }
  $("evidence").textContent = storageNotice;
}
const stamp = () =>
  JSON.stringify([
    state().objects,
    state().strokes,
    state().review,
    state().removals,
    state().camera,
    ...(v3 ? [study?.settings] : []),
  ]);
const mappedRequests = new Map();
function mapSync() {
  if (!$("atlas").src) return;
  $("atlas").contentWindow.postMessage(
    {
      kind: "slopepack-revision",
      revision: active,
      siteId: site.site,
      objects: state().objects.map((o) => ({ ...o, elevation: o.level })),
      selectedId: selected,
    },
    location.origin,
  );
}
function refresh() {
  const s = state();
  art.rebuild(s);
  if (!object()) selected = null;
  const notes = s.strokes.filter((st) =>
    ["note", "plane-note"].includes(st.interpretation),
  );
  $("notes").replaceChildren(
    ...notes.map((st) => {
      const p = document.createElement("p");
      const loc = st.workPlane
        ? "work plane " + st.workPlane.height + " m"
        : st.samples.every((q) => q.hit)
          ? st.samples[0].hit.surface
          : "unanchored screen";
      p.textContent = (st.text || "Sketch note") + " · " + loc;
      return p;
    }),
  );
  $("revision").textContent = label(active);
  $("undo").disabled = history().cursor === history().undoFloor;
  $("redo").disabled = history().cursor === history().log.length;
  $("objects").replaceChildren(
    ...s.objects.map((o) => {
      const b = document.createElement("button");
      b.textContent =
        (o.locked ? "Locked " : "") +
        o.kind +
        " · " +
        (o.kind === "deck" || o.kind === "area"
          ? area(o.points).toFixed(1) + " m²"
          : o.kind === "path"
            ? o.width + " m wide"
            : "1.2 m");
      b.classList.toggle("active", o.id === selected);
      b.onclick = () => {
        selected = o.id;
        refresh();
      };
      return b;
    }),
  );
  if (!s.objects.length) $("objects").textContent = "No proposals yet.";
  $("edit").hidden = !object();
  if (v3)
    $("treads").hidden =
      object()?.kind !== "deck" ||
      object().source === "conceptual access tread";
  $("levelwrap").hidden = !["deck", "area"].includes(object()?.kind);
  if (object()) {
    $("level").value = object().level ?? object().gradeLevel ?? "";
    $("lock").textContent = object().locked ? "Unlock" : "Lock";
  }
  $("feature").textContent =
    s.review.class + " · " + s.review.status + " · synthetic canopy at E6, N4";
  $("status").textContent =
    s.strokes.filter((st) => st.samples.some((p) => !p.hit)).length +
    " unresolved marks · metres";
  $("fixture").textContent = site.site + " slope · synthetic";
  $("renders").replaceChildren();
  const r = renders[active];
  if (r) {
    const tip = document.createElement("p");
    tip.textContent =
      r.stamp === stamp() &&
      (r.meshOnly || !r.appearance || r.appearance === $("appearance").value) &&
      (!r.camera ||
        JSON.stringify(r.camera) === JSON.stringify(art.cameraRecord()))
        ? "Current saved view"
        : "Stale view · scene changed";
    const pair = document.createElement("div");
    pair.className = "imagePair";
    for (const [src, title] of [
      [
        r.rgb,
        r.receipt
          ? "Mesh reference"
          : r.meshOnly || !r.appearance || r.appearance === "mesh"
            ? "Geometry"
            : "Saved appearance view",
      ],
      [r.mock, "Mock enhancement"],
    ]) {
      const fig = document.createElement("figure"),
        im = document.createElement("img"),
        cap = document.createElement("figcaption");
      im.src = src;
      cap.textContent = title;
      fig.append(im, cap);
      pair.append(fig);
    }
    $("renders").append(tip, pair);
    if (r.receipt) {
      const button = document.createElement("button");
      button.id = "saveView";
      button.textContent = "Save view and receipt";
      button.onclick = () => downloadView(r);
      $("renders").append(button);
    }
  }
  mapSync();
  save();
}
function commit(cmds, actor) {
  try {
    history().commit(study ? study.prepare(cmds) : cmds, actor);
    refresh();
    return true;
  } catch (e) {
    speak(e.message);
    return false;
  }
}
function cancel() {
  pending = null;
  gesture = null;
  mapDraft = null;
  assetDraft = null;
  art.previewStroke([]);
  $("choices").hidden = true;
  $("attach").hidden = true;
  $("accept").hidden = true;
  $("instruction").value = "";
  art.rebuild(state());
  if (mode !== "orbit") art.controls.enabled = false;
}
function setMode(next) {
  if (next !== "walk") study?.exitWalk();
  cancel();
  mode = next;
  art.controls.enabled = next === "orbit";
  for (const k of ["sketch", "select", "orbit", "bench"])
    $(k).classList.toggle("active", next === k);
  speak(
    {
      sketch: "Draw on terrain or a wall. Use two fingers to navigate.",
      select: "Select a proposal and drag it over ground.",
      orbit: "Drag to pan, right-drag to orbit, scroll to zoom.",
      bench: "Click terrain to preview a bench.",
    }[next],
  );
}
for (const k of ["sketch", "select", "orbit", "bench"])
  $(k).onclick = () => setMode(k);
function setCam(cam) {
  if (mode === "walk") setMode("orbit");
  if (commit([{ type: "SetCamera", value: cam }])) {
    art.setCamera(cam);
    refresh();
  }
}
for (const b of document.querySelectorAll("[data-camera]"))
  b.onclick = () => setCam(b.dataset.camera);
function sample(e) {
  const hit = art.hit(e.clientX, e.clientY);
  return {
    screen: [e.clientX, e.clientY],
    time: e.timeStamp,
    pressure: e.pressure,
    hit,
  };
}
function stroke() {
  return {
    id: crypto.randomUUID(),
    samples: [],
    frame: "ENU",
    baselineId: site.id,
    source: "pointer",
  };
}
function snap(pts) {
  return $("snap").checked
    ? pts.map((p) => p.map((v) => Math.round(v * 4) / 4))
    : pts;
}
function proposeBench(point, source = "asset") {
  cancel();
  const candidate = makeObject(site, "furniture", [point], source);
  try {
    validateObject(site, candidate);
  } catch (e) {
    speak(e.message);
    return;
  }
  assetDraft = candidate;
  art.rebuild({ ...state(), objects: [...state().objects, candidate] });
  $("accept").hidden = false;
  speak(
    "Bench preview at E " +
      point[0].toFixed(2) +
      ", N " +
      point[1].toFixed(2) +
      " m · synthetic ground. Confirm placement.",
  );
}
$("bench").ondragstart = (e) =>
  e.dataTransfer.setData("text/plain", "slopepack-bench");
canvas.ondragover = (e) => e.preventDefault();
canvas.ondrop = (e) => {
  e.preventDefault();
  const h = art.hit(e.clientX, e.clientY);
  if (
    e.dataTransfer.getData("text/plain") === "slopepack-bench" &&
    h?.surface === "terrain"
  )
    proposeBench(h.enu.slice(0, 2));
  else speak("Choose visible terrain for placement.");
};
$("accept").onclick = () => {
  if (
    assetDraft &&
    commit([{ type: "CreateObject", value: assetDraft }], assetDraft.source)
  ) {
    selected = assetDraft.id;
    setMode("select");
    refresh();
  }
};
$("agent").onclick = () => {
  const d = state().objects.find((o) => o.kind === "deck");
  const p = d
    ? [Math.max(...d.points.map((p) => p[0])) + 1, d.points[0][1]]
    : [2, 2];
  proposeBench(p, "local seating rule");
};
canvas.addEventListener(
  "pointerdown",
  (e) => {
    if (mode === "walk") return;
    contacts.add(e.pointerId);
    if (e.pointerType === "touch" && contacts.size > 1) {
      cancel();
      art.controls.enabled = true;
      speak("Two-finger navigation · stroke cancelled");
      return;
    }
    if (mode === "orbit" || e.button !== 0 || !siteVisible()) return;
    cancel();
    art.rebuild(state());
    canvas.focus({ preventScroll: true });
    canvas.setPointerCapture(e.pointerId);
    if (mode === "bench") {
      const h = art.hit(e.clientX, e.clientY);
      if (h?.surface === "terrain") proposeBench(h.enu.slice(0, 2));
      else speak("No ground here. Choose visible terrain.");
      return;
    }
    if (mode === "select") {
      selected = art.selected(e.clientX, e.clientY) ?? null;
      refresh();
      const h = art.hit(e.clientX, e.clientY);
      if (object() && h?.surface === "terrain")
        gesture = { pointer: e.pointerId, origin: h.enu, move: selected };
      return;
    }
    gesture = { pointer: e.pointerId, stroke: stroke() };
    gesture.stroke.samples.push(sample(e));
  },
  true,
);
canvas.onpointermove = (e) => {
  if (!gesture || gesture.pointer !== e.pointerId) return;
  if (gesture.stroke) {
    gesture.stroke.samples.push(sample(e));
    art.previewStroke(gesture.stroke.samples, e.timeStamp);
    const h = gesture.stroke.samples.at(-1).hit;
    speak(h ? "Drawing on " + h.surface : "No surface · unresolved screen ink");
  }
};
canvas.onpointerup = (e) => {
  contacts.delete(e.pointerId);
  if (!contacts.size) art.controls.enabled = mode === "orbit";
  if (!gesture || gesture.pointer !== e.pointerId) return;
  const action = gesture;
  gesture = null;
  if (action.move) {
    const h = art.hit(e.clientX, e.clientY);
    if (h?.surface === "terrain")
      move(h.enu[0] - action.origin[0], h.enu[1] - action.origin[1]);
    return;
  }
  pending = action.stroke;
  pending.samples.push(sample(e));
  const type = suggest(pending);
  speak(
    type === "note"
      ? "Mixed, wall or missing anchor. Keep ink or add a note."
      : type === "deck"
        ? "Closed footprint · choose a proposal or keep the ink."
        : "Open stroke · choose a path or keep the ink.",
  );
  $("choices").hidden = false;
  for (const b of document.querySelectorAll("[data-convert]"))
    b.disabled =
      type === "note" &&
      !["note", "ink", "plane-note"].includes(b.dataset.convert);
};
function interrupt(e) {
  contacts.delete(e.pointerId);
  if (gesture?.pointer === e.pointerId) {
    cancel();
    refresh();
    speak("Stroke cancelled. Draw again.");
  }
  if (!contacts.size) art.controls.enabled = mode === "orbit";
}
canvas.onpointercancel = interrupt;
canvas.onlostpointercapture = interrupt;
for (const b of document.querySelectorAll("[data-convert]"))
  b.onclick = () => {
    if (!pending) return;
    const kind = b.dataset.convert;
    if (["note", "plane-note"].includes(kind))
      pending.text = $("instruction").value;
    if (kind === "plane-note") {
      const height = Number($("planeHeight").value),
        p = pending.samples[0];
      const world = Number.isFinite(height)
        ? art.plane(...p.screen, height)
        : null;
      if (!world) {
        speak(
          "This camera ray misses the chosen plane. Keep a screen note or choose another plane.",
        );
        return;
      }
      pending.workPlane = {
        frame: "ENU",
        height,
        point: world,
        attachment: "explicit horizontal work plane",
        source: "homeowner",
      };
    }
    const cmds = [
      { type: "AddStroke", value: pending },
      { type: "ResolveStroke", id: pending.id, value: kind },
    ];
    let created;
    try {
      if (!["note", "ink", "plane-note"].includes(kind)) {
        created = makeObject(
          site,
          kind,
          snap(samplePoints(pending)),
          "sketch",
          pending.id,
        );
        cmds.push({ type: "CreateObject", value: created });
      }
      if (commit(cmds)) {
        selected = created?.id ?? null;
        cancel();
        refresh();
        speak("Saved " + kind + " · raw samples retained.");
      }
    } catch (e) {
      speak(e.message);
    }
  };
$("discard").onclick = () => {
  cancel();
  speak("Discarded. Draw another mark.");
};
function change(type, value) {
  const o = object();
  if (!o) return;
  commit([{ type, id: o.id, ...(value === undefined ? {} : { value }) }]);
}
function move(dx, dy) {
  const o = object();
  if (!o || Math.hypot(dx, dy) < 0.015) return;
  change("MoveObject", {
    points: snap(o.points.map(([x, y]) => [x + dx, y + dy])),
  });
}
$("east").onclick = () => move(1, 0);
$("level").onchange = (e) =>
  object()?.kind === "area"
    ? change("GradeArea", Number(e.target.value))
    : change("UpdateObject", { level: Number(e.target.value) });
function transform(angle, scale) {
  const o = object();
  if (!o) return;
  const [cx, cy] = o.points.reduce(
    (s, p) => s.map((v, i) => v + p[i] / o.points.length),
    [0, 0],
  );
  change("UpdateObject", {
    points: o.points.map(([x, y]) => [
      cx + scale * ((x - cx) * Math.cos(angle) - (y - cy) * Math.sin(angle)),
      cy + scale * ((x - cx) * Math.sin(angle) + (y - cy) * Math.cos(angle)),
    ]),
  });
}
$("rotate").onclick = () => transform(Math.PI / 12, 1);
$("resize").onclick = () => transform(0, 1.1);
$("material").onclick = () =>
  change("SetMaterial", {
    material: object()?.material === "cedar" ? "gravel" : "cedar",
  });
$("lock").onclick = () => change("UpdateObject", { locked: !object()?.locked });
$("remove").onclick = () => change("DeleteProposedObject");
$("duplicate").onclick = () => {
  const o = object();
  if (o)
    commit([
      {
        type: "CreateObject",
        value: {
          ...o,
          id: crypto.randomUUID(),
          locked: false,
          source: "duplicate",
          points: o.points.map(([x, y]) => [x, y + 1]),
        },
      },
    ]);
};
function step(back) {
  if (mode === "walk") setMode("orbit");
  cancel();
  back ? history().undo() : history().redo();
  art.setCamera(state().camera);
  refresh();
}
$("undo").onclick = () => step(true);
$("redo").onclick = () => step(false);
$("correct").onclick = () =>
  commit([{ type: "ReviewFeature", value: "tree canopy" }]);
$("reject").onclick = () =>
  commit([{ type: "ReviewFeature", value: "reject" }]);
document.onkeydown = (e) => {
  if (
    !siteVisible() ||
    (view === "embedded" && document.activeElement !== canvas) ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)
  )
    return;
  if (e.key === "Escape") {
    cancel();
    refresh();
    speak("Cancelled");
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    step(!e.shiftKey);
  }
  if (e.key === "ArrowRight" && selected) {
    e.preventDefault();
    move(0.25, 0);
  }
};
let panelRequest = 0;
async function show(next) {
  if (mode === "walk") setMode("orbit");
  const request = ++panelRequest;
  if (siteVisible()) thumbs[active] = boardThumbnail();
  unmount?.();
  unmount = null;
  cancel();
  view = next;
  document.body.dataset.view = next;
  canvas.hidden = next !== "site";
  $("embed").textContent = "Edit on board";
  $("atlas").hidden = next !== "map";
  $("infinite").hidden = next !== "board";
  $("boardTools").hidden = next !== "board";
  if (next === "map") {
    if (!$("atlas").getAttribute("src")) $("atlas").src = "/context/?embed=1";
    mapSync();
    speak("Draw a geographic footprint, then attach it to local ground.");
  }
  if (next === "board") {
    $("cards").replaceChildren();
    const cards = [...histories].map(([id]) => ({
      id,
      label: label(id),
      thumb: thumbs[id] ?? thumbs[active],
      aspect: art.cameraRecord().aspect,
    }));
    for (const c of cards) {
      const b = document.createElement("button");
      b.textContent = "Open " + c.label;
      b.onclick = () => open(c.id);
      $("cards").append(b);
    }
    const name = $("boardEngine").value;
    try {
      const module =
        name === "Excalidraw"
          ? await import("./board.js")
          : await import("./tlboard.js");
      if (view === "board" && request === panelRequest)
        unmount = module.mountBoard(
          $("infinite"),
          cards,
          open,
          key + ":board:" + name,
        );
    } catch (e) {
      speak(e.message);
      $("infinite").textContent = e.message;
    }
  }
  save();
}
function open(id) {
  if (!histories.has(id)) return;
  active = id;
  selected = null;
  show("site");
  art.setCamera(state().camera);
  refresh();
}
$("view3d").onclick = () => show("site");
$("map").onclick = () => show("map");
$("board").onclick = () => show("board");
$("embed").onclick = () => {
  if (view === "embedded") {
    thumbs[active] = boardThumbnail();
    show("board");
    return;
  }
  view = "embedded";
  document.body.dataset.view = view;
  canvas.hidden = false;
  $("embed").textContent = "Close live editor";
  canvas.focus({ preventScroll: true });
  speak("Draw in the live site. Pan the board outside it.");
};
$("boardEngine").onchange = () => show("board");
$("branch").onclick = () => {
  if (siteVisible()) thumbs[active] = boardThumbnail();
  const parent = active;
  active = "alternative-" + histories.size;
  histories.set(active, histories.get(parent).fork(active));
  thumbs[active] = thumbs[parent];
  refresh();
  show("board");
};
$("generate").onclick = async () => {
  if (!siteVisible()) return;
  if (v3 && !study?.canRender) {
    speak("Wait for the scene materials to finish loading.");
    return;
  }
  const dest = active;
  if (v3) cancel();
  const started = performance.now();
  const r = {
    rgb: art.geometryThumbnail(),
    meshOnly: true,
    ...(v3 ? { referenceProfile: "mesh-v1" } : {}),
    stamp: stamp(),
    camera: art.cameraRecord(),
    baselineId: site.id,
    revision: dest,
    appearance: $("appearance").value,
  };
  if (v3)
    r.receipt = await study.receipt(
      r.rgb,
      r.camera,
      performance.now() - started,
    );
  const im = new Image();
  im.src = r.rgb;
  await im.decode();
  const c = document.createElement("canvas");
  c.width = im.width;
  c.height = im.height;
  const ctx = c.getContext("2d");
  ctx.filter = "saturate(1.2) contrast(1.06) sepia(.12)";
  ctx.drawImage(im, 0, 0);
  r.mock = c.toDataURL("image/jpeg", 0.83);
  renders[dest] = r;
  refresh();
  speak("Geometry and local mock saved.");
};
$("export").onclick = async () => {
  const loader = document.createElement("a");
  const bundle = {
    site,
    revision: history().json(),
    gltf: await art.exportGLTF(),
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(bundle)], { type: "application/json" }),
  );
  loader.href = url;
  loader.download = "yard-study.json";
  loader.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
window.addEventListener("message", (e) => {
  if (e.origin !== location.origin || e.source !== $("atlas").contentWindow)
    return;
  const d = e.data;
  if (
    d?.kind === "slopepack-selection" &&
    state().objects.some((o) => o.id === d.id)
  ) {
    selected = d.id;
    refresh();
    return;
  }
  if (d?.kind === "slopepack-map-ready") {
    mapSync();
    return;
  }
  if (
    d?.kind === "slopepack-footprint" &&
    typeof d.requestId === "string" &&
    !mappedRequests.has(d.requestId) &&
    !state().strokes.some((st) => st.id === d.requestId) &&
    d.revision === active &&
    ["deck", "path", "area"].includes(d.geometryType) &&
    d.siteId === site.site &&
    d.crs === "local-ENU" &&
    JSON.stringify(d.origin) === JSON.stringify(site.originWgs84)
  ) {
    mapDraft = d;
    $("attach").hidden = false;
    speak(
      "Geographic footprint has no height. Attach it to this fixture terrain?",
    );
  }
});
$("attach").onclick = () => {
  const d = mapDraft;
  if (!d) return;
  try {
    const o = makeObject(
      site,
      d.geometryType,
      d.coordinates,
      "geographic footprint · ground confirmed",
    );
    if (Number.isFinite(d.elevation) && o.kind === "deck")
      o.level = d.elevation;
    const cmds = [];
    if (d.revision !== active || d.siteId !== site.site)
      throw Error("Draft belongs to an earlier site or revision.");
    if (d.rawSamples?.length) {
      cmds.push({
        type: "AddStroke",
        value: {
          id: d.requestId,
          baselineId: site.id,
          frame: "WGS84 / screen",
          interpretation: "unanchored geographic input",
          samples: d.rawSamples,
          source: "geo editor",
        },
      });
      o.footprintStrokeId = d.requestId;
    }
    cmds.push({ type: "CreateObject", value: o });
    if (commit(cmds, "geo editor")) {
      mappedRequests.set(d.requestId, o.id);
      selected = o.id;
      cancel();
      mapSync();
      speak("Attached to terrain and saved.");
    }
  } catch (e) {
    speak(e.message);
  }
};
$("appearance").onchange = async (e) => {
  const m = e.target.value;
  try {
    if (study) {
      if (study.pointsReceipt()) (await study.pointLayer()).visible = false;
      if ($("appearance").value !== m) return;
      if (["mesh", "points", "misregistered"].includes(m)) {
        if (appearance) (await appearance).setMode("mesh");
        if ($("appearance").value !== m) return;
        art.mode("mesh");
        let reason = "mesh appearance · canonical source and proposals.";
        if (m === "points") {
          const points = await study.pointLayer();
          if ($("appearance").value !== m) return;
          points.visible = true;
          reason =
            "points appearance · " +
            study.pointsReceipt().count +
            " registered WS2 returns; original elevations retained.";
        } else if (m === "misregistered") {
          const trial = study.registration.rejected;
          if (trial.mode !== "mesh-only")
            throw Error("Rejected-control fixture mismatch.");
          $("appearance").value = "mesh";
          reason =
            "Showing mesh. WS2 shifted returns missed held-out controls by up to " +
            trial.maxM.toFixed(3) +
            " m.";
        }
        $("evidence").textContent =
          m === "points"
            ? "WS2 synthetic returns · teal ground / amber unclassified"
            : "Synthetic fixture · ground and house locked";
        refresh();
        speak(reason);
        return;
      }
    }
    const layers = import.meta.glob("../hybrid/editor-layer.js");
    if (!appearance) {
      const load = Object.values(layers)[0];
      if (!load) throw Error("Hybrid adapter missing");
      appearance = load().then((module) =>
        module.makeAppearance({
          THREE,
          scene: art.scene,
          renderer: art.renderer,
          slope: site.slope,
        }),
      );
    }
    const adapter = await appearance;
    if ($("appearance").value !== m) return;
    const result = adapter.setMode(
      m === "splat-rejected" ? "misregistered" : m,
    );
    art.mode(result.mode);
    $("appearance").value = result.mode;
    const captured = ["splat", "hybrid"].includes(result.mode);
    $("evidence").textContent = captured
      ? "Houseplant © Marcel Padilla · CC BY 4.0 · display scale"
      : "Synthetic fixture · ground and house locked";
    refresh();
    speak(
      (m === "splat-rejected"
        ? "Showing mesh. Legacy splat fixture rejected its own shifted controls."
        : result.reason) ??
        result.mode + " appearance · measurements use canonical geometry.",
    );
  } catch (err) {
    art.mode("mesh");
    appearance = null;
    $("appearance").value = "mesh";
    speak("Mesh fallback · " + err.message);
  }
};
art.controls.addEventListener("end", () => {
  if (siteVisible() && renders[active]) refresh();
});
if (v3)
  study = installStudy({
    site,
    art,
    state,
    selected: object,
    setMode,
    commit,
    refresh,
    speak,
  });
art.setCamera(state().camera);
setMode("sketch");
refresh();
document.body.dataset.view = "site";
requestAnimationFrame(() =>
  requestAnimationFrame(() => {
    window.canvasLab = {
      readyMs: performance.now(),
      study,
      state: () => structuredClone(state()),
      baseline: site,
      log: () => history().json(),
      screen: art.screen,
      metrics: () => ({
        intervals: art.intervals,
        feedback: art.latencies,
        render: art.info(),
      }),
      views: () => ({ view, mode, active }),
      resetMetrics: art.startMetrics,
    };
  }),
);
