// Plan geometry for the Compare views and the ghost outline (SURF-compare). East is x, north is
// minus y, so a plan reads like a map; positions are metres from the centre of the design.
// Pure: no three.js and no DOM. When the app has terrain, swap `planOrigin` for the pack origin.
import type { Doc } from "../../../doc/document.ts";
import type { Ghost } from "../../../hud/chat-model.ts";
import type { Pose } from "../../../hud/camera-link.ts";

export type Xy = [number, number];
type Geometry = { type: string; coordinates: unknown };
interface Item { id: string; option: string | null; geometry_projected: Geometry }

const itemsOf = (doc: Doc): Item[] => [...doc.features, ...doc.objects, ...doc.stamps, ...doc.plants] as unknown as Item[];

function* points(coordinates: unknown): Generator<Xy> {
  if (Array.isArray(coordinates) && typeof coordinates[0] === "number") yield [coordinates[0], coordinates[1] as number];
  else if (Array.isArray(coordinates)) for (const part of coordinates) yield* points(part);
}

/** The centre of the bounding box of every item (the plan's local origin), or [0, 0] when empty. */
export function planOrigin(doc: Doc): Xy {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const item of itemsOf(doc)) {
    for (const [x, y] of points(item.geometry_projected.coordinates)) {
      x0 = Math.min(x0, x); x1 = Math.max(x1, x);
      y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
  }
  return Number.isFinite(x0) ? [(x0 + x1) / 2, (y0 + y1) / 2] : [0, 0];
}

const local = ([x, y]: Xy, [ox, oy]: Xy): Xy => [x - ox, -(y - oy)];

function ringsOf(item: Item, origin: Xy): Xy[][] {
  const g = item.geometry_projected;
  if (g.type === "Polygon") return (g.coordinates as Xy[][]).map((r) => r.map((p) => local(p, origin)));
  if (g.type === "LineString") return [(g.coordinates as Xy[]).map((p) => local(p, origin))];
  return [];
}

/** Local rings (outlines) of the items in one option. */
export function planRings(doc: Doc, slot: string, origin: Xy): Xy[][] {
  return itemsOf(doc).filter((i) => i.option === slot).flatMap((i) => ringsOf(i, origin));
}

export const ringsToPath = (rings: Xy[][]): string =>
  rings.map((r) => r.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(3)} ${y.toFixed(3)}`).join(" ")).join(" ");

const num = (n: number): string => String(Math.round(n * 1e6) / 1e6);

/** The camera looks straight down: the target is the centre, the height is the half height of the view. */
export function poseToViewBox(pose: Pose, aspect: number): string {
  const h = pose.position[1] - pose.target[1];
  const w = h * aspect;
  return [pose.target[0] - w, pose.target[2] - h, 2 * w, 2 * h].map(num).join(" ");
}

export const panBy = (pose: Pose, dx: number, dy: number): Pose => ({
  position: [pose.position[0] + dx, pose.position[1], pose.position[2] + dy],
  target: [pose.target[0] + dx, pose.target[1], pose.target[2] + dy],
});

export const zoomBy = (pose: Pose, factor: number): Pose => ({
  position: [pose.position[0], pose.target[1] + (pose.position[1] - pose.target[1]) * factor, pose.position[2]],
  target: [...pose.target],
});

/** Line-segment vertices (x, y, z; three floats each) outlining the items a ghost adds or changes. */
export function ghostSegments(ghost: Ghost, origin: Xy, lift: number, ground?: GroundHeight): Float32Array {
  return outlineSegments(ghost.doc, new Set([...ghost.added, ...ghost.changed]), origin, lift, ground);
}

/** Ground height (metres above the pack origin) at pack-local east and north; null where there is no data. */
export type GroundHeight = (x: number, north: number) => number | null;

/** `origin` is the pack origin in the scene, so positions land on the terrain; `ground` drapes each vertex on it. */
export function outlineSegments(doc: Doc, ids: Set<string>, origin: Xy, lift: number, ground?: GroundHeight): Float32Array {
  const out: number[] = [];
  for (const item of itemsOf(doc)) {
    if (!ids.has(item.id)) continue;
    for (const ring of ringsOf(item, origin)) {
      const y = (p: Xy): number => lift + (ground?.(p[0], -p[1]) ?? 0);
      for (let i = 0; i + 1 < ring.length; i++) out.push(ring[i]![0], y(ring[i]!), ring[i]![1], ring[i + 1]![0], y(ring[i + 1]!), ring[i + 1]![1]);
    }
  }
  return Float32Array.from(out);
}
