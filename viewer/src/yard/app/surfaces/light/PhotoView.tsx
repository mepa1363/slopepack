// The photo with its matched spots and, once the engine says the pose is inferred, the design drawn over it
// (M7-03, ADR 0026). The status comes only from `overlayModel`; with fewer than five spots, or an answer that
// is not `inferred`, nothing is drawn. The picture is an illustration and says so.
import { createSignal, For, onSettled, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { heldOutText, overlayModel, type OverlayModel, type PoseResponse } from "../../../hud/photo-overlay.ts";
import { canSolve, MIN_PAIRS, photoPixel, poseBody, type PairState } from "../../../hud/photo-pairing.ts";
import type { AppContext } from "../../surface.ts";
import type { LightApi } from "./env.ts";
import { pairingFor } from "./pairing.ts";
import { solvePose, type PhotoInfo } from "./photo-client.ts";
import { PAIR_TOOL } from "./tools.ts";

export function PhotoView(props: { api: LightApi; ctx: AppContext; photo: PhotoInfo }) {
  const session = pairingFor(props.ctx.store);
  const [src, setSrc] = createSignal("");
  const [pairs, setPairs] = createSignal<PairState>(session.state());
  const [off, setOff] = createSignal(session.offGround());
  const [response, setResponse] = createSignal<PoseResponse | null>(null);
  const [failed, setFailed] = createSignal(false);
  const [busy, setBusy] = createSignal(false);
  const [active, setActive] = createSignal(props.ctx.store.state.active);
  let gone = false;
  session.send({ type: "clear" });
  setPairs(session.state());
  onSettled(() => {
    let seen = props.ctx.store.state.doc;
    const stopStore = props.ctx.store.subscribe(() => {
      const state = props.ctx.store.state;
      setActive(state.active);
      if (state.doc !== seen) { seen = state.doc; setResponse(null); } // a changed design or option: the old overlay is stale
    });
    const stop = session.subscribe(() => { setPairs(session.state()); setOff(session.offGround()); setResponse(null); });
    void props.api.get(`photos/${props.photo.id}.jpg`).then(async (reply) => {
      if (!reply.ok || gone) return;
      const blob = await reply.blob();
      if (!gone) setSrc(URL.createObjectURL(blob)); // not after the view went away: nothing would revoke it
    }).catch((error) => console.warn("the photo could not be shown", error));
    return () => { gone = true; stop(); stopStore(); if (src() !== "") URL.revokeObjectURL(src()); session.send({ type: "clear" }); if (props.ctx.store.state.tool === PAIR_TOOL) props.ctx.store.setTool(null); };
  });
  const model = (): OverlayModel | null => { const r = response(); return r === null ? null : overlayModel(r); };
  const tap = (e: MouseEvent & { currentTarget: SVGSVGElement }): void => {
    const hit = photoPixel(e, e.currentTarget.getBoundingClientRect(), props.photo);
    if (!hit) return;
    session.send({ type: "photo", u: hit.u, v: hit.v });
    props.ctx.store.setTool(PAIR_TOOL);
  };
  const match = async (): Promise<void> => {
    const option = active();
    if (busy() || option === null || !canSolve(pairs())) return;
    setBusy(true);
    setFailed(false);
    try { setResponse(await solvePose(props.api, props.photo.id, poseBody(option, pairs().pairs))); }
    catch (error) { console.warn("photo match failed", error); setFailed(true); setResponse(null); }
    finally { setBusy(false); }
  };
  const w = props.photo.width_px, h = props.photo.height_px;
  const r = Math.max(w, h) / 90;
  return (
    <div data-photo-view data-pairs={pairs().pairs.length} data-pose-status={model()?.status ?? "unknown"}>
      <div style={{ position: "relative" }}>
        <img src={src()} alt={copy.photoOverlayAlt} style={{ width: "100%", display: "block", "image-orientation": "none" }} />
        <svg viewBox={`0 0 ${w} ${h}`} style={{ position: "absolute", inset: "0", width: "100%", height: "100%", cursor: "crosshair" }} onClick={tap}>
          <For each={model()?.paths ?? []}>{(p) => <path d={p.d} fill="none" stroke="#fff" stroke-width={r / 3} data-photo-line={p.kind} />}</For>
          <For each={pairs().pairs}>{(p, i) => (<g><circle cx={p.u} cy={p.v} r={r} fill="none" stroke="#e8590c" stroke-width={r / 4} /><text x={p.u + r} y={p.v - r} font-size={String(r * 2)} fill="#e8590c">{i() + 1}</text></g>)}</For>
          <Show when={pairs().pending} keyed>{(p) => <circle cx={p.u} cy={p.v} r={r} fill="#e8590c" />}</Show>
        </svg>
      </div>
      <p role="status">{pairs().pending !== null ? copy.photoPairPrompt : copy.photoPairNext} {copy.photoPairCount(pairs().pairs.length, MIN_PAIRS)}</p>
      <Show when={pairs().pairs.length === 0 && pairs().pending === null}><p class="muted small">{copy.photoNeedsPoints}</p></Show>
      <Show when={off()}><p role="status">{copy.photoPairOffGround}</p></Show>
      <button type="button" disabled={pairs().pairs.length === 0 && pairs().pending === null} onClick={() => { session.send({ type: "undo" }); props.ctx.store.setTool(null); }}>{copy.photoUndoPoint}</button>
      <button type="button" disabled={!canSolve(pairs()) || busy() || active() === null} onClick={() => void match()}>{busy() ? copy.photoMatching : copy.photoMatch}</button>
      <Show when={active() === null}><p role="status">{copy.photoNeedsOption}</p></Show>
      <Show when={failed()}><p role="status">{copy.photoMatchFailed}</p></Show>
      <Show when={model()} keyed>
        {(m) => m.status === "inferred"
          ? <p><span class="badge">{m.pill}</span> {heldOutText(response()!) ?? ""}</p>
          : <p data-reason><span class="badge">{copy.photoStatusUnknown}</span> {m.reason}</p>}
      </Show>
    </div>
  );
}
