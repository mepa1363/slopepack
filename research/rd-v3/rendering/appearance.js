import * as THREE from "three";
import { vegetation } from "./foliage.js";
import { solarPosition } from "../solar.mjs";
import benchmark from "../benchmark.json";
import observations from "../reconstruction/observations.json";
import manifest from "./assets/sources.json";
import materialSpecs from "./assets/materials.json";

const assetUrls = import.meta.glob("./assets/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
});
const materials = Object.fromEntries(materialSpecs.map((s) => [s.id, s]));
const switches = {
  shadows: true,
  ground: true,
  facade: true,
  materialScale: true,
  ao: true,
  tone: true,
  foliage: true,
  weather: "dry",
};

function facadeAtlas() {
  // Deliberately fictional facade for the synthetic control block. Its
  // windows are pixels; picking continues to resolve the same six box faces.
  const c = document.createElement("canvas");
  c.width = 768;
  c.height = 512;
  const g = c.getContext("2d");
  g.fillStyle = "#d4c8b4";
  g.fillRect(0, 0, 768, 512);
  for (let y = 7; y < 512; y += 15) {
    g.fillStyle = "#b9afa1";
    g.fillRect(0, y, 768, 2);
    g.fillStyle = "#f0e6cc";
    g.fillRect(0, y + 2, 768, 1);
  }
  g.fillStyle = "#bbb3a4";
  g.fillRect(0, 480, 768, 32);
  for (const x of [76, 312, 548]) {
    const top = 126,
      w = 143,
      h = 155;
    g.fillStyle = "#b1a696";
    g.fillRect(x - 9, top - 7, w + 20, h + 24);
    g.fillStyle = "#f4efe4";
    g.fillRect(x - 6, top - 6, w + 12, h + 12);
    const sky = g.createLinearGradient(0, top, 0, top + h);
    sky.addColorStop(0, "#34484e");
    sky.addColorStop(0.53, "#738489");
    sky.addColorStop(0.54, "#596660");
    sky.addColorStop(1, "#36453e");
    g.fillStyle = sky;
    g.fillRect(x, top, w, h);
    g.fillStyle = "#e4e5dc";
    g.fillRect(x + w * 0.5 - 2, top, 4, h);
    g.fillRect(x, top + 42, w, 4);
    g.fillStyle = "#e7ddc6";
    g.fillRect(x - 11, top + h + 5, w + 22, 8);
  }
  g.fillStyle = "#4b5354";
  g.fillRect(0, 0, 768, 12);
  const texture = new THREE.CanvasTexture(c);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function skyTexture() {
  const c = document.createElement("canvas");
  c.width = 32;
  c.height = 256;
  const ctx = c.getContext("2d");
  const grad = ctx.createLinearGradient(0, 0, 0, 256);
  for (const [stop, color] of [
    [0, "#6988a1"],
    [0.39, "#a9c3cc"],
    [0.49, "#dfe5dc"],
    [0.51, "#d1cfc0"],
    [1, "#d1cfc0"],
  ])
    grad.addColorStop(stop, color);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 32, 256);
  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace;
  map.mapping = THREE.EquirectangularReflectionMapping;
  return map;
}

function disposeMaterial(mesh) {
  for (const mat of [mesh.material].flat()) mat.dispose();
}
function replaceMaterial(mesh, material) {
  disposeMaterial(mesh);
  mesh.material = material;
}
function planarUV(geometry) {
  const pos = geometry.attributes.position,
    uv = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    uv[i * 2] = pos.getX(i);
    uv[i * 2 + 1] = -pos.getZ(i);
  }
  geometry.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
}

