// The Make it real client (M7-02, ADR 0027). It talks to the engine through one injected `call`, so tests use a
// fake engine and nothing here touches a network. Order matters: status first, so an exhausted budget or a
// switched-off service is refused before anything is rendered, prepared or sent. A picture is shown only when its
// record says `illustrative`; it is a view, never an input to checks or exports.
import type { AppContext } from "../../surface.ts";
import * as copy from "../../../hud/copy.ts";
import { PassRefusal, type PriceInfo } from "../../../hud/make-it-real.ts";

/** One engine call under `/api/v1/projects/<id>`; resolves with the JSON body, rejects with an Error carrying the engine's message. */
export type Call = (method: "GET" | "POST", path: string, body?: unknown) => Promise<any>;

/** The four passes and the camera, base64, as `POST /make-real/prepare` takes them. */
export interface PreparePasses {
  camera: unknown;
  rgb_png: string;
  clay_png: string;
  depth_f32: string;
  ids_u32: string;
  objects: { id: string; kind: string; code: number }[];
}
export interface PassSource { capture(): Promise<PreparePasses> }

/** No pass source (tests, or an app that cannot draw one): asking for passes says so. */
export const unavailablePasses: PassSource = {
  capture: () => Promise.reject(new Error(copy.makeRealNoPasses)),
};

export type Asked = { ok: true; info: PriceInfo } | { ok: false; reason: string };
export type Made = { ok: true; image: string } | { ok: false; reason: string };

export interface MakeRealClient {
  ask(sample: number): Promise<Asked>;
  /** `cancelled()` true stops the polling (the panel went away); the request may still complete on the server. */
  make(info: PriceInfo, cancelled?: () => boolean): Promise<Made>;
}

const message = (error: unknown, fallback: string): string => (error instanceof Error && error.message ? error.message : fallback);

export function createMakeRealClient(opts: { call: Call; passes: PassSource; option: string | (() => string); pollMs?: number }): MakeRealClient {
  const { call } = opts;
  const revision = async (): Promise<number> => ((await call("GET", "")) as { revision: number }).revision;
  return {
    async ask(sample) {
      try {
        const status = await call("GET", "make-real");
        if (!status.available) return { ok: false, reason: String(status.reason ?? copy.makeRealFailed) };
        if (!(status.pictures_left > 0)) return { ok: false, reason: copy.makeRealNoPictures };
        const option = typeof opts.option === "function" ? opts.option() : opts.option;
        if (option === "") return { ok: false, reason: copy.makeRealNoObjectsInView };
        let passes: PreparePasses;
        try {
          passes = await opts.passes.capture();
        } catch (error) {
          return { ok: false, reason: error instanceof PassRefusal ? error.message : copy.makeRealNoPasses };
        }
        const prepared = await call("POST", "make-real/prepare", {
          expected_revision: await revision(), option, sample, ...passes,
        });
        return {
          ok: true,
          info: { requestSha256: prepared.request_sha256, priceMicrousd: prepared.price_microusd, picturesLeft: prepared.pictures_left },
        };
      } catch (error) {
        return { ok: false, reason: message(error, copy.makeRealFailed) };
      }
    },
    async make(info, cancelled = () => false) {
      let sent = false;
      try {
        const started = await call("POST", "make-real/run", {
          expected_revision: await revision(), request_sha256: info.requestSha256, acknowledged: true,
        });
        sent = true;
        for (;;) {
          const jobs = (await call("GET", "jobs")) as { id: string; state: string; result?: { image: string; role: string }; error?: { message?: string } }[];
          const job = jobs.find((j) => j.id === started.id);
          if (!job) return { ok: false, reason: copy.makeRealFailedAfterSend };
          if (job.state === "succeeded") {
            if (job.result?.role !== "illustrative") return { ok: false, reason: copy.makeRealNotIllustrative };
            const sha = /^images\/([a-f0-9]{64})\.png$/.exec(job.result.image)?.[1];
            return sha ? { ok: true, image: `make-real/images/${sha}.png` } : { ok: false, reason: copy.makeRealFailedAfterSend };
          }
          if (job.state === "failed" || job.state === "cancelled" || job.state === "interrupted") {
            return { ok: false, reason: job.error?.message ?? copy.makeRealFailed };
          }
          if (cancelled()) return { ok: false, reason: copy.makeRealFailedAfterSend };
          await new Promise((resolve) => setTimeout(resolve, opts.pollMs ?? 1000));
        }
      } catch (error) {
        return { ok: false, reason: message(error, sent ? copy.makeRealFailedAfterSend : copy.makeRealFailed) };
      }
    },
  };
}

/** The app's own passes: the lazy capture (`render/passes.ts`) run on the app's renderer, scene and current camera. */
export function browserPasses(ctx: AppContext): PassSource {
  return {
    async capture() {
      const { capturePasses } = await import("../../../render/passes.ts");
      return capturePasses({ renderer: ctx.ground.renderer, root: ctx.host.root, camera: ctx.ground.camera });
    },
  };
}
