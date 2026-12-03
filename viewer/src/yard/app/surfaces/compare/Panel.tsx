// The compare verb's panel (SURF-compare): Compare (two plan views with one shared camera, and the
// engine's totals), the history strip and chat. Words: hud/copy.ts. Numbers: the engine's, by reference.
import { For, Show, createSignal, onCleanup } from "solid-js";
import "./compare.css";
import * as copy from "../../../hud/copy.ts";
import { Compare } from "../../../hud/Compare.tsx";
import { ChatPanel } from "../../../hud/ChatPanel.tsx";
import { HistoryStrip } from "../../../hud/HistoryStrip.tsx";
import { chatVisibility, type Proposal } from "../../../hud/chat-model.ts";
import { compareRows } from "../../../hud/compare-model.ts";
import { timeline } from "../../../hud/history-model.ts";
import { ribbonTabs } from "../../../hud/options-model.ts";
import type { AppContext } from "../../surface.ts";
import { activeProjectId, projectApi, type ChatStatus, type ChecksReply } from "./api.ts";
import { stateFor } from "./compare-state.ts";
import { panBy, planOrigin, planRings, poseToViewBox, ringsToPath, zoomBy } from "./plan.ts";
import type { Pose } from "../../../hud/camera-link.ts";

const ASPECT = 4 / 3;
const SVG = "http://www.w3.org/2000/svg";

