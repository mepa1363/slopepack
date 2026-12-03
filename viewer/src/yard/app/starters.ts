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
