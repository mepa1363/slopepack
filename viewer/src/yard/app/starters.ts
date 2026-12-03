// The starters offer (M6-03, APP-02): the engine proposes layouts as deterministic `template` ops
// for an empty option. Applying one is one `batch` op, so one undo takes it back. The offer is
// labelled by the engine ("not checked against the rules yet"); the app shows that label as written.
import type { DesignOp } from "../doc/document.ts";
import type { Store } from "./store.ts";
import type { OptionDeps } from "./options.ts";

export interface Starter {
  key: string;
  title: string;
  blurb: string;
  /** Why this starter cannot be used on this lot, or null. */
  reason: string | null;
  sha256: string;
  ops: Record<string, unknown>[];
}
export interface StarterOffer { option: string; offered: boolean; label: string; starters: Starter[] }

type Fetch = (url: string, init?: { headers?: Record<string, string> }) => Promise<{ ok: boolean; status: number; json(): Promise<any> }>;

export const offerUrl = (projectId: string, slot: string): string =>
  `/api/v1/projects/${encodeURIComponent(projectId)}/starters/${slot}`;

export async function fetchOffer(fetchImpl: Fetch, projectId: string, slot: string, headers: Record<string, string>): Promise<StarterOffer> {
  const reply = await fetchImpl(offerUrl(projectId, slot), { headers });
  if (!reply.ok) throw new Error(`starters ${reply.status}`);
  return (await reply.json()) as StarterOffer;
}

/** Apply a starter as one undoable batch. A starter the engine marked unusable is refused. */
export function applyStarter(store: Store, starter: Starter, deps: OptionDeps): void {
  if (starter.reason !== null) throw new RangeError(starter.reason);
  const batch = { op: "batch", op_id: deps.mint(), origin: "template", at: deps.now(), ops: starter.ops };
  store.dispatch(batch as unknown as DesignOp);
}

/** True when no item belongs to the option: the only time starters are offered. */
export function optionIsEmpty(doc: Store["state"]["doc"], slot: string): boolean {
  return [doc.features, doc.objects, doc.stamps, doc.plants].every((items) => items.every((item) => item.option !== slot));
}

export interface OfferState {
  readonly offer: StarterOffer | null;
  /** The last starter the document refused (the card was stale). The card is gone; say so. */
  readonly failed: boolean;
}
export interface OfferController {
  state(): OfferState;
  subscribe(listener: () => void): () => void;
  /** Apply a starter. A refusal clears the card and sets `failed`; it never throws. */
  use(starter: Starter): void;
  /** "Start from nothing": no card for the active option. */
  skip(): void;
  dispose(): void;
}

/**
 * When to ask the engine for starters and when to drop a card. The engine decides from its own copy of the
 * design, so it is asked only once the app's edits have reached it (status `saved`); and a card is tied to
 * the document it was made for: a slot that now exists, or another active option, drops it at once.
 */
export function createOfferController(
  store: Store, fetchFor: (slot: string) => Promise<StarterOffer>, deps: OptionDeps,
): OfferController {
  let current: OfferState = { offer: null, failed: false };
  const listeners = new Set<() => void>();
  const skipped = new Set<string>();
  let shown: string | null = null; // what the card on screen, or the request in flight, was made for
  let token = 0;
  const set = (patch: Partial<OfferState>): void => {
    current = { ...current, ...patch };
    for (const listener of [...listeners]) listener();
  };
  const refresh = (): void => {
    const { active, doc, saveStatus } = store.state;
    const slot = active ?? "A"; // a new project has no option: the engine offers starters for A, which creates it
    if (skipped.has(slot) || !optionIsEmpty(doc, slot)) {
      token += 1; shown = null;
      if (current.offer) set({ offer: null });
      return;
    }
    const made = `${slot}:${Object.hasOwn(doc.options, slot)}`; // "create A" and "fill A" are different offers
    if (made === shown) return;
    token += 1; shown = null;
    if (current.offer) set({ offer: null });
    if (saveStatus !== "saved") return; // asked again when the save lands
    shown = made;
    const mine = token;
    fetchFor(slot).then(
      (offer) => { if (mine === token) set({ offer: offer.offered ? offer : null, failed: false }); },
      (error) => { console.error("starters unavailable", error); if (mine === token) shown = null; },
    );
  };
  const stop = store.subscribe(refresh);
  refresh();
  return {
    state: () => current,
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    use(starter) {
      try {
        applyStarter(store, starter, deps);
      } catch (error) {
        console.error("starter refused", error);
        token += 1; shown = null;
        set({ offer: null, failed: true });
      }
    },
    skip() { skipped.add(store.state.active ?? "A"); refresh(); },
    dispose() { stop(); listeners.clear(); },
  };
}
