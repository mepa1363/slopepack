// The pairing session of the photo overlay: one per store, shared by the panel and the pointer tool.
import { initialPairs, reducePairs, type PairEvent, type PairState } from "../../../hud/photo-pairing.ts";
import type { Store } from "../../store.ts";

export interface PairingSession {
  state(): PairState;
  send(event: PairEvent): void;
  /** A message when the last ground tap landed off the ground. */
  offGround(): boolean;
  setOffGround(on: boolean): void;
  subscribe(listener: () => void): () => void;
}

const byStore = new WeakMap<Store, PairingSession>();

export function pairingFor(store: Store): PairingSession {
  let s = byStore.get(store);
  if (!s) {
    let state = initialPairs;
    let off = false;
    const listeners = new Set<() => void>();
    const tell = (): void => { for (const l of [...listeners]) l(); };
    s = {
      state: () => state,
      send(event) { const next = reducePairs(state, event); if (next !== state) { state = next; off = false; tell(); } },
      offGround: () => off,
      setOffGround(on) { if (off !== on) { off = on; tell(); } },
      subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    };
    byStore.set(store, s);
  }
  return s;
}
