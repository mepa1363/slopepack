import * as THREE from "three";
import Ajv from "ajv";
import schema from "../../rd-v3/exchange.schema.json";
import { inspectMove, inspectionStart } from "./property-inspection.js";
import { groundSupport, readPoints } from "./property-support.js";
import { zipSync, strToU8 } from "three/addons/libs/fflate.module.js";
import { contentHash } from "../../rd-v3/identity.mjs";
import { solarPosition } from "../../rd-v3/solar.mjs";
import assets from "../../rd-v3/rendering/assets/sources.json";

const ajv = new Ajv({ allowUnionTypes: true, validateFormats: false });
ajv.addSchema(schema);
const validResult = ajv.getSchema(schema.$id + "#/definitions/RenderResult");

const urls = import.meta.glob("../../rd-v3/rendering/assets/*-Diffuse.webp", {
  eager: true,
  query: "?url",
  import: "default",
});
const enu = (v) => [v.x, -v.z, v.y];
// The private adapter consumes an explicit saved design and the checksummed pack.
export function bindPropertyConcept({
  ui,
  scene,
  renderer,
  pack,
  terrain,
  meta,
  render,
  view,
  captureReference,
  getCamera,
  setCamera,
  heightAt,
  checkScan,
  signal,
}) {
  const panel = ui.concept;
  panel.hidden = false;
  const input = ui.conceptFile,
    status = ui.conceptStatus,
    edits = ui.conceptEdits;
  edits.hidden = true;
  status.textContent =
    "Open a saved footprint to preview it on accepted ground.";
  const on = (el, event, fn) => el.addEventListener(event, fn, { signal });
  const materials = { cedar: "wood_floor_deck", stone: "rectangular_paving" };
  const siteHash = contentHash({
    files: meta.files,
    origin: pack.origin,
    placement: meta.placement,
  });
  let active = "property-concept",
    parent = null,
    records = new Map(),
    walk = null,
    returnCamera = null,
    scanCheck = null;
  const inputControls = [
    ui.conceptExport,
    ui.propertyBranch,
    ui.propertyFork,
    ui.saveStudies,
    ui.inspectGround,
    ui.inspectDeck,
  ];
  const enabled = (yes) => {
    for (const control of inputControls) control.disabled = !yes;
  };
  function bookmark() {
    const { camera, target } = getCamera();
    if (!camera.isPerspectiveCamera || !ui.drawing.hidden)
      throw Error("Choose a perspective property view first.");
    return {
      id: "private-orbit",
      eye: enu(camera.position),
      target: enu(target),
      up: enu(camera.up),
      fovY: camera.fov,
      near: camera.near,
      far: camera.far,
    };
  }
  function acceptedRevision(
    baselineId,
    id,
    points,
    level,
    material,
    branch,
    ancestor,
  ) {
    return {
      schema: 1,
      baselineId,
      id: branch,
      ...(ancestor ? { parent: ancestor } : {}),
      objects: [
        {
          id,
          kind: "deck",
          points,
          level,
          width: 0.8,
          material,
          locked: false,
          source: "reviewed private footprint",
          strokeId: null,
          anchor: {
            surface: "terrain",
            version: baselineId,
            frame: "ENU",
            reference: "level relative to pack origin",
          },
        },
      ],
    };
  }
  async function remember() {
    if (!revision || ui.conceptExport.disabled)
      throw Error("Wait for a valid deck preview.");
    const snapshot = {
      id: active,
      parent,
      points: structuredClone(footprint),
      gapM: Number(ui.conceptHeight.value),
      material: ui.conceptMaterial.value,
      hour: ui.conceptSun.value,
      camera: bookmark(),
      scanCase: ui.scanCase.value,
      layers: {
        scan: ui.scan.checked,
        outlines: ui.outlines.checked,
        surface: ui.surface.value,
      },
      revisionHash: await contentHash(revision),
    };
    records.set(snapshot.id, snapshot);
    return snapshot;
  }
  function options() {
    const ids = [...new Set(["property-concept", ...records.keys(), active])];
    ui.propertyBranch.replaceChildren(
      ...ids.map(
        (id, i) => new Option(i ? "Alternative " + i : "Original", id),
      ),
    );
    ui.propertyBranch.value = active;
  }
  function resetWalk() {
    walk = null;
    returnCamera = null;
    ui.inspectionControls.hidden = true;
    ui.inspectStatus.textContent = "";
  }
  function leaveWalk() {
    if (!walk) return;
    if (returnCamera) setCamera(returnCamera);
    resetWalk();
  }
  function walkView() {
    const eye = [walk.e, walk.n, walk.z + 1.65];
    setCamera(
      {
        ...returnCamera,
        eye,
        target: [
          eye[0] + Math.sin(walk.yaw),
          eye[1] + Math.cos(walk.yaw),
          eye[2] - 0.12,
        ],
        up: [0, 0, 1],
        fovY: 58,
      },
      true,
    );
    ui.inspectStatus.textContent =
      "Eye level on " + walk.surface + " · 1.65 m above the supported surface.";
  }
  function context() {
    return { deck: revision.objects[0], pack, terrain, heightAt };
  }
  function press(control, fn) {
    on(control, "click", async () => {
      try {
        await fn();
      } catch (error) {
        status.textContent = error.message;
      }
    });
  }
  for (const [button, side] of [
    [ui.inspectGround, "ground"],
    [ui.inspectDeck, "deck"],
  ])
    press(button, () => {
      const next = inspectionStart(side, context());
      if (!walk) returnCamera = bookmark();
      ui.surface.value = "ground";
      ui.surface.dispatchEvent(new Event("change"));
      walk = next;
      ui.inspectionControls.hidden = false;
      walkView();
    });
  press(ui.inspectEnd, leaveWalk);
  on(ui.surface, "change", () => {
    if (walk && ui.surface.value !== "ground") leaveWalk();
  });
  on(ui.draw, "click", leaveWalk);
  for (const [button, amount] of [
    [ui.inspectForward, 0.24],
    [ui.inspectBack, -0.24],
  ])
    press(button, () => {
      try {
        walk = inspectMove(walk, amount, context());
        walkView();
      } catch (e) {
        ui.inspectStatus.textContent = "Stopped · " + e.message;
      }
    });
  for (const [button, turn] of [
    [ui.inspectLeft, -1],
    [ui.inspectRight, 1],
  ])
    press(button, () => {
      walk.yaw += (turn * Math.PI) / 12;
      walkView();
    });
  for (const button of [ui.yard, ui.site, ui.plan, ui.cad])
    on(button, "click", resetWalk);
  function registration() {
    scanCheck = checkScan(ui.scanCase.value === "shift");
    ui.scanCheck.textContent =
      scanCheck.result === "mesh-only"
        ? "Shifted display registration rejected. " +
          scanCheck.maxM.toFixed(2) +
          " m displacement. Showing terrain and design."
        : "Archive display placement agrees on " +
          scanCheck.checks +
          " points. Physical registration remains provisional.";
  }
  on(ui.scanCase, "change", registration);
  const restore = async (snapshot) => {
    leaveWalk();
    footprint = structuredClone(snapshot.points);
    support = groundSupport(footprint, pack, terrain);
    active = snapshot.id;
    parent = snapshot.parent;
    ui.conceptHeight.value = String(snapshot.gapM);
    ui.conceptMaterial.value = snapshot.material;
    ui.conceptSun.value = snapshot.hour;
    ui.scanCase.value = snapshot.scanCase;
    registration();
    ui.surface.value = snapshot.layers.surface;
    ui.scan.checked = snapshot.layers.scan;
    ui.outlines.checked = snapshot.layers.outlines;
    ui.surface.dispatchEvent(new Event("change"));
    edits.hidden = false;
    view("yard");
    options();
    await display();
    setCamera(snapshot.camera);
  };
  press(ui.propertyFork, async () => {
    if (records.size >= 100) throw Error("This study can hold 100 designs.");
    await remember();
    parent = active;
    active = "alternative-" + crypto.randomUUID();
    options();
    await display();
    await remember();
  });
  on(ui.propertyBranch, "change", async () => {
    const selected = ui.propertyBranch.value;
    try {
      await remember();
      await restore(records.get(selected));
    } catch (e) {
      ui.propertyBranch.value = active;
      status.textContent = e.message;
    }
  });
  press(ui.saveStudies, async () => {
    await remember();
    const doc = {
      schema: 1,
      kind: "private-property-alternatives",
      siteHash: await siteHash,
      active,
      branches: [...records.values()],
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "private-alternatives.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  });
  on(ui.openStudies, "change", async () => {
    const token = generation;
    const file = ui.openStudies.files[0];
    ui.openStudies.value = "";
    if (!file) return;
    try {
      if (file.size > 1024 * 1024) throw Error("Study file too large.");
      const doc = JSON.parse(await file.text()),
        baseline = await siteHash;
      if (
        doc.schema !== 1 ||
        doc.kind !== "private-property-alternatives" ||
        doc.siteHash !== baseline ||
        !Array.isArray(doc.branches) ||
        !doc.branches.length ||
        doc.branches.length > 100
      )
        throw Error("Choose alternatives saved for this property.");
      const imported = new Map();
      for (const b of doc.branches) {
        if (
          !/^(property-concept|alternative-[a-f0-9-]{36})$/.test(b.id) ||
          imported.has(b.id) ||
          (b.id === "property-concept"
            ? b.parent !== null
            : !imported.has(b.parent)) ||
          !Number.isFinite(b.gapM) ||
          b.gapM < 0.01 ||
          b.gapM > 4 ||
          !Object.hasOwn(materials, b.material) ||
          !["08", "12", "19"].includes(b.hour) ||
          !["normal", "shift"].includes(b.scanCase) ||
          !["none", "ground", "dtm", "dsm"].includes(b.layers?.surface) ||
          typeof b.layers.scan !== "boolean" ||
          typeof b.layers.outlines !== "boolean"
        )
          throw Error("Invalid alternative record.");
        const c = b.camera;
        if (
          !c ||
          ![c.eye, c.target, c.up].every(
            (v) =>
              Array.isArray(v) && v.length === 3 && v.every(Number.isFinite),
          ) ||
          ![c.fovY, c.near, c.far].every(Number.isFinite) ||
          c.fovY <= 0 ||
          c.fovY >= 180 ||
          c.near <= 0 ||
          c.far <= c.near ||
          Math.hypot(...c.eye.map((x, i) => x - c.target[i])) < 1e-5 ||
          Math.abs(Math.hypot(...c.up) - 1) > 1e-6
        )
          throw Error("Invalid saved camera.");
        const covered = groundSupport(b.points, pack, terrain),
          id = "deck-" + (await contentHash(b.points)).slice(0, 16);
        const candidate = acceptedRevision(
          baseline,
          id,
          b.points,
          covered.highest + b.gapM,
          b.material,
          b.id,
          b.parent,
        );
        if ((await contentHash(candidate)) !== b.revisionHash)
          throw Error("Alternative revision mismatch.");
        imported.set(b.id, b);
      }
      if (!imported.has(doc.active) || !imported.has("property-concept"))
        throw Error("Missing active or original alternative.");
      if (token !== generation || signal.aborted) return;
      records = imported;
      await restore(records.get(doc.active));
    } catch (e) {
      status.textContent = e.message;
    }
  });
  const sun = scene.children.find((light) => light.isDirectionalLight);
  let geometry = null,
    footprint = null,
    support = null,
    mesh = null,
    revision = null,
    lighting = null,
    asset = null,
    materialRecord = null,
    generation = 0;
  const clear = () => {
    if (mesh) {
      scene.remove(mesh);
      mesh.geometry.dispose();
      mesh.material.dispose();
      mesh = null;
    }
  };
  signal.addEventListener("abort", () => {
    generation++;
    clear();
    asset?.dispose();
    panel.hidden = true;
  });
  async function display() {
    const token = ++generation;
    enabled(false);
    if (!footprint) return;
    const gap = Number(ui.conceptHeight.value);
    if (!Number.isFinite(gap) || gap < 0.01 || gap > 4) {
      clear();
      status.textContent = "Choose a height from 0.01 to 4 m.";
      render();
      return;
    }
    const material = ui.conceptMaterial.value;
    const spec = assets.find((v) => v.id === materials[material] + "/Diffuse");
    let map = null,
      verifiedHash = null,
      objectURL = null;
    try {
      const response = await fetch(
        urls["../../rd-v3/rendering/assets/" + spec.path],
        { signal },
      );
      if (!response.ok) throw Error("material unavailable");
      const bytes = await response.arrayBuffer();
      const digest = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (b) => b.toString(16).padStart(2, "0"),
      ).join("");
      if (digest !== spec.contentHash)
        throw Error("material checksum mismatch");
      objectURL = URL.createObjectURL(
        new Blob([bytes], { type: "image/webp" }),
      );
      map = await new THREE.TextureLoader().loadAsync(objectURL);
      verifiedHash = digest;
    } catch {
      /* A missing or unverified asset falls back to the solid color recorded below. */
    } finally {
      if (objectURL) URL.revokeObjectURL(objectURL);
    }
    if (token !== generation) {
      map?.dispose();
      return;
    }
    clear();
    asset?.dispose();
    asset = map;
    materialRecord = {
      id: spec.id,
      source: spec.source,
      license: spec.license,
      contentHash: verifiedHash,
      mode: map ? "verified texture" : "solid color fallback",
      baseColor: map ? "#ffffff" : "#ae906f",
    };
    const h = support.highest + gap;
    const baselineId = await siteHash;
    if (token !== generation) return;
    const id = "deck-" + (await contentHash(footprint)).slice(0, 16);
    if (token !== generation) return;
    revision = acceptedRevision(
      baselineId,
      id,
      footprint,
      h,
      material,
      active,
      parent,
    );
    const shape = new THREE.Shape(
      footprint.map((p) => new THREE.Vector2(...p)),
    );
    geometry = new THREE.ShapeGeometry(shape);
    const pos = geometry.attributes.position;
    for (let i = 0; i < pos.count; i++)
      pos.setXYZ(i, pos.getX(i), h, -pos.getY(i));
    geometry.computeVertexNormals();
    if (map) {
      map.colorSpace = THREE.SRGBColorSpace;
      map.wrapS = map.wrapT = THREE.RepeatWrapping;
      map.repeat.set(...spec.dimensionsM.map((m) => 1 / m));
    }
    mesh = new THREE.Mesh(
      geometry,
      new THREE.MeshStandardMaterial({
        map,
        color: map ? 0xffffff : 0xae906f,
        roughness: 0.85,
        side: THREE.DoubleSide,
      }),
    );
    mesh.name = id;
    scene.add(mesh);
    lighting = {
      instant: "2026-06-21T" + ui.conceptSun.value + ":00:00-06:00",
      timezone: "America/Edmonton",
    };
    const angles = solarPosition(lighting.instant, 51.05, -114.07);
    const [east, north, up] = angles.enu;
    sun.position.set(east * 100, up * 100, -north * 100);
    sun.intensity = up > 0 ? 1.8 : 0;
    status.textContent =
      "Concept deck · " +
      support.area.toFixed(1) +
      " m² on source-supported ground. Top " +
      (pack.origin.h + h).toFixed(2) +
      " m " +
      pack.origin.vdatum +
      ". Approximate Calgary-centre lighting. " +
      (map
        ? "Poly Haven CC0 material."
        : "Material map unavailable; solid color shown.");
    render();
    enabled(true);
  }
  on(input, "change", async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const token = ++generation;
    leaveWalk();
    enabled(false);
    clear();
    footprint = null;
    revision = null;
    edits.hidden = true;
    render();
    try {
      if (file.size > 65536) throw Error("Footprint is too large.");
      const draft = JSON.parse(await file.text());
      if (token !== generation) return;
      const pts = readPoints(draft, pack.origin);
      const check = groundSupport(pts, pack, terrain);
      leaveWalk();
      active = "property-concept";
      parent = null;
      records = new Map();
      options();
      ui.scanCase.value = "normal";
      registration();
      footprint = pts;
      support = check;
      edits.hidden = false;
      ui.surface.value = "ground";
      ui.surface.dispatchEvent(new Event("change"));
      view("yard");
      await display();
    } catch (e) {
      if (!signal.aborted) status.textContent = e.message;
    }
  });
  for (const control of [ui.conceptHeight, ui.conceptMaterial, ui.conceptSun])
    on(control, "change", () => {
      leaveWalk();
      enabled(false);
      display().catch((e) => {
        status.textContent = e.message;
      });
    });
  on(ui.conceptExport, "click", async () => {
    try {
      if (!mesh || ui.conceptExport.disabled)
        throw Error("Choose Yard view or Whole site and a valid deck first.");
      const t0 = performance.now(),
        w = renderer.domElement.width,
        h = renderer.domElement.height;
      const capturedRevision = structuredClone(revision);
      const capturedMaterial = structuredClone(materialRecord);
      const capturedScan = structuredClone(scanCheck);
      const layers = {
        surface: ui.surface.value,
        scan: ui.scan.checked,
        outlines: ui.outlines.checked,
      };
      const request = {
        schema: 1,
        siteHash: capturedRevision.baselineId,
        revisionHash: "",
        camera: bookmark(),
        viewport: [w, h],
        lighting: { ...lighting },
        quality: "L2",
        rendererVersion: "property-deck-study/three-r" + THREE.REVISION,
      };
      const uri = captureReference();
      const bytes = Uint8Array.from(atob(uri.split(",")[1]), (c) =>
        c.charCodeAt(0),
      );
      request.revisionHash = await contentHash(capturedRevision);
      const sha256 = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (v) => v.toString(16).padStart(2, "0"),
      ).join("");
      const result = {
        request,
        passes: [{ kind: "rgb", path: "view.png", sha256 }],
        durationMs: performance.now() - t0,
        warnings: [
          ...(capturedMaterial.contentHash
            ? []
            : [
                "Texture unavailable or unverified. Applied solid color fallback.",
              ]),
          "Private provisional concept. Field registration unverified. Deck level uses conservative maximum height of overlapping measured grid cells. Lighting uses Calgary centre and approximate grid north.",
        ],
      };
      if (!validResult(result))
        throw Error("Render receipt failed the shared spatial contract.");
      const manifest = {
        appearance: {
          schema: 1,
          layers,
          scanRegistration: capturedScan?.result,
          materialId: capturedMaterial.id,
          materialHash: capturedMaterial.contentHash,
          fallbackColor: capturedMaterial.contentHash
            ? null
            : capturedMaterial.baseColor,
          sketchOverlay: false,
        },
        site: {
          origin: pack.origin,
          sourceHashes: meta.files,
          placement: meta.placement,
          units: "m",
          source: "local checksummed pack",
        },
        revision: capturedRevision,
        material: capturedMaterial,
        layers,
        displayRegistration: capturedScan,
        renderer: result,
      };
      const bundle = zipSync(
        {
          "view.png": bytes,
          "receipt.json": strToU8(JSON.stringify(manifest, null, 2)),
        },
        { level: 0 },
      );
      const url = URL.createObjectURL(
        new Blob([bundle], { type: "application/zip" }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = "private-deck-view.zip";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
    } catch (e) {
      status.textContent = e.message;
    }
  });
}