export function Panel(props: { ctx: AppContext }) {
  const { store } = props.ctx;
  const st = stateFor(store);
  const projectId = activeProjectId(localStorage);
  const api = projectApi({
    fetchImpl: (url, init) => fetch(url, init),
    projectId: projectId ?? "",
    headers: { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" },
  });
  const [tick, setTick] = createSignal(0);
  const bump = (): void => { setTick((n) => n + 1); };
  onCleanup(store.subscribe(bump));
  onCleanup(st.subscribe(bump));
  let disposed = false; // a reply that arrives after the panel is gone must not bring the ghost back
  onCleanup(() => { disposed = true; st.leave(); });

  const tabs = () => { tick(); return ribbonTabs(store.state.doc, null); };
  const [leftPick, setLeft] = createSignal<string | null>(null);
  const [rightPick, setRight] = createSignal<string | null>(null);
  const left = () => leftPick() ?? tabs()[0]?.letter ?? null;
  const right = () => rightPick() ?? tabs()[1]?.letter ?? null;
  // Same letters and names give the same array, so the cards (and their cameras) are not rebuilt on every change.
  let lastSlots: { letter: string; name: string }[] = [];
  const slots = () => {
    const next = [left(), right()].flatMap((letter) => {
      const tab = tabs().find((t) => t.letter === letter);
      return tab ? [{ letter: tab.letter as string, name: tab.name }] : [];
    });
    const same = next.length === lastSlots.length && next.every((n, i) => n.letter === lastSlots[i]!.letter && n.name === lastSlots[i]!.name);
    if (!same) lastSlots = next;
    return lastSlots;
  };

  // Engine numbers (checks.json): loaded once, and again after an accepted change.
  const [checks, setChecks] = createSignal<ChecksReply | null>(null);
  const [checksFailed, setChecksFailed] = createSignal(false);
  let checksSeq = 0;
  const loadChecks = (): void => {
    const mine = ++checksSeq; // an older reply never replaces a newer one
    api.checks().then((reply) => {
      if (mine !== checksSeq || disposed) return;
      setChecks(reply);
      setChecksFailed(false);
    }, () => { if (mine === checksSeq && !disposed) setChecksFailed(true); });
  };
  loadChecks();
  const rows = () => {
    const reply = checks();
    const names = slots().map((s) => s.letter);
    if (!reply?.document || names.length < 2) return { rows: [], note: reply === null ? null : copy.compareChecksMissing };
    try {
      return { rows: compareRows(reply.document, names), note: reply.status === "stale" ? copy.compareChecksStale : null };
    } catch (error) {
      return { rows: [], note: (error as Error).message };
    }
  };

  // Plan views with one shared camera.
  const defaultPose = (): Pose => {
    const doc = store.state.doc;
    const origin = planOrigin(doc);
    let far = 0;
    for (const s of slots()) for (const ring of planRings(doc, s.letter, origin)) for (const [x, y] of ring) far = Math.max(far, Math.abs(x), Math.abs(y));
    return { position: [0, Math.max(8, far * 1.3), 0], target: [0, 0, 0] };
  };
  const stops = new Map<HTMLElement, () => void>();
  const mountView = (letter: string, el: HTMLElement): void => {
    // A card that left the page (its option changed) releases its listeners and its camera link.
    queueMicrotask(() => {
      for (const [old, stop] of stops) if (!old.isConnected) { stop(); stops.delete(old); }
    });
    const svg = document.createElementNS(SVG, "svg");
    const path = document.createElementNS(SVG, "path");
    svg.append(path);
    el.replaceChildren(svg);
    const pose = (): Pose => st.link.current ?? defaultPose();
    const paint = (): void => {
      const doc = store.state.doc;
      path.setAttribute("d", ringsToPath(planRings(doc, letter, planOrigin(doc))));
      svg.setAttribute("viewBox", poseToViewBox(pose(), ASPECT));
    };
    paint();
    const unlink = st.link.add(letter, (p) => svg.setAttribute("viewBox", poseToViewBox(p, ASPECT)));
    const unsub = store.subscribe(paint);
    let last: { x: number; y: number } | null = null;
    const metresPerPixel = (): number => (2 * (pose().position[1] - pose().target[1]) * ASPECT) / Math.max(1, el.clientWidth);
    const onDown = (e: PointerEvent): void => { last = { x: e.clientX, y: e.clientY }; el.setPointerCapture(e.pointerId); };
    const onMove = (e: PointerEvent): void => {
      if (last === null) return;
      const k = metresPerPixel();
      const next = panBy(pose(), -(e.clientX - last.x) * k, -(e.clientY - last.y) * k);
      last = { x: e.clientX, y: e.clientY };
      svg.setAttribute("viewBox", poseToViewBox(next, ASPECT));
      st.link.moved(letter, next);
    };
    const onUp = (): void => { last = null; };
    const onWheel = (e: WheelEvent): void => {
      e.preventDefault();
      const next = zoomBy(pose(), e.deltaY > 0 ? 1.1 : 1 / 1.1);
      svg.setAttribute("viewBox", poseToViewBox(next, ASPECT));
      st.link.moved(letter, next);
    };
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointercancel", onUp);
    el.addEventListener("wheel", onWheel, { passive: false });
    stops.set(el, () => {
      unlink(); unsub();
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("pointercancel", onUp);
      el.removeEventListener("wheel", onWheel);
    });
  };
  onCleanup(() => { for (const stop of stops.values()) stop(); stops.clear(); });

  // Chat.
  const [status, setStatus] = createSignal<ChatStatus | null>(null);
  const [statusFailed, setStatusFailed] = createSignal(false);
  api.chatStatus().then(setStatus, () => setStatusFailed(true));
  const visibility = () => {
    const s = status();
    if (s) return { ...chatVisibility(s), disclosure: { sends: s.sends, notSent: s.not_sent } };
    return { visible: false, reason: statusFailed() ? copy.chatOff : copy.chatChecking, disclosure: undefined };
  };
  const [working, setWorking] = createSignal(false);
  const [problem, setProblem] = createSignal<string | null>(null);
  const send = async (message: string, acknowledged: boolean): Promise<void> => {
    const option = left();
    if (option === null || working()) return;
    st.clearProblem();
    setProblem(null);
    setWorking(true);
    try {
      store.sync.flush();
      await store.sync.whenIdle();
      const revision = await api.revision();
      const result = await api.propose(revision, message, option, acknowledged);
      if (disposed) return;
      if ("outcome" in result && result.outcome === "proposed") st.propose(result as Proposal);
      else setProblem("problem" in result ? result.problem : result.text);
    } catch (error) {
      if (!disposed) setProblem((error as Error).message);
    } finally {
      if (!disposed) setWorking(false);
    }
  };
  const accept = (): void => { st.accept(); store.sync.whenIdle().then(loadChecks, () => { setChecksFailed(true); }); };

  // History.
  const [scrub, setScrub] = createSignal<number | null>(null);
  const dots = () => { tick(); return timeline(store.sync.history); };
  const cursor = () => { tick(); return scrub() ?? store.sync.history.cursor; };

  const pickOption = (which: "left" | "right", letter: string): void => {
    // The two views never show the same option: choosing the other view's option swaps them.
    const [a, b] = [left(), right()];
    if (which === "left") { if (letter === b) setRight(a); setLeft(letter); } else { if (letter === a) setLeft(b); setRight(letter); }
  };
  return (
    <div class="yard-compare-surface">
      <Show when={slots().length >= 2} fallback={<p class="muted small">{copy.compareNeedTwo}</p>}>
        <Show when={tabs().length > 2}>
          <div class="compare-pick">
            <For each={[["left", copy.compareLeft, left] as const, ["right", copy.compareRight, right] as const]}>{([which, label, value]) => (
              <select aria-label={label} value={value() ?? ""} onChange={(e) => pickOption(which, e.currentTarget.value)}>
                <For each={tabs()}>{(t) => <option value={t.letter}>{t.letter}. {t.name}</option>}</For>
              </select>
            )}</For>
          </div>
        </Show>
        <Compare slots={slots()} rows={rows().rows} onMountView={mountView} />
        <Show when={rows().note}>{(note) => <p class="muted small" role="status">{note()}</p>}</Show>
        <Show when={checksFailed()}><p class="warning small" role="alert">{copy.compareChecksFailed}</p></Show>
      </Show>
      <HistoryStrip dots={dots()} cursor={cursor()}
        onPreview={(k) => { setScrub(k); st.previewAt(k); }}
        onCommit={(k) => { st.commit(k); setScrub(null); }} />
      <ChatPanel visible={visibility().visible} reason={visibility().reason} hasOption={left() !== null}
        proposal={(tick(), st.pending())} ghost={(tick(), st.ghost())} problem={st.problem() ?? problem() ?? (working() ? copy.chatWorking : null)}
        disclosure={visibility().disclosure}
        onSend={(message, acknowledged) => { void send(message, acknowledged); }} onAccept={accept} onReject={() => st.reject()} />
    </div>
  );
}
