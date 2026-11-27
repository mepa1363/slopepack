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

function slopeColor(slopePct: number): [number, number, number] {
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
