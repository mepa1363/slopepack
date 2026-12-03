// Orbit / Plan / Walk cameras on camera-controls (spec §8.5). Import this module lazily
// (`await import("./rig.ts")`): camera-controls stays out of the first-frame chunk (ADR 0029 D16, accepted).
// Named imports only: `import * as THREE` (or destructuring it) keeps the whole library in the shared chunk.
import {
  Box3, Matrix4, OrthographicCamera, PerspectiveCamera, Quaternion, Raycaster, Sphere, Spherical, Vector2, Vector3, Vector4,
} from "three";
import CameraControls from "camera-controls";
import { MAX_POLAR, MIN_POLAR, orbitStart, planCamera, planFrame, TRANSITION_MS, walkEye, type Box2 } from "./frames.ts";

export type CameraMode = "orbit" | "plan" | "walk";

let installed = false;
function install(): void {
  if (installed) return;
  CameraControls.install({ THREE: { Vector2, Vector3, Vector4, Quaternion, Matrix4, Spherical, Box3, Sphere, Raycaster } });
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
  camera: PerspectiveCamera | OrthographicCamera;
  private readonly perspective = new PerspectiveCamera(42, 1, 0.1, 5000);
  private controls: CameraControls;
  private readonly keys = new Set<string>();
  private walkAt = new Vector3();
  private heading = 0;
  private lastGround = 0; // the walker never guesses a height: off the terrain it keeps the last real one
  private readonly onKey = (down: boolean) => (e: KeyboardEvent) => {
    const k = e.key.toLowerCase();
    if (!down) return void this.keys.delete(k);
    const t = e.target as HTMLElement | null;
    const editing = !!t && (t.isContentEditable || /^(input|textarea|select)$/i.test(t.tagName));
    if (this.mode === "walk" && !editing && !e.metaKey && !e.ctrlKey && !e.altKey && "wasd".includes(k) && k.length === 1) { this.keys.add(k); this.o.onChange?.(); } // an on-demand loop must draw to walk
  };
  private readonly clearKeys = (): void => this.keys.clear();
  private readonly kd = this.onKey(true);
  private readonly ku = this.onKey(false);

  constructor(private readonly o: RigOptions) {
    install();
    this.camera = this.perspective;
    this.controls = new CameraControls(this.perspective, o.canvas);
    this.controls.minPolarAngle = MIN_POLAR;
    this.controls.maxPolarAngle = MAX_POLAR;
    this.controls.addEventListener("update", () => o.onChange?.());
    // Input arrived: an on-demand loop must draw a frame (and call update) to apply it.
    for (const type of ["controlstart", "control", "controlend"] as const) this.controls.addEventListener(type, () => o.onChange?.());
    addEventListener("keydown", this.kd);
    addEventListener("keyup", this.ku);
    addEventListener("blur", this.clearKeys);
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
    this.keys.clear();
    // The up-space changes with the camera swap: re-store the pose before moving on.
    const pos = this.camera.position.clone(), look = this.controls.getTarget(new Vector3());
    const swap = (camera: PerspectiveCamera | OrthographicCamera): void => {
      this.camera = camera;
      this.controls.camera = camera;
      void this.controls.setLookAt(...pos.toArray(), ...look.toArray(), false);
      void this.controls.zoomTo(1, false);
    };
    this.controls.mouseButtons.left = CameraControls.ACTION.ROTATE;
    this.controls.touches.one = CameraControls.ACTION.TOUCH_ROTATE;
    this.controls.dollySpeed = 1; this.controls.truckSpeed = 2; this.controls.azimuthRotateSpeed = 1; this.controls.polarRotateSpeed = 1;
    this.controls.minDistance = 0.01; this.controls.maxDistance = Infinity;
    this.controls.smoothTime = animate ? TRANSITION_MS / 1000 / 4 : 0; // smoothTime ≈ a quarter of the settle time
    if (mode === "orbit") {
      swap(this.perspective);
      this.controls.minPolarAngle = MIN_POLAR;
      this.controls.maxPolarAngle = MAX_POLAR;
      const s = orbitStart(box, ground);
      await this.controls.setLookAt(...s.position.toArray(), ...s.target.toArray(), animate);
    } else if (mode === "plan") {
      const ortho = planCamera(planFrame(box, w, h, 0.05), 200);
      ortho.up.set(0, 1, 0); // camera-controls measures polar from +y; north-up comes from azimuth 0
      swap(ortho);
      this.controls.minPolarAngle = this.controls.maxPolarAngle = 0; // straight down, no tilt
      this.controls.azimuthRotateSpeed = this.controls.polarRotateSpeed = 0; // Plan pans and zooms only
      this.controls.mouseButtons.left = CameraControls.ACTION.TRUCK; // a map: one finger or the left button pans
      this.controls.touches.one = CameraControls.ACTION.TOUCH_TRUCK;
      await this.controls.setLookAt(cx, 200, cz + 1e-3, cx, 0, cz, false); // a hair south of the target: the screen's up is north
    } else {
      swap(this.perspective);
      this.controls.minPolarAngle = 0;
      this.controls.maxPolarAngle = Math.PI;
      // First person: orbit radius ~0 so a drag turns the head; no dolly or truck.
      this.controls.minDistance = this.controls.maxDistance = 1e-3;
      this.controls.azimuthRotateSpeed = this.controls.polarRotateSpeed = -0.5;
      this.controls.dollySpeed = this.controls.truckSpeed = 0;
      this.walkAt.set(cx, 0, cz);
      this.heading = Math.PI; // facing north (-z)
      await this.placeWalker(animate);
    }
    if (!animate) this.controls.update(0); // apply the jump to the camera now
  }

  private async placeWalker(animate: boolean): Promise<void> {
    const g = this.o.groundAt(this.walkAt.x, this.walkAt.z);
    if (Number.isFinite(g)) this.lastGround = g;
    const eye = walkEye(this.walkAt.x, this.walkAt.z, this.lastGround);
    const ahead = new Vector3(Math.sin(this.heading), 0, Math.cos(this.heading)).multiplyScalar(1e-3);
    await this.controls.setLookAt(...eye.toArray(), ...eye.clone().add(ahead).toArray(), animate);
  }

  /** Advance the rig. Call once per frame with the elapsed seconds. */
  update(dt: number): boolean {
    if (this.mode === "walk" && this.keys.size) {
      this.heading = this.controls.azimuthAngle + Math.PI; // the eye sits behind the 1 mm look-ahead
      const step = 1.4 * Math.min(dt, 0.1); // walking pace, m/s
      const fwd = new Vector3(Math.sin(this.heading), 0, Math.cos(this.heading));
      const right = new Vector3(-fwd.z, 0, fwd.x); // facing north (-z), right is east (+x)
      if (this.keys.has("w")) this.walkAt.addScaledVector(fwd, step);
      if (this.keys.has("s")) this.walkAt.addScaledVector(fwd, -step);
      if (this.keys.has("d")) this.walkAt.addScaledVector(right, step);
      if (this.keys.has("a")) this.walkAt.addScaledVector(right, -step);
      void this.placeWalker(false);
    }
    const moved = this.controls.update(dt);
    return moved || (this.mode === "walk" && this.keys.size > 0); // keep drawing while a key is held
  }

  /** Walk only: put the eye back 1.6 m above the (possibly re-drawn) ground. */
  reground(): Promise<void> { return this.mode === "walk" ? this.placeWalker(false) : Promise.resolve(); }

  /** For tests: simulate a rotate gesture, and hold a key (null releases all). */
  rotate(azimuth: number, polar: number): Promise<void> { return this.controls.rotate(azimuth, polar, false); }
  press(key: string | null): void { if (key && this.mode === "walk") this.keys.add(key); else this.keys.clear(); }

  polar(): number { return this.controls.polarAngle; }

  /** Pointer and touch input on or off (a drag on an object must not also orbit). */
  get enabled(): boolean { return this.controls.enabled; }
  set enabled(on: boolean) { this.controls.enabled = on; }

  /** Orbit pose as [x, y, z, targetX, targetY, targetZ] (three.js axes), for saving and restoring. */
  pose(): number[] {
    const t = this.controls.getTarget(new Vector3());
    return [...this.camera.position.toArray(), ...t.toArray()];
  }

  setPose(pose: number[], animate = false): Promise<void> {
    if (pose.length !== 6) throw new Error("a camera pose has six numbers");
    return this.controls.setLookAt(pose[0]!, pose[1]!, pose[2]!, pose[3]!, pose[4]!, pose[5]!, animate);
  }

  dispose(): void {
    removeEventListener("keydown", this.kd);
    removeEventListener("keyup", this.ku);
    removeEventListener("blur", this.clearKeys);
    this.controls.dispose();
  }
}

const centre = (b: Box2): [number, number] => [(b.minX + b.maxX) / 2, (b.minZ + b.maxZ) / 2];
