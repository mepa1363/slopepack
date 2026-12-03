// The cut-open diorama face on the z = 0.2*y plane with a 4 x 6 pad at level 1.0, seen straight on
// (orthographic, from outside the heightfield, 100 px per metre so the pad level 1.0 lies on a pixel-row
// boundary). `mode=id` draws flat identification colours and counts the dig and fill pixels; `mode=duty`
// draws the dig hatch alone and counts stripe against ground; `mode=look` renders the face twice with a
// still camera and compares the bytes. `edge=E` (default, cuts through the pad's centre line) or
// `edge=N` (the north edge, west to east: a face whose edge direction would cull it if not oriented).
import * as THREE from "three";
import type { CaseContext, CaseResult } from "../main";
import { sectionProfile, toWorldXYZ } from "../../scene/section";
import type { Edge } from "../../scene/section";
import { buildSectionFace, disposeSectionFace, SECTION_ID } from "../../render/section-view";

const existing = (_x: number, y: number): number => 0.2 * y;
const padded = (x: number, y: number): number => (x >= 3 - 1e-9 && x <= 7 + 1e-9 && y >= 2 - 1e-9 && y <= 8 + 1e-9 ? 1.0 : 0.2 * y);
const DIG_LINE = 0x8a5a36, DIG_GROUND = 0xebd7c2;

export function run({ canvas, adapter, search }: CaseContext): CaseResult {
  const mode = search.get("mode") ?? "id";
  const north = search.get("edge") === "N";
  const edge: Edge = north ? { a: [0, 10], b: [10, 10] } : { a: [5, 0], b: [5, 10] };
  const outward: [number, number] = north ? [0, 1] : [1, 0];
  const p = sectionProfile(edge, 0.1, existing, padded);
  const face = buildSectionFace(p, { mode: mode === "id" ? "id" : "look", face: "section", outward, showDigFill: true });
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xffffff);
  if (mode === "duty") for (const child of [...face.children]) if (child.name !== "dig_hatch") face.remove(child);
  scene.add(face);
  // The window along the face (s) and in height (z), in metres.
  const [s0, s1, z0, z1] = mode === "duty" ? [5.0, 8.1, 1.0, 1.62] : north ? [1.5, 8.5, -2.0, 4.0] : [1.5, 8.5, -2.0, 2.0];
  const mid = toWorldXYZ(edge, (s0 + s1) / 2, (z0 + z1) / 2);
  const camera = new THREE.OrthographicCamera(-(s1 - s0) / 2, (s1 - s0) / 2, (z1 - z0) / 2, -(z1 - z0) / 2, 0.1, 50);
  // From outside the heightfield, looking at the face; for the east edge the image's right is north.
  camera.position.set(mid[0] + outward[0] * 20, mid[1], mid[2] - outward[1] * 20);
  camera.lookAt(mid[0], mid[1], mid[2]);
  camera.updateProjectionMatrix();
  const grab = (): Uint8ClampedArray => {
    adapter.render(scene, camera);
    const copy = document.createElement("canvas");
    copy.width = canvas.width; copy.height = canvas.height;
    const context = copy.getContext("2d", { willReadFrequently: true })!;
    context.drawImage(canvas, 0, 0);
    return context.getImageData(0, 0, canvas.width, canvas.height).data;
  };
  const a = grab();
  const near = (i: number, hex: number, tol: number): boolean =>
    Math.abs(a[i]! - (hex >> 16 & 255)) <= tol && Math.abs(a[i + 1]! - (hex >> 8 & 255)) <= tol && Math.abs(a[i + 2]! - (hex & 255)) <= tol;
  let digPx = 0, fillPx = 0, line = 0, ground = 0, coloured = 0;
  for (let i = 0; i < a.length; i += 4) {
    if (a[i] !== 255 || a[i + 1] !== 255 || a[i + 2] !== 255) coloured++;
    if (mode === "id") {
      if (near(i, SECTION_ID.dig, 8)) digPx++;
      if (near(i, SECTION_ID.fill, 8)) fillPx++;
    } else if (mode === "duty") {
      if (near(i, DIG_LINE, 24)) line++; else if (near(i, DIG_GROUND, 24)) ground++;
    }
  }
  let identical = true;
  if (mode === "look") { const b = grab(); for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) { identical = false; break; } }
  const names = face.children.map(c => c.name);
  disposeSectionFace(face);
  return { digPx, fillPx, line, ground, coloured, identical, names };
}
