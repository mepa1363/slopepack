import * as THREE from "three";
import type { Pack, Point, Terrain } from "./pack";
import { relativeHeightAt } from "./probe";

/** Local (x east, y north, h relative height) -> three.js (x east, y up, z south). */
export const toThree = (x: number, y: number, h: number): THREE.Vector3 => new THREE.Vector3(x, h, -y);

export interface Built {
  scene: THREE.Scene;
  terrain: THREE.Mesh;
  groups: { terrain: THREE.Object3D; contours: THREE.Object3D; flow: THREE.Object3D; outlines: THREE.Object3D; spots: THREE.Object3D };
  center: THREE.Vector3;
  radius: number;
  marker: THREE.Mesh;
}

export function slopeColor(slopePct: number): [number, number, number] {
  if (!Number.isFinite(slopePct)) return [0.62, 0.62, 0.6];
  const t = Math.min(1, slopePct / 40);
  // green (flat) -> yellow -> red (steep)
  return t < 0.5 ? [0.35 + 1.2 * t, 0.65, 0.3] : [0.95, 0.65 - 1.1 * (t - 0.5), 0.25];
}

export function buildTerrain(t: Terrain): THREE.Mesh {
  const n = t.width * t.height;
  const pos = new Float32Array(n * 3);
  const col = new Float32Array(n * 3);
  for (let r = 0; r < t.height; r++) {
    for (let c = 0; c < t.width; c++) {
      const i = r * t.width + c;
      const z = t.z[i];
      pos[i * 3] = t.x0 + c * t.cell;
      pos[i * 3 + 1] = Number.isFinite(z) ? z : 0;
      pos[i * 3 + 2] = -(t.y0 - r * t.cell);
      let [cr, cg, cb] = slopeColor(t.slope[i]);
      if (t.deriveStatus[i] === 2) {
        // inferred: wash out toward grey so it cannot be read as measured terrain
        const g = (cr + cg + cb) / 3;
        [cr, cg, cb] = [0.5 * cr + 0.5 * g, 0.5 * cg + 0.5 * g, 0.5 * cb + 0.5 * g + 0.08];
      }
      col.set([cr, cg, cb], i * 3);
    }
  }
  const ok = (k: number): boolean => Number.isFinite(t.z[k]!) && t.status[k]! > 0;
  let quads = 0;
  for (let r = 0; r < t.height - 1; r++)
    for (let c = 0; c < t.width - 1; c++) {
      const a = r * t.width + c;
      if (ok(a) && ok(a + 1) && ok(a + t.width) && ok(a + t.width + 1)) quads++;
    }
  const idx = new Uint32Array(quads * 6);
  let o = 0;
  for (let r = 0; r < t.height - 1; r++)
    for (let c = 0; c < t.width - 1; c++) {
      const a = r * t.width + c, b = a + 1, d = a + t.width, e = d + 1;
      if (ok(a) && ok(b) && ok(d) && ok(e)) idx.set([a, d, b, b, d, e], (o += 6) - 6);
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  g.computeVertexNormals();
  g.computeBoundingSphere();
  return new THREE.Mesh(g, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
}

/** Height of the displayed ground triangle, excluding quads touching inferred or missing cells. */
export function measuredMeshHeightAt(t: Terrain, east: number, north: number): number {
  const col = (east - t.x0) / t.cell;
  const row = (t.y0 - north) / t.cell;
  const c = Math.floor(col), r = Math.floor(row);
  if (c < 0 || r < 0 || c + 1 >= t.width || r + 1 >= t.height) return NaN;
  const a = r * t.width + c, b = a + 1, d = a + t.width, e = d + 1;
  if (t.status[a] !== 1 || t.status[b] !== 1 || t.status[d] !== 1 || t.status[e] !== 1 ||
      !Number.isFinite(t.z[a]) || !Number.isFinite(t.z[b]) ||
      !Number.isFinite(t.z[d]) || !Number.isFinite(t.z[e])) return NaN;
  const u = col - c, v = row - r;
  // Same b-d diagonal as buildTerrain's [a,d,b] and [b,d,e] faces.
  return u + v <= 1
    ? t.z[a]! + u * (t.z[b]! - t.z[a]!) + v * (t.z[d]! - t.z[a]!)
    : t.z[e]! + (1 - u) * (t.z[d]! - t.z[e]!) + (1 - v) * (t.z[b]! - t.z[e]!);
}

function lines(pairs: number[], color: THREE.ColorRepresentation, dashed = false): THREE.LineSegments {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pairs, 3));
  const m = dashed
    ? new THREE.LineDashedMaterial({ color, dashSize: 0.6, gapSize: 0.4 })
    : new THREE.LineBasicMaterial({ color });
  const l = new THREE.LineSegments(g, m);
  if (dashed) l.computeLineDistances();
  return l;
}

