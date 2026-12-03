// Sounds (spec R-GF3, UI guide §8): one short sound per verb action. Muted by default on the first
// visit; the choice is persisted. The audio context is made lazily, on the first play after unmuting,
// so nothing is loaded for a visitor who never turns sound on. No sound files ship in the repo yet:
// `SOUNDS` is empty until the owner OKs the CC0 files listed in docs/verification/yard-m4.md.
export const SFX_MUTED_KEY = "yard.sfx.muted";
export type SfxId = "shape" | "build" | "plant" | "paint" | "light" | "compare" | "place" | "undo";

/** What the player needs from the audio side: fetch, decode and play one file. */
export interface SfxContext { play(url: string): Promise<void> }
export interface SfxStorage { getItem(k: string): string | null; setItem(k: string, v: string): void }
export interface SfxOptions {
  storage: SfxStorage;
  makeContext: () => SfxContext;
  sounds: Partial<Record<SfxId, string>>;
}

/** Empty until the owner OKs the sound files. */
export const SOUNDS: Partial<Record<SfxId, string>> = {};

export function createSfx(o: SfxOptions) {
  let muted = o.storage.getItem(SFX_MUTED_KEY) !== "0"; // first visit: muted
  let ctx: SfxContext | null = null;
  return {
    muted: (): boolean => muted,
    setMuted(value: boolean): void {
      muted = value;
      o.storage.setItem(SFX_MUTED_KEY, value ? "1" : "0");
    },
    async play(id: SfxId): Promise<void> {
      const url = o.sounds[id];
      if (muted || !url) return;
      ctx ??= o.makeContext();
      await ctx.play(url);
    },
  };
}

/** The browser context: fetch, decode, play. Built only when called (after the first unmuted play). */
export function browserContext(): SfxContext {
  const ac = new AudioContext();
  return {
    async play(url) {
      const buf = await ac.decodeAudioData(await (await fetch(url)).arrayBuffer());
      const src = ac.createBufferSource();
      src.buffer = buf;
      src.connect(ac.destination);
      src.start();
    },
  };
}
