import * as THREE from "three";
import type { ExplorationLayout, Point, Terrain } from "./pack";
import { relativeHeightAt, statusAt } from "./probe";
import { toThree } from "./scene";

export const concepts = {
  today: { name: "Today", description: "See how the original ground falls away behind the house." },
  deck: { name: "Extended deck", description: "Explore one level surface over the slope." },
  garden: { name: "Garden slope", description: "Follow the hill with planting, a route and a possible play area." },
  hybrid: { name: "Short deck + garden", description: "Keep a level sitting area and leave the lower garden and play area open." },
} as const;
export type Idea = keyof typeof concepts;
export type View = "terrain" | "plan" | "section";

export function isDeck(idea: Idea): idea is "deck" | "hybrid" {
  return idea === "deck" || idea === "hybrid";
}

export function along(layout: ExplorationLayout, distance: number, across = 0): Point {
  const [x, y] = layout.deck_start;
  const [dx, dy] = layout.direction;
  return [x + dx * distance - dy * across, y + dy * distance + dx * across];
}

export function sampleGround(terrain: Terrain, point: Point): number | null {
  const height = relativeHeightAt(terrain, ...point);
  return Number.isFinite(height) && statusAt(terrain, ...point) !== null ? height : null;
}

function boxCorners([x0, y0, x1, y1]: ExplorationLayout["play"]): Point[] {
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}

export function drawingBounds(layout: ExplorationLayout): Point[] {
  const half = layout.width_m / 2;
  return [
    along(layout, -1, -half), along(layout, -1, half),
    along(layout, layout.extended_depth_m, -half), along(layout, layout.extended_depth_m, half),
    ...boxCorners(layout.planting), ...boxCorners(layout.play), ...layout.route,
  ];
}

/** Tint the portion of each existing terrain triangle inside the exact design rectangle. */
function gradePatch(terrainMesh: THREE.Mesh, bounds: ExplorationLayout["play"], color: number): THREE.Mesh {
  const source = terrainMesh.geometry;
  const positions = source.getAttribute("position");
  const indices = source.getIndex()!;
  const [x0, y0, x1, y1] = bounds;
  const selected: number[] = [];
  for (let i = 0; i < indices.count; i += 3) {
    const triangle = [indices.getX(i), indices.getX(i + 1), indices.getX(i + 2)];
    const xs = triangle.map(j => positions.getX(j));
    const ys = triangle.map(j => -positions.getZ(j));
    if (Math.max(...xs) < x0 || Math.min(...xs) > x1 || Math.max(...ys) < y0 || Math.min(...ys) > y1) continue;
    for (const j of triangle) selected.push(positions.getX(j), positions.getY(j), positions.getZ(j));
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(selected, 3));
  const material = new THREE.MeshBasicMaterial({
    color, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
    clippingPlanes: [
      new THREE.Plane(new THREE.Vector3(1, 0, 0), -x0),
      new THREE.Plane(new THREE.Vector3(-1, 0, 0), x1),
      new THREE.Plane(new THREE.Vector3(0, 0, -1), -y0),
      new THREE.Plane(new THREE.Vector3(0, 0, 1), y1),
    ],
  });
  return new THREE.Mesh(geometry, material);
}

function routeLine(layout: ExplorationLayout, terrain: Terrain): THREE.LineSegments {
  const points: THREE.Vector3[] = [];
  for (let i = 1; i < layout.route.length; i++) {
    const [a, b] = [layout.route[i - 1]!, layout.route[i]!];
    const steps = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / (terrain.cell / 2)));
    let previous: THREE.Vector3 | null = null;
    for (let j = 0; j <= steps; j++) {
      const f = j / steps;
      const p: Point = [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])];
      const z = sampleGround(terrain, p);
      const point = z === null ? null : toThree(...p, z + .04);
      if (previous && point) points.push(previous, point);
      previous = point;
    }
  }
  return new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({ color: 0x21402f }));
}

export function buildConceptOverlay(layout: ExplorationLayout, terrain: Terrain, terrainMesh: THREE.Mesh) {
  const group = new THREE.Group();
  const garden = new THREE.Group();
  garden.add(gradePatch(terrainMesh, layout.planting, 0x70964f), gradePatch(terrainMesh, layout.play, 0xd0a453), routeLine(layout, terrain));
  const deck = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0xa56835, side: THREE.DoubleSide }));
  deck.add(new THREE.LineSegments(new THREE.EdgesGeometry(deck.geometry), new THREE.LineBasicMaterial({ color: 0x774822 })));
  deck.rotation.order = "YXZ";
  deck.rotation.set(-Math.PI / 2, Math.atan2(-layout.direction[0], layout.direction[1]), 0);
  const top = sampleGround(terrain, layout.deck_start);
  group.add(garden, deck);
  return {
    group, top,
    update(idea: Idea, depth: number) {
      garden.visible = idea === "garden" || idea === "hybrid";
      deck.visible = isDeck(idea) && top !== null;
      if (deck.visible && top !== null) {
        deck.position.copy(toThree(...along(layout, depth / 2), top));
        deck.scale.set(layout.width_m, depth, 1);
      }
    },
  };
}
