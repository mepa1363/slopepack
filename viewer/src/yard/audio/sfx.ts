// Sounds (spec R-GF3, UI guide §8): one short sound per verb action. Muted by default on the first
// visit; the choice is persisted. The audio context is made lazily, on the first play after unmuting,
// so nothing is loaded for a visitor who never turns sound on. The files are Kenney CC0 sounds listed in
// assets/manifest.json (served as yard-assets/, see ADR 0029 M4-06 notes).
export const SFX_MUTED_KEY = "yard.sfx.muted";
export type SfxId = "shape" | "build" | "plant" | "paint" | "light" | "compare" | "place" | "undo";

/** What the player needs from the audio side: start (inside a click), then fetch, decode and play a file. */
export interface SfxContext { play(url: string): Promise<void>; resume?(): Promise<void>; close?(): void }
export interface SfxStorage { getItem(k: string): string | null; setItem(k: string, v: string): void }
export interface SfxOptions {
  storage: SfxStorage;
  makeContext: () => SfxContext;
  sounds: Partial<Record<SfxId, string>>;
}

/** Verbs without an entry stay silent. */
export const SOUNDS: Partial<Record<SfxId, string>> = {
  place: "yard-assets/sounds/drop_001.ogg",
  build: "yard-assets/sounds/impactSoft_heavy_000.ogg",
  plant: "yard-assets/sounds/pluck_001.ogg",
  shape: "yard-assets/sounds/confirmation_001.ogg",
};

export function createSfx(o: SfxOptions) {
  let muted = o.storage.getItem(SFX_MUTED_KEY) !== "0"; // first visit: muted
  let ctx: SfxContext | null = null;
  return {
    muted: (): boolean => muted,
    /** Unmuting happens in a click, so the audio context is made and resumed here: a browser keeps one made later suspended. */
    setMuted(value: boolean): void {
      muted = value;
      o.storage.setItem(SFX_MUTED_KEY, value ? "1" : "0");
      if (!value && Object.keys(o.sounds).length > 0) {
        ctx ??= o.makeContext();
        void ctx.resume?.().catch(e => console.warn("sound could not start", e));
      }
    },
    async play(id: SfxId): Promise<void> {
      const url = o.sounds[id];
      if (muted || !url) return;
      try {
        ctx ??= o.makeContext();
        await ctx.resume?.();
        await ctx.play(url);
      } catch (e) {
        console.warn(`sound ${id} did not play`, e); // a sound is a nicety: say so, never block the action
      }
    },
    dispose(): void { ctx?.close?.(); ctx = null; },
  };
}

/** The browser context: fetch, decode, play. Built only when called (after the first unmuted play). */
export function browserContext(): SfxContext {
  const ac = new AudioContext();
  const buffers = new Map<string, Promise<AudioBuffer>>();
  const load = (url: string): Promise<AudioBuffer> => {
    let b = buffers.get(url);
    if (!b) {
      b = fetch(url).then(res => {
        if (!res.ok) throw new Error(`${url}: ${res.status}`);
        return res.arrayBuffer();
      }).then(data => ac.decodeAudioData(data));
      buffers.set(url, b);
      b.catch(() => buffers.delete(url)); // a failed load can be tried again
    }
    return b;
  };
  return {
    resume: async () => { if (ac.state === "suspended") await ac.resume(); },
    close: () => void ac.close(),
    async play(url) {
      const buf = await load(url);
      const src = ac.createBufferSource();
      src.buffer = buf;
      src.connect(ac.destination);
      src.start();
    },
  };
}
