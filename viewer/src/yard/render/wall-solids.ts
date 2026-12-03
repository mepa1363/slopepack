// Page side of the wall solids (M3-06). The worker, and with it the manifold WASM, is created on the
// first request, which is the first wall commit: opening a lot with no wall never fetches either.
// Until the solid arrives the caller keeps showing its preview geometry; the solid replaces it.
import * as THREE from "three";
import { SOLIDS_PROTOCOL_VERSION, type SolidsResponse } from "../kernel/solids-handler.ts";
import type { SolidInfo } from "../kernel/solids.ts";

export interface WallSolid {
  info: SolidInfo;
  /** Corner at the origin: length along x, thickness along y, height along z (the solid's own frame). */
  geometry: THREE.BufferGeometry;
}

export class WallSolids {
  private worker: Worker | null = null;
  private next = 1;
  private pending = new Map<number, { resolve: (s: WallSolid) => void; reject: (e: Error) => void }>();

  /** True once the first request has created the worker. */
  get started(): boolean {
    return this.worker !== null;
  }

  private start(): Worker {
    if (this.worker) return this.worker;
    const w = new Worker(new URL("../worker/solids.worker.ts", import.meta.url), { type: "module" });
    w.onmessage = (e: MessageEvent<SolidsResponse>) => {
      const res = e.data;
      const p = this.pending.get(res.id);
      if (!p) return;
      this.pending.delete(res.id);
      if (!res.ok || !res.mesh) return p.reject(new Error(res.ok ? "no mesh" : `${res.code}: ${res.message}`));
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.BufferAttribute(res.mesh.positions, 3));
      geometry.setIndex(new THREE.BufferAttribute(res.mesh.indices, 1));
      const flat = geometry.toNonIndexed(); // corners are shared by 3 faces: split them so each face keeps its own normal
      flat.computeVertexNormals();
      geometry.dispose();
      p.resolve({ info: res.info, geometry: flat });
    };
    w.onerror = (e) => {
      this.rejectAll(new Error(`solids worker failed: ${e.message}`));
      this.dispose(); // a dead worker never answers: the next request starts a fresh one
    };
    w.onmessageerror = () => this.rejectAll(new Error("solids worker reply could not be decoded"));
    this.worker = w;
    return w;
  }

  private rejectAll(err: Error): void {
    for (const p of this.pending.values()) p.reject(err);
    this.pending.clear();
  }

  wall(length: number, thickness: number, height: number): Promise<WallSolid> {
    return new Promise((resolve, reject) => {
      const id = this.next++;
      this.pending.set(id, { resolve, reject });
      try {
        this.start().postMessage({ v: SOLIDS_PROTOCOL_VERSION, id, op: "wall", length, thickness, height });
      } catch (e) {
        this.pending.delete(id);
        reject(e instanceof Error ? e : new Error(String(e)));
      }
    });
  }

  dispose(): void {
    this.rejectAll(new Error("solids worker stopped"));
    this.worker?.terminate();
    this.worker = null;
  }
}
