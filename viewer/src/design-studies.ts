import * as THREE from "three";
import type { Pack, Point, Terrain } from "./pack";
import { measuredMeshHeightAt, toThree } from "./scene";
import { mountDeckSketch } from "./deck-sketch";

type GardenMark = [number, number, number, number];
type Study = "existing" | "deck" | "garden" | "sketch";

interface StudyData {
  scan: string;
  deck: { corners: [Point, Point, Point, Point]; height: number; fromMap?: boolean };
  garden: {
    path: GardenMark[];
    gravel: GardenMark;
    rocks: GardenMark[];
    shrubs: GardenMark[];
    grasses: GardenMark[];
    accents: GardenMark[];
  };
}

const material = (color: number) => new THREE.MeshLambertMaterial({ color });
const wood = [0x7f4b2d, 0xa16b43, 0xa8764e, 0xb18356, 0x98643e].map(material);
const stone = material(0x818779);
const gravel = material(0xbdb5a4);
const shrub = material(0x4b6645);
const grass = material(0x8b9660);
const evergreen = material(0x344f42);
const bark = material(0x664838);
const panel = new THREE.DodecahedronGeometry(1, 0);
const canopy = new THREE.IcosahedronGeometry(1, 1);
const blade = new THREE.ConeGeometry(1, 2, 6);
const box = new THREE.BoxGeometry();
const trunk = new THREE.CylinderGeometry(1, 1, 1, 7);
const shapeVertex = (p: Point, h: number): number[] => [p[0], h, -p[1]];

function quadCorners(p: Point[], height: number): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(
    p.flatMap(vertex => shapeVertex(vertex, height)), 3
  ));
  geometry.setIndex([0, 1, 2, 0, 2, 3]);
  geometry.computeVertexNormals();
  return geometry;
}

