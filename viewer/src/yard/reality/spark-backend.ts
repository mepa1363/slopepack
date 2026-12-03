// M8-02: the Spark 2 backend. The only file that imports Spark; it is reached through `import.meta.glob` in
// view.ts, so Studio and every other bundle never load it. Splat centres are float32 (ExtSplats) in the
// splat's own frame; the placement is a float64 mesh transform applied on the CPU: heading about the splat's
// Z axis, then the translation, inside a group that maps pack Z-up to three.js Y-up ([x, z, -y]).
import * as THREE from "three";
import { ExtSplats, SparkRenderer, SplatMesh, type SplatFileType } from "@sparkjsdev/spark";
import { sniffSplatType } from "./splat-type.ts";
import type { BackendContext, Placement, SplatBackend, SplatHandle } from "./session.ts";

export function createBackend(context: BackendContext): SplatBackend {
  const renderer = context.renderer as THREE.WebGLRenderer, scene = context.scene as THREE.Scene;
  if (!renderer?.capabilities?.isWebGL2) throw new Error("Spark 2 needs WebGL 2");
  const spark = new SparkRenderer({ renderer });
  const zUpToThree = new THREE.Group();
  zUpToThree.rotation.x = -Math.PI / 2;
  scene.add(spark, zUpToThree);
  const splats = new Map<SplatHandle, ExtSplats>();
  let mesh: SplatMesh | null = null;

  const removeMesh = (): void => {
    if (!mesh) return;
    zUpToThree.remove(mesh);
    mesh.dispose();
    mesh = null;
  };
  return {
    name: "spark-2.4.0",
    async load(file) {
      const bytes = file instanceof Uint8Array ? file : new Uint8Array(file);
      const ext = new ExtSplats({ fileBytes: bytes, fileType: sniffSplatType(bytes) as SplatFileType });
      await ext.initialized;
      const handle: SplatHandle = {
        count: ext.numSplats,
        centres() {
          const out = new Float32Array(ext.numSplats * 3);
          ext.forEachSplat((i, c) => { out[3 * i] = c.x; out[3 * i + 1] = c.y; out[3 * i + 2] = c.z; });
          return out;
        },
      };
      splats.set(handle, ext);
      return handle;
    },
    show({ pose }: Placement, handle) {
      const ext = splats.get(handle);
      if (!ext) throw new Error("the splat handle does not belong to this backend");
      removeMesh();
      mesh = new SplatMesh({ splats: ext });
      mesh.rotation.z = (pose.heading_deg * Math.PI) / 180;
      mesh.position.set(pose.x, pose.y, pose.z);
      zUpToThree.add(mesh);
    },
    hide: removeMesh,
    dispose() {
      removeMesh();
      scene.remove(spark, zUpToThree);
      for (const ext of splats.values()) ext.dispose();
      splats.clear();
    },
  };
}
