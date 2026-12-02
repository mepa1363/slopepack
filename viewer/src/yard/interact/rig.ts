// Orbit / Plan / Walk cameras on camera-controls (spec §8.5). Import this module lazily
// (`await import("./rig.ts")`): camera-controls stays out of the first-frame chunk (ADR 0029 D16).
import * as THREE from "three";
import CameraControls from "camera-controls";
import { clampPolar, MAX_POLAR, MIN_POLAR, orbitStart, planCamera, planFrame, TRANSITION_MS, walkEye, type Box2 } from "./frames.ts";

export type CameraMode = "orbit" | "plan" | "walk";

let installed = false;
function install(): void {
  if (installed) return;
  CameraControls.install({ THREE: { ...THREE } as never });
  installed = true;
}

export interface RigOptions {
  canvas: HTMLCanvasElement;
  box: Box2;
  /** Design ground height (three.js y) at x, z; NaN off the terrain. */
  groundAt: (x: number, z: number) => number;
  onChange?: () => void;
}

export class CameraRig {
  mode: CameraMode = "orbit";
  camera: THREE.PerspectiveCamera | THREE.OrthographicCamera;
  private readonly perspective = new THREE.PerspectiveCamera(42, 1, 0.1, 5000);
  private controls: CameraControls;
  private readonly keys = new Set<string>();
  private walkAt = new THREE.Vector3();
  private heading = 0;
  private readonly onKey = (down: boolean) => (e: KeyboardEvent) => {
    const k = e.key.toLowerCase();
    if ("wasd".includes(k) && k.length === 1) down ? this.keys.add(k) : this.keys.delete(k);
  };
  private readonly kd = this.onKey(true);
  private readonly ku = this.onKey(false);

  constructor(private readonly o: RigOptions) {
    install();
    this.camera = this.perspective;
    this.controls = new CameraControls(this.perspective, o.canvas);
    this.controls.minPolarAngle = MIN_POLAR;
    this.controls.maxPolarAngle = MAX_POLAR;
    this.controls.addEventListener("update", () => o.onChange?.());
    addEventListener("keydown", this.kd);
    addEventListener("keyup", this.ku);
    const start = orbitStart(o.box, o.groundAt(...centre(o.box)) || 0);
    void this.controls.setLookAt(...start.position.toArray(), ...start.target.toArray(), false);
    this.controls.update(0);
  }

  resize(width: number, height: number): void {
    this.perspective.aspect = width / height;
    this.perspective.updateProjectionMatrix();
    if (this.mode === "plan") this.setMode("plan", false);
  }

  /** Switch mode; the move takes TRANSITION_MS unless `animate` is false. */
  async setMode(mode: CameraMode, animate = true): Promise<void> {
    const { canvas, box, groundAt } = this.o;
    const [cx, cz] = centre(box);
    const ground = groundAt(cx, cz) || 0;
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    this.mode = mode;
    this.controls.smoothTime = animate ? TRANSITION_MS / 1000 / 4 : 0; // smoothTime ≈ a quarter of the settle time
    if (mode === "orbit") {
      this.camera = this.perspective;
      this.controls.camera = this.perspective;
      this.controls.minPolarAngle = MIN_POLAR;
      this.controls.maxPolarAngle = MAX_POLAR;
      const s = orbitStart(box, ground);
      await this.controls.setLookAt(...s.position.toArray(), ...s.target.toArray(), animate);
    } else if (mode === "plan") {
      const ortho = planCamera(planFrame(box, w, h, 0.05), 200);
      this.camera = ortho;
      this.controls.camera = ortho;
      this.controls.minPolarAngle = this.controls.maxPolarAngle = 0; // straight down, no tilt
      await this.controls.setLookAt(cx, 200, cz, cx, 0, cz, false);
    } else {
      this.camera = this.perspective;
      this.controls.camera = this.perspective;
      this.controls.minPolarAngle = 0;
      this.controls.maxPolarAngle = Math.PI;
      this.walkAt.set(cx, 0, cz);
      this.heading = Math.PI; // facing north (-z)
      await this.placeWalker(animate);
    }
    if (!animate) this.controls.update(0); // apply the jump to the camera now
  }

  private async placeWalker(animate: boolean): Promise<void> {
    const g = this.o.groundAt(this.walkAt.x, this.walkAt.z);
    const eye = walkEye(this.walkAt.x, this.walkAt.z, Number.isFinite(g) ? g : 0);
    const ahead = new THREE.Vector3(Math.sin(this.heading), 0, Math.cos(this.heading));
    await this.controls.setLookAt(...eye.toArray(), ...eye.clone().add(ahead).toArray(), animate);
  }

  /** Advance the rig. Call once per frame with the elapsed seconds. */
  update(dt: number): boolean {
    if (this.mode === "walk" && this.keys.size) {
      const step = 1.4 * dt; // walking pace, m/s
      const fwd = new THREE.Vector3(Math.sin(this.heading), 0, Math.cos(this.heading));
      const right = new THREE.Vector3(-fwd.z, 0, fwd.x).negate();
      if (this.keys.has("w")) this.walkAt.addScaledVector(fwd, step);
      if (this.keys.has("s")) this.walkAt.addScaledVector(fwd, -step);
      if (this.keys.has("d")) this.walkAt.addScaledVector(right, step);
      if (this.keys.has("a")) this.walkAt.addScaledVector(right, -step);
      void this.placeWalker(false);
    }
    return this.controls.update(dt);
  }

  polar(): number { return clampPolar(this.controls.polarAngle); }

  dispose(): void {
    removeEventListener("keydown", this.kd);
    removeEventListener("keyup", this.ku);
    this.controls.dispose();
  }
}

const centre = (b: Box2): [number, number] => [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
