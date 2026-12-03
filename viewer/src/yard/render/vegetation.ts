// Plants as instances (spec §6.3, M4-09). One crown mesh (and one trunk mesh for tree forms) per form,
// each an InstancedMesh with a geometry built ONCE per form. The Years and Month sliders only rewrite
// instance matrices and colours: no BufferGeometry is allocated after construction (tested).
// The caller passes the materials, so the MaterialRegistry stays the only place a look is chosen.
// Local metres from the pack origin; three.js axes: x east, y up, z = -north.
import * as THREE from "three";
import { growthScale, GROWTH_YEARS } from "../catalog/growth.ts";
import { speciesById, type Form, type Species } from "../catalog/species.ts";

export { GROWTH_YEARS };

/** Designed plants only: measured trees (P1b) are drawn by scene/massing and never grow. */
export interface PlantInput { id: string; species: string; x: number; y: number }
export interface PlantLayerOptions {
  /** Ground height at (east, north), local metres. */
  ground: (x: number, y: number) => number;
  crown: THREE.Material;
  trunk: THREE.Material;
}
export interface PlantLayer {
  group: THREE.Group;
  setYears(years: number): void;
  /** 0 = January. */
  setMonth(month: number): void;
  /** Show the plants in `ids` at `k` (0..1) of their size: the grow-in of new plants. Writes instances only. */
  setGrowIn(ids: ReadonlySet<string>, k: number): void;
  drawCalls(): number;
  scaleOf(id: string): number | undefined;
  heightOf(id: string): number | undefined;
  colourOf(id: string): THREE.Color | undefined;
  dispose(): void;
}

const TREE_FORMS: Form[] = ["round_tree", "oval_tree", "columnar_tree", "spruce", "pine"];
/** Share of a tree's height taken by the bare trunk. A drawing proportion, not data. */
const TRUNK_SHARE = 0.3;

/** A unit crown: base at y = 0, height 1, width 1 (scaled per instance to spread and height). */
function unitCrown(form: Form): THREE.BufferGeometry {
  let g: THREE.BufferGeometry;
  switch (form) {
    case "spruce": case "pine": case "arbor_vitae": case "grass_clump":
      g = new THREE.ConeGeometry(0.5, 1, 8); break;
    case "columnar_tree":
      g = new THREE.CylinderGeometry(0.4, 0.5, 1, 8); break;
    case "ground_cover":
      g = new THREE.CylinderGeometry(0.5, 0.5, 1, 10); break;
    default:
      g = new THREE.SphereGeometry(0.5, 10, 8);
  }
  g.translate(0, 0.5, 0);
  return g;
}
const unitTrunk = (): THREE.BufferGeometry => new THREE.CylinderGeometry(0.5, 0.5, 1, 6).translate(0, 0.5, 0);

interface Entry { input: PlantInput; species: Species; form: Form; index: number; baseY: number; scale: number; /** 1 once grown in; below 1 during the grow-in of a new plant. */ grow: number; colour: THREE.Color }

