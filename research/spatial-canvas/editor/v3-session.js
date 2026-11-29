import benchmark from "../../rd-v3/benchmark.json";
import observations from "../../rd-v3/reconstruction/observations.json";
import { zipSync, strToU8 } from "three/addons/libs/fflate.module.js";
import { contentHash } from "../../rd-v3/identity.mjs";
import {
  accessTreads,
  advance,
  support,
  walkPose,
  maintainAccess,
} from "./walk.js";
import { checkObservedFootprint } from "./coverage.js";
import * as THREE from "three";
import { loadRegisteredPoints } from "../../rd-v3/reconstruction/registered-points.mjs";

const el = (id) => document.getElementById(id);
function imageBytes(uri) {
  return Uint8Array.from(atob(uri.split(",")[1]), (c) => c.charCodeAt(0));
}
export function downloadView(render) {
  const bytes = zipSync(
    {
      "view.jpg": imageBytes(render.rgb),
      "render.json": strToU8(JSON.stringify(render.receipt, null, 2)),
    },
    { level: 0 },
  );
  const url = URL.createObjectURL(
    new Blob([bytes], { type: "application/zip" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "design-view.zip";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function benchmarkFor(site) {
  return benchmark.sites[site.site];
}
export function validatorFor(site) {
  const entry = benchmarkFor(site),
    obs = observations.sites[site.site];
  if (
    entry.siteHash !== obs.siteHash ||
    !obs.support.safeBounds ||
    !obs.support.unsupportedBounds
  )
    throw Error("Source coverage unavailable.");
  return (object) => checkObservedFootprint(object, obs.support);
}
export function seedStudy(history, entry) {
  history.commit(
    entry.revision.objects.map((value) => ({ type: "CreateObject", value })),
    "v3 benchmark",
  );
}
function revision(entry, s) {
  const result = {
    schema: 1,
    baselineId: entry.site.id,
    id: s.revision === "original" ? entry.revision.id : s.revision,
    objects: s.objects,
  };
  if (s.parent)
    result.parent = s.parent === "original" ? entry.revision.id : s.parent;
  if (s.strokes.length) result.strokes = s.strokes;
  if (s.review.status !== "candidate") result.review = s.review;
  if (s.removals.length) result.removals = s.removals;
  return result;
}

export function installStudy({
  site,
  art,
  state,
  selected,
  setMode,
  commit,
  refresh,
  speak,
}) {
  const entry = benchmarkFor(site);
  const obs = observations.sites[site.site];
  if (entry.siteHash !== obs.siteHash)
    throw Error("Observation baseline mismatch");
  const coverage = obs.support;
  const unknown = coverage.unsupportedBounds;
  let pointLayer = null,
    pointReceipt = null;
  async function registeredLayer() {
    if (obs.registration.accepted.mode !== "registered")
      throw Error("Source registration withheld.");
    const data = await loadRegisteredPoints(
      site.site,
      entry.siteHash,
      obs.asset.contentHash,
    );
    const geometry = new THREE.BufferGeometry(),
      xyz = new Float32Array(data.count * 3),
      colors = new Float32Array(data.count * 3);
    let observedMin = Infinity,
      observedMax = -Infinity;
    for (let i = 0; i < data.count; i++) {
      const [east, north, up] = data.positions.subarray(3 * i, 3 * i + 3);
      xyz.set([east, up, -north], 3 * i);
      colors.set(
        data.classifications[i] === 2 ? [0.2, 0.89, 0.83] : [1, 0.56, 0.2],
        3 * i,
      );
      if (data.classifications[i] === 2) {
        const residual = up - east * site.slope;
        observedMin = Math.min(observedMin, residual);
        observedMax = Math.max(observedMax, residual);
      }
    }
    geometry.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    const cloud = new THREE.Points(
      geometry,
      new THREE.PointsMaterial({ size: 0.095, vertexColors: true }),
    );
    cloud.name = "Registered WS2 source returns";
    cloud.visible = false;
    cloud.raycast = () => {};
    art.scene.add(cloud);
    pointReceipt = {
      sourceHash: data.sourceHash,
      contentHash: data.contentHash,
      count: data.count,
      groundResidualRangeM: [observedMin, observedMax],
    };
    return cloud;
  }
  const lights = { morning: "08:00", noon: "12:00", evening: "19:00" };
  let walking = false,
    position = null,
    yaw = 0,
    returnPose = null,
    settings = null;
  const bookmarks = el("bookmark");
  function pose(pose) {
    art.setBookmark(pose);
  }
  function bookmarkRecord() {
    const cam = art.cameraRecord();
    return {
      id: "editor",
      eye: cam.eye,
      target: cam.target,
      up: cam.up,
      fovY: cam.fov,
      near: cam.near,
      far: cam.far,
    };
  }
  function exitWalk(restore = true) {
    if (!walking) return;
    walking = false;
    el("walkControls").hidden = true;
    if (restore && returnPose) pose(returnPose);
    el("walk").setAttribute("aria-pressed", "false");
  }
  function enterWalk() {
    if (walking) {
      setMode("orbit");
      return;
    }
    setMode("walk");
    walking = true;
    returnPose = bookmarkRecord();
    const eye = returnPose.eye;
    const floor = support(entry.site, state().objects, eye, coverage);
    const preset = entry.cameras.find((c) => c.id === "eye-se");
    let start = floor.blocked || eye[2] - floor.z > 3 ? preset : returnPose;
    const deck = selected();
    const bottom = state()
      .objects.filter((o) => deck && o.id.startsWith(deck.id + "-tread-"))
      .at(-1);
    if (bottom && deck?.kind === "deck") {
      const [a, b, c, d] = bottom.points;
      const east = (c[0] + d[0]) / 2 + (d[0] - a[0]) * 2;
      const north = (c[1] + d[1]) / 2 + (d[1] - a[1]) * 2;
      start = {
        eye: [east, north],
        target: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2],
      };
    }
    let [e, n] = start.eye;
    let ground = support(entry.site, state().objects, [e, n], coverage);
    // A new proposal can obscure the bookmark. Find a nearby supported landing.
    if (ground.blocked) {
      let found = false;
      for (const camera of entry.cameras.filter((c) =>
        c.id.startsWith("eye-"),
      )) {
        [e, n] = camera.eye;
        ground = support(entry.site, state().objects, [e, n], coverage);
        if (!ground.blocked) {
          start = camera;
          found = true;
          break;
        }
      }
      if (!found) {
        setMode("orbit");
        speak("Eye-level bookmarks are obstructed. Choose another view.");
        return;
      }
    }
    position = { e, n, ...ground };
    yaw = Math.atan2(start.target[0] - e, start.target[1] - n);
    pose(walkPose(position, yaw));
    el("walkControls").hidden = false;
    el("walk").setAttribute("aria-pressed", "true");
    speak(
      "Walk with the arrows. A and D turn. Escape returns to the prior camera.",
    );
  }
  function motion(key) {
    if (!walking) return;
    if (key === "left" || key === "right")
      yaw += ((key === "left" ? -1 : 1) * Math.PI) / 12;
    else {
      const distance = key === "forward" ? 0.32 : -0.32;
      position = advance(
        entry.site,
        state().objects,
        position,
        [Math.sin(yaw) * distance, Math.cos(yaw) * distance],
        coverage,
      );
    }
    pose(walkPose(position, yaw));
    const current = state().objects.find((o) => o.id === position.surface);
    const surface =
      current?.source === "conceptual access tread"
        ? "access step"
        : (current?.kind ?? "terrain");
    speak(
      position.blocked ||
        "Standing on " +
          surface +
          " · eye " +
          (position.z + 1.65).toFixed(2) +
          " m above fixture datum",
    );
  }
  el("studyTools").hidden = false;
  const selector = el("appearance");
  selector.querySelector('[value="points"]').textContent =
    "WS2 registered returns";
  selector.querySelector('[value="misregistered"]').textContent =
    "Test shifted WS2 returns";
  selector.querySelector('[value="splat"]').textContent = "Legacy capture only";
  selector.querySelector('[value="hybrid"]').textContent =
    "Legacy capture + design";
  selector.add(new Option("Test shifted legacy capture", "splat-rejected"));
  document.querySelector('.nav a[href="./property.html"]').href =
    "./property.html?study=v3";
  for (const camera of entry.cameras)
    bookmarks.add(new Option(camera.id, camera.id));
  bookmarks.value = "orbit";
  bookmarks.onchange = () => {
    setMode("orbit");
    pose(entry.cameras.find((c) => c.id === bookmarks.value));
    refresh();
  };
  el("walk").onclick = enterWalk;
  for (const button of document.querySelectorAll("[data-walk]"))
    button.onclick = () => motion(button.dataset.walk);
  const keys = {
    ArrowUp: "forward",
    w: "forward",
    ArrowDown: "back",
    s: "back",
    ArrowLeft: "left",
    a: "left",
    ArrowRight: "right",
    d: "right",
  };
  document.addEventListener(
    "keydown",
    (e) => {
      if (
        !walking ||
        e.ctrlKey ||
        e.metaKey ||
        ["INPUT", "SELECT", "TEXTAREA"].includes(e.target.tagName)
      )
        return;
      if (e.key === "Escape" || keys[e.key]) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (e.key === "Escape") setMode("orbit");
        else motion(keys[e.key]);
      }
    },
    true,
  );
  el("treads").onclick = () => {
    try {
      const deck = selected();
      if (deck?.kind !== "deck" || deck.source === "conceptual access tread")
        throw Error("Select a deck first.");
      const steps = accessTreads(entry.site, deck);
      if (
        commit(
          steps.map((value) => ({ type: "CreateObject", value })),
          "homeowner",
        )
      )
        speak(steps.length + " conceptual treads added in a single edit.");
    } catch (e) {
      speak(e.message);
    }
  };
  el("treeTarget").replaceChildren(
    ...obs.trees.map((t) => new Option(t.id, t.id)),
  );
  el("treeNote").onclick = () => {
    const tree = obs.trees.find((t) => t.id === el("treeTarget").value);
    const terrain = art.hit(
      ...art.screen([tree.east, tree.north, tree.east * site.slope]),
    );
    if (
      terrain?.surface !== "terrain" ||
      Math.hypot(terrain.enu[0] - tree.east, terrain.enu[1] - tree.north) >
        0.005
    ) {
      speak("Tree ground anchor is hidden. Choose the plan camera.");
      return;
    }
    const id = "preserve-" + tree.id;
    if (state().strokes.some((s) => s.id === id)) {
      speak("A preservation note already exists for " + tree.id + ".");
      return;
    }
    if (
      commit([
        {
          type: "AddStroke",
          value: {
            id,
            baselineId: site.id,
            frame: "ENU",
            source: "homeowner · synthetic tree candidate",
            interpretation: "note",
            text:
              "Preserve " + tree.id + " · candidate position, species unknown",
            samples: [
              {
                screen: art.screen(terrain.enu),
                time: performance.now(),
                hit: terrain,
              },
            ],
          },
        },
      ])
    )
      speak("Saved preservation note for " + tree.id + ".");
  };
  el("sourceDetails").textContent =
    obs.trees.length +
    " tree candidates · species unknown. Held-out registration RMS " +
    (obs.registration.accepted.rmseM * 1000).toFixed(1) +
    " mm on synthetic controls. Ground coverage gap E " +
    unknown[0].toFixed(2) +
    "–" +
    unknown[2].toFixed(2) +
    ", N " +
    unknown[1].toFixed(2) +
    "–" +
    unknown[3].toFixed(2) +
    " m. Illustrative façade and vegetation. Poly Haven CC0 materials.";
  let loading = false,
    styleToken = 0;
  async function styleScene() {
    const token = ++styleToken;
    loading = true;
    el("generate").disabled = true;
    const status = el("styleStatus");
    status.hidden = false;
    status.textContent = "Loading scene materials…";
    const tier = el("tier").value,
      time = lights[el("sun").value];
    const lighting = {
      instant: "2026-06-21T" + time + ":00-06:00",
      timezone: benchmark.lighting.timezone,
    };
    try {
      const info = await art.setAppearance(tier, {
        lighting,
        trees: obs.trees,
      });
      if (token !== styleToken) return;
      settings = { tier, lighting };
      loading = false;
      el("generate").disabled = false;
      status.hidden = !info.assetWarnings.length;
      status.textContent = info.assetWarnings.length
        ? "Some material maps are unavailable. Using fallback materials."
        : "";
      refresh();
    } catch (error) {
      if (token !== styleToken) return;
      loading = false;
      settings = null;
      el("generate").disabled = true;
      status.hidden = false;
      status.textContent =
        "Scene materials could not initialize. Geometry editing is available. Reload this page to retry materials. " +
        error.message;
    }
  }
  el("tier").onchange = el("sun").onchange = () =>
    styleScene().catch((e) => speak(e.message));
  const ready = styleScene();
  return {
    ready,
    get canRender() {
      return Boolean(settings) && !loading;
    },
    exitWalk,
    revision: () => revision(entry, state()),
    hash: () => contentHash(revision(entry, state())),
    siteHash: entry.siteHash,
    async receipt(rgb, camera, durationMs) {
      const appearance = art.appearanceInfo();
      const image = imageBytes(rgb);
      const request = {
        schema: 1,
        siteHash: entry.siteHash,
        camera: {
          id: "editor-preview",
          eye: camera.eye,
          target: camera.target,
          up: camera.up,
          fovY: camera.fov,
          near: camera.near,
          far: camera.far,
        },
        viewport: [480, Math.round((480 * camera.height_px) / camera.width_px)],
        lighting: structuredClone(settings.lighting),
        quality: settings.tier,
        rendererVersion: appearance.version,
        revisionHash: await contentHash(revision(entry, state())),
      };
      const sha256 = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", image)),
        (v) => v.toString(16).padStart(2, "0"),
      ).join("");
      return {
        request,
        passes: [{ kind: "rgb", path: "view.jpg", sha256 }],
        durationMs,
        warnings: [
          "Mesh-only reference with canonical proposals and approved Poly Haven CC0 materials. Source point clouds and captured splats excluded. Synthetic vegetation; species unknown. The separately shown image filter is a local mock.",
          ...appearance.assetWarnings,
        ],
      };
    },
    prepare: (commands) =>
      maintainAccess(entry.site, state().objects, commands),
    async pointLayer() {
      if (!pointLayer)
        pointLayer = registeredLayer().catch((error) => {
          pointLayer = null;
          throw error;
        });
      return pointLayer;
    },
    pointsReceipt: () => pointReceipt,
    registration: obs.registration,
    get position() {
      return position;
    },
    get settings() {
      return settings;
    },
    get walking() {
      return walking;
    },
    get observations() {
      return obs;
    },
  };
}