function contourGroup(pack: Pack): THREE.Group {
  const grp = new THREE.Group();
  const buckets = new Map<string, number[]>();
  for (const c of pack.layers.contours) {
    const key = `${c.status}|${c.index}`;
    const arr = buckets.get(key) ?? [];
    for (let i = 0; i + 1 < c.line.length; i++) {
      const [x1, y1] = c.line[i] as Point;
      const [x2, y2] = c.line[i + 1] as Point;
      const h = c.elev - pack.origin.h + 0.05; // lift a little so lines sit on the surface
      arr.push(x1, h, -y1, x2, h, -y2);
    }
    buckets.set(key, arr);
  }
  const style: Record<string, [number, boolean]> = {
    "measured|true": [0x4a2c0a, false],
    "measured|false": [0x8a6a3c, false],
    "inferred|true": [0x555555, true],
    "inferred|false": [0x777777, true],
  };
  for (const [key, arr] of buckets) {
    const [color, dashed] = style[key] as [number, boolean];
    grp.add(lines(arr, color, dashed));
  }
  return grp;
}

function ring(r: Point[], height: (x: number, y: number) => number): number[] {
  const out: number[] = [];
  for (let i = 0; i < r.length - 1; i++) {
    const [x1, y1] = r[i]!, [x2, y2] = r[i + 1]!;
    // sample along the edge so the line follows the ground instead of floating above it
    const n = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 1.0));
    for (let k = 0; k < n; k++) {
      const f0 = k / n, f1 = (k + 1) / n;
      const ax = x1 + (x2 - x1) * f0, ay = y1 + (y2 - y1) * f0, bx = x1 + (x2 - x1) * f1, by = y1 + (y2 - y1) * f1;
      out.push(ax, height(ax, ay), -ay, bx, height(bx, by), -by);
    }
  }
  return out;
}

function outlineGroup(pack: Pack, t: Terrain): THREE.Group {
  const grp = new THREE.Group();
  let top = -Infinity;
  for (let i = 0; i < t.z.length; i++) if (Number.isFinite(t.z[i]!) && t.z[i]! > top) top = t.z[i]!;
  const height = (x: number, y: number): number => {
    const h = relativeHeightAt(t, x, y);
    return (Number.isFinite(h) ? h : top) + 0.15;
  };
  const parcel: number[] = [];
  for (const poly of pack.layers.parcel.polygons) for (const r of poly) parcel.push(...ring(r, height));
  grp.add(lines(parcel, 0x1f5fbf));
  const houses: number[] = [];
  for (const f of pack.layers.footprints) for (const poly of f.polygons) for (const r of poly) houses.push(...ring(r, height));
  grp.add(lines(houses, 0xb02a2a));
  return grp;
}

