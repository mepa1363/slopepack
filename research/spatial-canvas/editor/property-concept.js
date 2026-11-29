import * as THREE from "three";
import { groundSupport, readPoints } from "./property-support.js";
import { zipSync, strToU8 } from "three/addons/libs/fflate.module.js";
import { contentHash } from "../../rd-v3/identity.mjs";
import { solarPosition } from "../../rd-v3/solar.mjs";
import assets from "../../rd-v3/rendering/assets/sources.json";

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
  getCamera,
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
    ui.conceptExport.disabled = true;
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
    revision = {
      schema: 1,
      baselineId,
      id: "property-concept",
      objects: [
        {
          id,
          kind: "deck",
          points: footprint,
          level: h,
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
    ui.conceptExport.disabled = false;
  }
  on(input, "change", async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    const token = ++generation;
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
      ui.conceptExport.disabled = true;
      display().catch((e) => {
        status.textContent = e.message;
      });
    });
  on(ui.conceptExport, "click", async () => {
    try {
      const { camera, target } = getCamera();
      if (!mesh || !camera.isPerspectiveCamera || !ui.drawing.hidden)
        throw Error("Choose Yard view or Whole site and a valid deck first.");
      const t0 = performance.now(),
        w = renderer.domElement.width,
        h = renderer.domElement.height;
      const capturedRevision = structuredClone(revision);
      const capturedMaterial = structuredClone(materialRecord);
      const request = {
        schema: 1,
        siteHash: capturedRevision.baselineId,
        revisionHash: "",
        camera: {
          id: "private-orbit",
          eye: enu(camera.position),
          target: enu(target),
          up: enu(camera.up),
          fovY: camera.fov,
          near: camera.near,
          far: camera.far,
        },
        viewport: [w, h],
        lighting: { ...lighting },
        quality: "L2",
        rendererVersion: "property-deck-study/three-r" + THREE.REVISION,
      };
      render();
      const uri = renderer.domElement.toDataURL("image/png");
      const bytes = Uint8Array.from(atob(uri.split(",")[1]), (c) =>
        c.charCodeAt(0),
      );
      const layers = {
        surface: ui.surface.value,
        scan: ui.scan.checked,
        outlines: ui.outlines.checked,
      };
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
      const manifest = {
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