function deckGeometry(data: StudyData["deck"]): THREE.Group {
  const group = new THREE.Group();
  const [sw, se, ne, nw] = data.corners;
  const mix = (a: Point, b: Point, t: number): Point => [
    a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t,
  ];
  for (const m of wood) m.side = THREE.DoubleSide;
  group.add(new THREE.Mesh(quadCorners(data.corners, data.height - 0.035), wood[0]));
  for (let i = 0; i < 30; i++) {
    const a = i / 30, b = (i + 0.89) / 30;
    group.add(new THREE.Mesh(quadCorners([
      mix(sw, nw, a), mix(se, ne, a), mix(se, ne, b), mix(sw, nw, b),
    ], data.height), wood[1 + (i * 7 % 4)]));
  }
  // An illustrative datum board gives the level deck a readable edge in perspective.
  for (let i = 0; i < data.corners.length; i++) {
    const a = data.corners[i]!, b = data.corners[(i + 1) % data.corners.length]!;
    const edge = new THREE.Mesh(box, wood[0]);
    edge.position.copy(toThree((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, data.height - 0.13));
    edge.scale.set(Math.hypot(b[0] - a[0], b[1] - a[1]), 0.26, 0.055);
    edge.rotation.y = Math.atan2(b[1] - a[1], b[0] - a[0]);
    group.add(edge);
  }
  return group;
}

function gardenGeometry(data: StudyData["garden"], terrain: Terrain): THREE.Group {
  const group = new THREE.Group();
  function add(mark: GardenMark, geo: THREE.BufferGeometry, mat: THREE.Material, vertical: number, lift: number, stretch = 1) {
    const [e, n, size, angle] = mark;
    const h = measuredMeshHeightAt(terrain, e, n);
    if (!Number.isFinite(h)) return;
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.copy(toThree(e, n, h + lift));
    mesh.scale.set(size, vertical, size * stretch);
    mesh.rotation.y = THREE.MathUtils.degToRad(angle);
    group.add(mesh);
  }
  const [e, n, size, angle] = data.gravel;
  const s = Math.sin(THREE.MathUtils.degToRad(angle)), c = Math.cos(THREE.MathUtils.degToRad(angle));
  const positions: number[] = [], indices: number[] = [];
  const sectors = 64, rings = 20;
  const append = (x: number, y: number) => {
    const h = measuredMeshHeightAt(terrain, x, y);
    positions.push(x, h + 0.055, -y);
  };
  append(e, n);
  for (let ring = 1; ring <= rings; ring++) {
    for (let i = 0; i < sectors; i++) {
      const t = i / sectors * Math.PI * 2;
      const u = Math.cos(t) * size * ring / rings;
      const v = Math.sin(t) * size * 0.68 * ring / rings;
      append(e + u * c - v * s, n + u * s + v * c);
    }
  }
  const addFace = (a: number, b: number, c: number): void => {
    if ([a, b, c].every(i => Number.isFinite(positions[i * 3 + 1]))) indices.push(a, b, c);
  };
  for (let i = 0; i < sectors; i++) {
    const next = (i + 1) % sectors;
    addFace(0, i + 1, next + 1);
    for (let ring = 1; ring < rings; ring++) {
      const a = 1 + (ring - 1) * sectors;
      const b = a + sectors;
      addFace(a + i, b + i, b + next);
      addFace(a + i, b + next, a + next);
    }
  }
  if (indices.length) {
    const mesh = new THREE.BufferGeometry();
    mesh.setAttribute("position", new THREE.Float32BufferAttribute(positions.map(v => Number.isFinite(v) ? v : 0), 3));
    mesh.setIndex(indices);
    mesh.computeVertexNormals();
    gravel.side = THREE.DoubleSide;
    group.add(new THREE.Mesh(mesh, gravel));
  }
  for (const mark of data.path) add(mark, panel, stone, 0.10, 0.10, 0.72);
  for (const mark of data.rocks) add(mark, panel, stone, mark[2] * 0.8, mark[2] * 0.55, 0.68);
  for (const mark of data.shrubs) add(mark, canopy, shrub, mark[2] * 0.60, mark[2] * 0.44, 0.82);
  for (const mark of data.grasses) add(mark, blade, grass, mark[2] * 0.80, mark[2] * 0.65);
  for (const [e, n, size, angle] of data.accents) {
    add([e, n, size * 0.095, 0], trunk, bark, size * 1.7, size * 0.85);
    for (let tier = 0; tier < 4; tier++) {
      const a = THREE.MathUtils.degToRad(angle + tier * 114);
      add(
        [e + Math.cos(a) * size * (tier ? 0.32 : 0), n + Math.sin(a) * size * 0.32,
          size * (1 - tier * 0.17), angle + tier * 31],
        canopy, evergreen, size * 0.28, size * (0.9 + tier * 0.38), 0.71,
      );
    }
  }
  return group;
}

function contextCloud(encoded: string): THREE.Points {
  const bytes = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  const count = bytes.length / 15;
  const positions = new Float32Array(count * 3), colors = new Float32Array(count * 3);
  const color = new THREE.Color();
  for (let i = 0; i < count; i++) {
    const j = i * 15;
    positions.set([view.getFloat32(j, true), view.getFloat32(j + 4, true), view.getFloat32(j + 8, true)], i * 3);
    color.setRGB(bytes[j + 12]! / 255, bytes[j + 13]! / 255, bytes[j + 14]! / 255, THREE.SRGBColorSpace);
    color.toArray(colors, i * 3);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  return new THREE.Points(geo, new THREE.PointsMaterial({ vertexColors: true, size: 0.062 }));
}

export function mountDesignStudies(
  host: HTMLElement, input: string, scene: THREE.Scene, terrain: Terrain, origin: Pack["origin"],
  render: () => void, switchView: (plan: boolean) => void,
) {
  const data = JSON.parse(input) as StudyData;
  const context = contextCloud(data.scan);
  const container = new THREE.Group();
  const deck = deckGeometry(data.deck);
  const garden = gardenGeometry(data.garden, terrain);
  container.add(context, deck, garden);
  container.visible = false;
  scene.add(container);
  host.innerHTML = `
    <h2>North yard design studies</h2>
    <div class="placement-actions" aria-label="Design">
      <button type="button" data-study="existing">Existing</button>
      <button type="button" data-study="deck">North deck</button>
      <button type="button" data-study="garden">Stone garden</button>
      <button type="button" data-study="sketch">Draw deck</button>
    </div>
    <div class="placement-actions" aria-label="View">
      <button type="button" data-study-view="3d" aria-pressed="true">3D view</button>
      <button type="button" data-study-view="plan" aria-pressed="false">Plan view</button>
    </div>
    <label class="placement-check"><input type="checkbox" data-study-scan checked>Show captured scan</label>
    <div data-study-notes aria-live="polite"></div>
    <div data-study-sketch hidden></div>
  `;
  const scan = host.querySelector<HTMLInputElement>("[data-study-scan]")!;
  const notes = host.querySelector<HTMLElement>("[data-study-notes]")!;
  const sketchPanel = host.querySelector<HTMLElement>("[data-study-sketch]")!;
  const sketch = mountDeckSketch(sketchPanel, terrain, origin, render);
  container.add(sketch.group);
  const copies: Record<Study, string> = {
    existing: "<h3>Existing slope and stone</h3><p>The fence-aligned scan shows the boulders and the north and east fence runs. Blue marks the mapped parcel. Red marks the roof outline.</p>",
    deck: data.deck.fromMap
      ? "<h3>Deck from your map markup</h3><p>The trial footprint follows the red outline approximately. Verify the fence, stone clearance and access on site.</p>"
      : "<h3>Level timber deck</h3><p>The trial platform spans the interpreted boulder zone near the north and east fences.</p><p>Captured points extend through the west side at this illustrative deck level. Check those points and confirm access from the house before choosing a level or detailing support.</p>",
    garden: "<h3>Japanese-inspired stone garden</h3><p>Keep the existing boulders as the focal point. A stepping-stone route leads to a small gravel clearing, with evergreen mounds, grasses and one sculptural evergreen.</p><p>Planting positions are illustrative. Check sunlight and footing along the slope before fixing the route or choosing plants.</p>",
    sketch: "",
  };
  const select = (value: Study) => {
    deck.visible = value === "deck";
    garden.visible = value === "garden";
    sketch.group.visible = value === "sketch";
    sketchPanel.hidden = !sketch.group.visible;
    notes.innerHTML = copies[value];
    for (const item of host.querySelectorAll<HTMLButtonElement>("[data-study]"))
      item.setAttribute("aria-pressed", String(item.dataset.study === value));
    render();
  };
  for (const button of host.querySelectorAll<HTMLButtonElement>("[data-study]")) {
    button.addEventListener("click", () => select(button.dataset.study as Study));
  }
  for (const button of host.querySelectorAll<HTMLButtonElement>("[data-study-view]")) {
    button.addEventListener("click", () => {
      for (const item of host.querySelectorAll("[data-study-view]")) item.setAttribute("aria-pressed", String(item === button));
      switchView(button.dataset.studyView === "plan");
    });
  }
  scan.addEventListener("change", () => {
    context.visible = scan.checked;
    render();
  });
  select("existing");
  function pick(ray: THREE.Raycaster, ground: THREE.Intersection | undefined, plan: boolean): boolean {
    if (!sketch.group.visible) return false;
    let point = ground?.point;
    if (!plan && context.visible) {
      ray.params.Points = { threshold: 0.075 };
      const hit = ray.intersectObject(context).find(candidate => candidate.index !== undefined);
      if (hit?.index !== undefined && (!ground || hit.distance <= ground.distance + 0.05)) {
        point = new THREE.Vector3().fromBufferAttribute(context.geometry.getAttribute("position"), hit.index);
      }
    }
    sketch.pick(point);
    return true;
  }
  return { group: container, pick };
}