function flowGroup(t: Terrain, stride = 2): THREE.LineSegments {
  const pairs: number[] = [];
  const cols: number[] = [];
  let maxAcc = 1;
  for (const a of t.flowAcc) if (Number.isFinite(a) && a > maxAcc) maxAcc = a;
  const len = 0.8 * stride * t.cell * 0.5;
  for (let r = 0; r < t.height; r += stride) {
    for (let c = 0; c < t.width; c += stride) {
      const i = r * t.width + c;
      const az = t.flowDir[i];
      if (!Number.isFinite(az) || az < 0 || !Number.isFinite(t.z[i])) continue;
      const x = t.x0 + c * t.cell, y = t.y0 - r * t.cell, h = t.z[i] + 0.15;
      const dx = Math.sin((az * Math.PI) / 180), dy = Math.cos((az * Math.PI) / 180);
      const x2 = x + dx * len, y2 = y + dy * len;
      const head = (ang: number) => [x2, h, -y2, x2 - len * 0.35 * (dx * Math.cos(ang) - dy * Math.sin(ang)), h, -(y2 - len * 0.35 * (dx * Math.sin(ang) + dy * Math.cos(ang)))];
      pairs.push(x, h, -y, x2, h, -y2, ...head(0.5), ...head(-0.5));
      const acc = Number.isFinite(t.flowAcc[i]) ? t.flowAcc[i]! : 1;
      const k = Math.min(1, Math.log10(1 + acc) / Math.log10(1 + maxAcc)); // log scale
      const rgb = [0.75 - 0.6 * k, 0.8 - 0.4 * k, 0.9];
      for (let v = 0; v < 6; v++) cols.push(...rgb);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pairs, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(cols, 3));
  return new THREE.LineSegments(g, new THREE.LineBasicMaterial({ vertexColors: true }));
}

function spotGroup(pack: Pack): THREE.Points {
  const pts: number[] = [];
  for (const s of pack.layers.spots) pts.push(s.x, s.h - pack.origin.h + 0.2, -s.y);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  return new THREE.Points(g, new THREE.PointsMaterial({ color: 0x111111, size: 7, sizeAttenuation: false }));
}

export function buildScene(pack: Pack, t: Terrain): Built {
  const scene = new THREE.Scene();
  const terrain = buildTerrain(t);
  const contours = contourGroup(pack);
  const flow = flowGroup(t);
  const outlines = outlineGroup(pack, t);
  const spots = spotGroup(pack);
  scene.add(terrain, contours, flow, outlines, spots);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x555560, 1.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(-60, 100, -40);
  scene.add(sun);
  const box = new THREE.Box3().setFromObject(terrain);
  const center = box.getCenter(new THREE.Vector3());
  const radius = box.getBoundingSphere(new THREE.Sphere()).radius;
  const marker = new THREE.Mesh(new THREE.SphereGeometry(0.4, 12, 8), new THREE.MeshBasicMaterial({ color: 0xff2d55 }));
  marker.visible = false;
  scene.add(marker);
  return { scene, terrain, groups: { terrain, contours, flow, outlines, spots }, center, radius, marker };
}

const OPTION_COLOUR: Record<string, number> = { A: 0xe07b00, B: 0x00897b, C: 0x7e57c2 };

function ringsToShape(rings: Point[][]): THREE.Shape {
  const [outer, ...holes] = rings as [Point[], ...Point[][]];
  const shape = new THREE.Shape(outer.map(([x, y]) => new THREE.Vector2(x, y)));
  for (const h of holes) shape.holes.push(new THREE.Path(h.map(([x, y]) => new THREE.Vector2(x, y))));
  return shape;
}

/** One group per option: terrace plates at their design level, their outlines, and the walls as
 *  ribbons (top = the higher design side, height = the sampled wall height). Hidden by default. */
export function buildOptionGroups(
  pack: Pack,
  designAt: (option: string, x: number, y: number) => number,
): Map<string, THREE.Group> {
  const out = new Map<string, THREE.Group>();
  const permit = new Map<string, boolean | null>();
  for (const oc of pack.checks?.options ?? []) for (const w of oc.walls) permit.set(`${oc.option}:${w.id}`, w.permit);
  for (const o of pack.options ?? []) {
    const grp = new THREE.Group();
    const colour = OPTION_COLOUR[o.option] ?? 0xe07b00;
    for (const t of o.terraces) {
      const y = t.level_m - pack.origin.h;
      for (const rings of t.polygons) {
        const geo = new THREE.ShapeGeometry(ringsToShape(rings));
        // ShapeGeometry lies in x/y; stand it flat: three x = x, three z = -y, height = level
        geo.rotateX(-Math.PI / 2); // (x, y, 0) -> (x, 0, -y)
        geo.translate(0, y, 0);
        grp.add(
          new THREE.Mesh(
            geo,
            new THREE.MeshBasicMaterial({
              color: colour, transparent: true, opacity: 0.45, side: THREE.DoubleSide,
              polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
            }),
          ),
        );
        const edge: number[] = [];
        for (const r of rings)
          for (let i = 0; i < r.length - 1; i++)
            edge.push(r[i]![0], y + 0.02, -r[i]![1], r[i + 1]![0], y + 0.02, -r[i + 1]![1]);
        grp.add(lines(edge, colour));
      }
    }
    for (const w of o.walls) {
      const cum = [0];
      for (let i = 1; i < w.coords.length; i++)
        cum.push(cum[i - 1]! + Math.hypot(w.coords[i]![0] - w.coords[i - 1]![0], w.coords[i]![1] - w.coords[i - 1]![1]));
      const at = (s: number): [number, number, number, number] => {
        let i = 1;
        while (i < cum.length - 1 && cum[i]! < s) i++;
        const f = Math.min(1, Math.max(0, (s - cum[i - 1]!) / Math.max(cum[i]! - cum[i - 1]!, 1e-9)));
        const [x0, y0] = w.coords[i - 1]!;
        const [x1, y1] = w.coords[i]!;
        const dx = x1 - x0, dy = y1 - y0, n = Math.hypot(dx, dy) || 1;
        return [x0 + dx * f, y0 + dy * f, -dy / n, dx / n];
      };
      const verts: number[] = [];
      const idx: number[] = [];
      let k = 0;
      for (const [s, h] of w.samples) {
        if (h === null) continue;
        const [x, y, nx, ny] = at(s);
        const top = Math.max(designAt(o.option, x + 0.3 * nx, y + 0.3 * ny), designAt(o.option, x - 0.3 * nx, y - 0.3 * ny));
        if (!Number.isFinite(top)) continue;
        verts.push(x, top - pack.origin.h, -y, x, top - pack.origin.h - h, -y);
        if (k > 0) idx.push(2 * k - 2, 2 * k - 1, 2 * k, 2 * k - 1, 2 * k + 1, 2 * k);
        k++;
      }
      if (k < 2) continue;
      const p = permit.get(`${o.option}:${w.id}`);
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
      g.setIndex(idx);
      const col = p === true ? 0xd32f2f : p === false ? 0x78909c : 0xffa000; // permit, no, cannot tell
      grp.add(new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: col, side: THREE.DoubleSide })));
    }
    grp.visible = false;
    out.set(o.option, grp);
  }
  return out;
}
