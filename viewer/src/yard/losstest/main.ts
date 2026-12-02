// Test-only page for tests/viewer/test_webgpu_loss.py. Builds a real WebGPU adapter, wires
// createRecovery the way scene3d does, and lets the test destroy the device or inject a loss.
// Reports window.__loss; decides nothing itself.
import * as THREE from "three";
import { createRenderer, type RenderAdapter } from "../render/adapter";
import { createRecovery } from "../../studio/recovery";

const out = ((window as unknown as { __loss: Record<string, unknown> }).__loss = { ready: false });
const canvas = document.getElementById("c") as HTMLCanvasElement;

const scene = new THREE.Scene();
scene.add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ color: 0x00aa00 })));
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
camera.position.z = 2;

interface Session { adapter: RenderAdapter; created: number; adopted: number; banner: boolean; disposed: boolean; lostCalls: number; recovered: Promise<boolean> | null }

async function start(disposeWhenCreated: boolean): Promise<Session> {
  const build = () => createRenderer(canvas, { choice: "auto", clearColor: 0xff00ff, maxPixelRatio: 1 });
  const session = { adapter: await build(), created: 0, adopted: 0, banner: false, disposed: false, lostCalls: 0, recovered: null } as Session;
  const recovery = createRecovery<RenderAdapter>({
    backend: () => session.adapter.backend,
    create: async choice => {
      session.created++;
      const fresh = await createRenderer(canvas, { choice, clearColor: 0xff00ff, maxPixelRatio: 1 });
      if (disposeWhenCreated) { session.disposed = true; session.banner = false; } // dispose removes the banner
      return fresh;
    },
    adopt: fresh => {
      const stale = session.adapter;
      session.adopted++;
      session.adapter = fresh;
      watch(fresh);
      void stale.dispose({ releaseContext: false });
    },
    onGiveUp: () => { session.banner = true; },
    isDisposed: () => session.disposed,
    wait: ms => new Promise(resolve => setTimeout(resolve, ms)),
  });
  const watch = (a: RenderAdapter) => a.onLost(() => {
    session.lostCalls++;
    if (session.disposed || a !== session.adapter) return;
    session.banner = true;
    if (a.backend === "webgpu") session.recovered = recovery.recover().then(ok => { if (ok) session.banner = false; return ok; });
  });
  watch(session.adapter);
  return session;
}

const inject = (adapter: RenderAdapter): void =>
  (adapter.renderer as unknown as { onDeviceLost(info: object): void }).onDeviceLost({ api: "WebGPU", message: "injected for the test", reason: "unknown" });

const gpuErrors: string[] = [];
const consoleError = console.error.bind(console);
console.error = (...args: unknown[]) => {
  const text = args.map(String).join(" ");
  if (/Uncaptured WebGPU|Device Lost/.test(text)) gpuErrors.push(text.slice(0, 160));
  consoleError(...args);
};

async function main(): Promise<void> {
  if (!("gpu" in navigator)) return void Object.assign(out, { unavailable: "navigator.gpu is missing" });
  const probe = await start(false);
  if (probe.adapter.backend !== "webgpu") return void Object.assign(out, { unavailable: `createRenderer fell back to ${probe.adapter.backend}` });
  probe.adapter.setSize(200, 100);
  probe.adapter.render(scene, camera);
  await new Promise(resolve => setTimeout(resolve, 300));
  // Some headless Chromium builds expose a WebGPU adapter but cannot present canvas textures: the
  // very first frame then fails validation and the device is lost on its own. That is not a
  // device this test can use, so say so instead of reporting a bogus recovery result.
  if (gpuErrors.length > 0) return void Object.assign(out, { unavailable: `the first WebGPU frame failed in this Chromium: ${gpuErrors[0]}` });

  Object.assign(out, {
    ready: true,
    backend: probe.adapter.backend,
    // device.destroy() has reason "destroyed", which three ignores: no onLost, no lost flag.
    async destroyIsIgnored() {
      const renderer = probe.adapter.renderer as unknown as { backend: { device: { destroy(): void; lost: Promise<unknown> } }; _isDeviceLost: boolean };
      renderer.backend.device.destroy();
      await renderer.backend.device.lost;
      await new Promise(resolve => setTimeout(resolve, 50));
      return probe.lostCalls === 0 && renderer._isDeviceLost === false;
    },
    async injectLossAndRecover() {
      const old = probe.adapter;
      inject(old);
      await probe.recovered;
      const fresh = probe.adapter;
      fresh.setSize(200, 100);
      const renderer = fresh.renderer as unknown as { info: { render: { calls: number } }; _isDeviceLost: boolean };
      fresh.render(scene, camera);
      await new Promise(resolve => setTimeout(resolve, 200));
      return {
        created: probe.created, backendAfter: fresh.backend, newAdapterIsNotTheOldOne: fresh !== old,
        drewWithNewAdapter: renderer.info.render.calls > 0 && renderer._isDeviceLost === false,
      };
    },
    async injectLossThenDispose() {
      const doomed = await start(true);
      inject(doomed.adapter);
      await doomed.recovered;
      return { adopted: doomed.adopted, bannerAfterDispose: doomed.banner };
    },
  });
}

main().catch(error => Object.assign(out, { error: String(error?.stack ?? error) }));
