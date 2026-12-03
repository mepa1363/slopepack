// Build-time thumbnails (plan M4-01): drawn from the starting sizes, not from the 3D builders (only the deck
// builder exists so far; switching to the builders is a follow-up). an isometric outline of each object at its starting size, as SVG
// path data in a 48 x 48 box. Pure and deterministic: `npm run gen:thumbs` writes thumbs.generated.ts
// from this, and a test fails when the committed file is out of date.
import { FENCE_DEFAULT_LENGTH_M, OBJECT_DEFAULTS } from "./defaults.ts";
import type { ObjectKind } from "./kinds.ts";

type P3 = [number, number, number];
const COS = Math.cos(Math.PI / 6), SIN = 0.5;
const iso = ([x, y, z]: P3): [number, number] => [(x - y) * COS, (x + y) * SIN - z];

function boxEdges(l: number, w: number, h: number): [P3, P3][] {
  const c = (x: number, y: number, z: number): P3 => [x * l, y * w, z * h];
  const e: [P3, P3][] = [];
  for (const z of [0, 1]) e.push([c(0, 0, z), c(1, 0, z)], [c(1, 0, z), c(1, 1, z)], [c(1, 1, z), c(0, 1, z)], [c(0, 1, z), c(0, 0, z)]);
  for (const [x, y] of [[0, 0], [1, 0], [1, 1], [0, 1]]) e.push([c(x, y, 0), c(x, y, 1)]);
  return e;
}
function cylinderEdges(d: number, h: number): [P3, P3][] {
  const n = 16, ring = (z: number): P3[] => Array.from({ length: n }, (_, i): P3 => [d / 2 + (d / 2) * Math.cos((2 * Math.PI * i) / n), d / 2 + (d / 2) * Math.sin((2 * Math.PI * i) / n), z]);
  const a = ring(0), b = ring(h), e: [P3, P3][] = [];
  for (let i = 0; i < n; i++) e.push([a[i], a[(i + 1) % n]], [b[i], b[(i + 1) % n]]);
  e.push([a[0], b[0]], [a[n / 2], b[n / 2]], [a[n / 4], b[n / 4]], [a[(3 * n) / 4], b[(3 * n) / 4]]);
  return e;
}
function fenceEdges(h: number): [P3, P3][] {
  const len = FENCE_DEFAULT_LENGTH_M, e: [P3, P3][] = [];
  for (const x of [0, 1, 2, 3].map(i => (i * len) / 3)) e.push([[x, 0, 0], [x, 0, h]]);
  e.push([[0, 0, h * 0.3], [len, 0, h * 0.3]], [[0, 0, h * 0.8], [len, 0, h * 0.8]]);
  return e;
}

/** Visual heights (m) for the outline, drawing only. A deck shows its default top; flat kinds a thin slab. */
const SLAB_M = 0.12;
function edgesFor(kind: ObjectKind): [P3, P3][] {
  const p = OBJECT_DEFAULTS[kind];
  if (kind === "fence") return fenceEdges(p.height_m as number);
  if (kind === "fire_pit") return cylinderEdges(p.diameter_m as number, 0.35);
  const l = p.length_m as number, w = p.width_m as number;
  const h = kind === "deck" ? (p.top_m_above_ground as number) : (p.height_m as number | undefined) ?? SLAB_M;
  return boxEdges(l, w, kind === "planting" ? 0.3 : h);
}

export function thumbPath(kind: ObjectKind): string {
  const segs = edgesFor(kind).map(([a, b]) => [iso(a), iso(b)] as const);
  const xs = segs.flatMap(([a, b]) => [a[0], b[0]]), ys = segs.flatMap(([a, b]) => [a[1], b[1]]);
  const minX = Math.min(...xs), minY = Math.min(...ys);
  const span = Math.max(Math.max(...xs) - minX, Math.max(...ys) - minY);
  const k = 40 / span, ox = (48 - (Math.max(...xs) - minX) * k) / 2, oy = (48 - (Math.max(...ys) - minY) * k) / 2;
  const f = (v: number): string => (Math.round(v * 10) / 10).toString();
  return segs.map(([a, b]) => `M${f(ox + (a[0] - minX) * k)} ${f(oy + (a[1] - minY) * k)}L${f(ox + (b[0] - minX) * k)} ${f(oy + (b[1] - minY) * k)}`).join("");
}

export const THUMB_KINDS: ObjectKind[] = ["deck", "pergola", "fire_pit", "planting", "fence", "planter", "bench", "shed_pad", "play_area"];
export const thumbPaths = (): Record<string, string> => Object.fromEntries(THUMB_KINDS.map(k => [k, thumbPath(k)]));