export async function createAppearance({
  site,
  renderer,
  scene,
  terrain,
  home,
  extras,
  proposals,
  sun,
}) {
  const frozen = benchmark.sites[site.site];
  if (!frozen || frozen.site.id !== site.id)
    throw Error("This material study requires a matching synthetic fixture.");
  const maps = new Map(),
    failures = [];
  const textureLoader = new THREE.TextureLoader();
  await Promise.all(
    manifest.map(async (asset) => {
      try {
        const map = await textureLoader.loadAsync(
          assetUrls["./assets/" + asset.path],
        );
        map.wrapS = map.wrapT = THREE.RepeatWrapping;
        map.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
        map.colorSpace = asset.id.endsWith("/Diffuse")
          ? THREE.SRGBColorSpace
          : THREE.NoColorSpace;
        maps.set(asset.id, map);
      } catch {
        failures.push(asset.id + " unavailable; base material fallback");
      }
    }),
  );
  const wallFace = facadeAtlas(),
    sky = skyTexture(),
    layer = new THREE.Group();
  const evidence = observations.sites[site.site];
  if (evidence.siteHash !== frozen.siteHash)
    throw Error("Vegetation source mismatch.");
  layer.name = "v3-appearance";
  scene.add(layer);
  const [a, b] = frozen.site.contextWall.line,
    h = frozen.site.contextWall.heightM;
  const wallLength = Math.hypot(b[0] - a[0], b[1] - a[1]);
  // Extrude the low study wall along the slope. Top and foot track the same plane.
  const wallGeo = new THREE.BoxGeometry(wallLength, h, 0.2);
  const wp = wallGeo.attributes.position;
  for (let i = 0; i < wp.count; i++)
    wp.setY(i, wp.getY(i) + wp.getX(i) * site.slope);
  wallGeo.computeVertexNormals();
  const center = (a[0] + b[0]) / 2;
  const wall = new THREE.Mesh(
    wallGeo,
    new THREE.MeshStandardMaterial({ color: 0x9b9688, roughness: 0.9 }),
  );
  wall.name = frozen.site.contextWall.id;
  wall.position.set(center, center * site.slope + h / 2, -(a[1] + b[1]) / 2);
  wall.castShadow = wall.receiveShadow = true;
  layer.add(wall);
  let plants = vegetation(evidence.trees, site.slope),
    treeKey = JSON.stringify(evidence.trees);
  layer.add(plants);
  planarUV(terrain.geometry);
  let current;
  function mapped(name, enabled = true) {
    const spec = materials[name],
      { quality, options } = current;
    const textured = quality !== "L1" && enabled && maps.has(name + "/Diffuse");
    const detailed = textured && quality === "L3";
    const params = {
      color: textured ? 0xffffff : spec.baseColor,
      side: THREE.DoubleSide,
      roughness: options.weather === "wet" ? 0.35 : spec.roughness,
      metalness: 0,
    };
    if (textured) params.map = maps.get(name + "/Diffuse");
    if (detailed) {
      params.normalMap = maps.get(name + "/nor_gl") ?? null;
      params.normalScale = new THREE.Vector2(0.6, 0.6);
      params.roughnessMap = maps.get(name + "/arm") ?? null;
      if (options.ao) params.aoMap = params.roughnessMap;
    }
    return new THREE.MeshStandardMaterial(params);
  }
  function styleProposals() {
    if (!current) return;
    for (const group of proposals.children) {
      const kind = group.userData.kind;
      const chosen =
        {
          cedar: "wood_floor_deck",
          stone: "rectangular_paving",
          gravel: "gravel_floor",
        }[group.userData.material] ?? "rectangular_paving";
      for (const node of group.children) {
        if (!node.isMesh) {
          node.visible = current.quality === "L1";
          continue;
        }
        node.castShadow = node.receiveShadow = true;
        if (node.geometry.type === "ShapeGeometry") {
          planarUV(node.geometry);
          replaceMaterial(node, mapped(chosen));
        } else {
          replaceMaterial(
            node,
            new THREE.MeshStandardMaterial({
              color: kind === "furniture" ? 0xa37a57 : 0x987352,
              roughness: 0.79,
            }),
          );
        }
      }
    }
  }
  function configure(quality, overrides) {
    if (!["L1", "L2", "L3"].includes(quality))
      throw Error("Unknown interactive quality tier.");
    const options = { ...switches, ...overrides };
    const lighting = options.lighting ?? benchmark.lighting;
    const [lon, lat] = frozen.site.frame.origin_wgs84;
    const solar = solarPosition(lighting.instant, lat, lon);
    const active = quality !== "L1";
    current = { quality, options, lighting, solar };
    for (const asset of manifest) {
      const map = maps.get(asset.id);
      if (map)
        map.repeat.set(
          ...materials[asset.id.split("/")[0]].repeatM.map(
            (m) => 1 / (options.materialScale ? m : 8),
          ),
        );
    }
    const trees = options.trees ?? evidence.trees,
      key = JSON.stringify(trees);
    if (key !== treeKey) {
      layer.remove(plants);
      const disposed = new Set();
      plants.traverse((n) => {
        n.geometry?.dispose();
        if (n.material && !disposed.has(n.material)) {
          n.material.map?.dispose();
          n.material.dispose();
          disposed.add(n.material);
        }
        if (n.isInstancedMesh) n.dispose();
      });
      treeKey = key;
      plants = vegetation(trees, site.slope);
      layer.add(plants);
    }
    plants.visible = Boolean(options.foliage);
    extras.visible = !active;
    terrain.receiveShadow = true;
    home.castShadow = home.receiveShadow = true;
    replaceMaterial(terrain, mapped("grass_ground", options.ground));
    const sides = new THREE.MeshStandardMaterial({
      color: 0xe2dbca,
      roughness: 0.9,
    });
    if (active && options.facade) {
      sides.color.set(0xffffff);
      sides.map = wallFace;
    }
    const roof = new THREE.MeshStandardMaterial({
      color: active ? 0x666c69 : 0xdadbd0,
      roughness: 0.94,
    });
    replaceMaterial(home, [sides, sides, roof, roof, sides, sides]);
    styleProposals();
    scene.background = active ? sky : new THREE.Color(0xeceee5);
    const hemi = scene.children.find((c) => c.isHemisphereLight);
    hemi.color.set(0xe3f0ff);
    hemi.groundColor.set(0xa39878);
    hemi.intensity = active ? 1.55 : 2.2;
    const [e, n, u] = solar.enu;
    sun.position.set(e * 32, u * 32, -n * 32);
    sun.color.set(0xffebc9);
    sun.intensity =
      solar.elevationDeg > 0 ? (options.weather === "wet" ? 0.85 : 2.65) : 0;
    renderer.toneMapping =
      active && options.tone
        ? THREE.ACESFilmicToneMapping
        : THREE.NoToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.shadowMap.enabled = active && options.shadows;
    sun.castShadow = renderer.shadowMap.enabled;
    Object.assign(sun.shadow.camera, {
      left: -16,
      right: 16,
      top: 16,
      bottom: -16,
      near: 0.1,
      far: 70,
    });
    sun.shadow.camera.updateProjectionMatrix();
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.normalBias = 0.013;
    sun.shadow.bias = -0.00012;
    sun.shadow.needsUpdate = true;
    scene.updateMatrixWorld(true);
  }
  return {
    configure,
    styleProposals,
    layer,
    info: () => ({
      ...current,
      version: "slopepack-appearance-v1/three-r" + THREE.REVISION,
      backend: "WebGL2",
      assetWarnings: [...failures],
      treeSource: "WS2 synthetic returns, unreviewed; species unknown",
      facadeSource:
        "original fictional window and siding atlas; no verified openings",
    }),
  };
}