export function createPlantLayer(plants: PlantInput[], opts: PlantLayerOptions): PlantLayer {
  const group = new THREE.Group();
  const byForm = new Map<Form, Entry[]>();
  const byId = new Map<string, Entry>();
  for (const input of plants) {
    const species = speciesById(input.species);
    if (!species) throw new Error(`\`${input.species}\` is not in the species catalogue.`);
    const list = byForm.get(species.form) ?? [];
    const entry: Entry = {
      input, species, form: species.form, index: list.length, baseY: opts.ground(input.x, input.y), scale: 1, grow: 1,
      colour: new THREE.Color(species.seasonal_colour[0]),
    };
    list.push(entry); byForm.set(species.form, list); byId.set(input.id, entry);
  }
  const crowns = new Map<Form, THREE.InstancedMesh>();
  const trunks = new Map<Form, THREE.InstancedMesh>();
  const geometries: THREE.BufferGeometry[] = [];
  for (const [form, list] of byForm) {
    const cg = unitCrown(form); geometries.push(cg);
    const crown = new THREE.InstancedMesh(cg, opts.crown, list.length);
    crown.name = `crowns-${form}`;
    crown.setColorAt(0, list[0].colour); // creates instanceColor now, so setMonth only writes values
    crowns.set(form, crown); group.add(crown);
    if (TREE_FORMS.includes(form)) {
      const tg = unitTrunk(); geometries.push(tg);
      const trunk = new THREE.InstancedMesh(tg, opts.trunk, list.length);
      trunk.name = `trunks-${form}`;
      trunks.set(form, trunk); group.add(trunk);
    }
  }

  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), p = new THREE.Vector3(), sc = new THREE.Vector3();
  /** Write one plant's crown (and trunk) matrices from its growth scale and grow-in factor. */
  function writeEntry(e: Entry, crown: THREE.InstancedMesh, trunk: THREE.InstancedMesh | undefined): void {
    const h = e.species.mature_height_m * e.scale * e.grow, w = e.species.mature_spread_m * e.scale * e.grow;
    const clear = trunk ? h * TRUNK_SHARE : 0;
    p.set(e.input.x, e.baseY + clear, -e.input.y);
    crown.setMatrixAt(e.index, m.compose(p, q, sc.set(w, h - clear, w)));
    if (trunk) {
      p.set(e.input.x, e.baseY, -e.input.y);
      trunk.setMatrixAt(e.index, m.compose(p, q, sc.set(Math.max(0.05, w * 0.08), clear, Math.max(0.05, w * 0.08))));
    }
  }
  function setYears(years: number): void {
    for (const [form, list] of byForm) {
      const crown = crowns.get(form)!, trunk = trunks.get(form);
      for (const e of list) {
        e.scale = growthScale(years, e.species.years_to_mature, e.species.sapling_fraction);
        writeEntry(e, crown, trunk);
      }
      crown.instanceMatrix.needsUpdate = true;
      // the cached bounding sphere was made for the old sizes: culling and picking use it
      crown.computeBoundingSphere();
      if (trunk) { trunk.instanceMatrix.needsUpdate = true; trunk.computeBoundingSphere(); }
    }
  }
  function setMonth(month: number): void {
    const k = ((Math.floor(month) % 12) + 12) % 12;
    for (const [form, list] of byForm) {
      const crown = crowns.get(form)!;
      for (const e of list) { e.colour.set(e.species.seasonal_colour[k]); crown.setColorAt(e.index, e.colour); }
      crown.instanceColor!.needsUpdate = true;
    }
  }
  function setGrowIn(ids: ReadonlySet<string>, k: number): void {
    const touched = new Set<Form>();
    ids.forEach((id) => {
      const e = byId.get(id);
      if (!e) return;
      e.grow = k;
      writeEntry(e, crowns.get(e.form)!, trunks.get(e.form));
      touched.add(e.form);
    });
    // only the touched forms are re-uploaded; the bounding spheres still hold the full size, so culling stays right
    touched.forEach((form) => {
      crowns.get(form)!.instanceMatrix.needsUpdate = true;
      const trunk = trunks.get(form);
      if (trunk) trunk.instanceMatrix.needsUpdate = true;
    });
  }
  setYears(0); setMonth(0);
  return {
    group, setYears, setMonth, setGrowIn,
    drawCalls: () => crowns.size + trunks.size,
    scaleOf: (id) => byId.get(id)?.scale,
    heightOf: (id) => { const e = byId.get(id); return e && e.species.mature_height_m * e.scale; },
    colourOf: (id) => byId.get(id)?.colour,
    dispose() {
      for (const m of [...crowns.values(), ...trunks.values()]) m.dispose(); // GPU buffers of the instances; materials stay with the caller
      for (const g of geometries) g.dispose();
      group.removeFromParent();
    },
  };
}
