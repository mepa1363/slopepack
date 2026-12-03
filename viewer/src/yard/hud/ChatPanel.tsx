// ChatPanel (UI guide §5.17): "Describe a change". Hidden, with the reason, when chat is off. A reply
// the server proposes shows as a summary card with Accept and Reject; the ghost itself is drawn by the
// scene from `ChatSession.ghost`. Words come from copy.ts; the reply text is built by the engine.
import { Show, createSignal } from "solid-js";
import * as copy from "./copy.ts";
import type { Ghost, Proposal } from "./chat-model.ts";

export function ChatPanel(props: {
  visible: boolean;
  reason: string | null;
  hasOption: boolean;
  proposal: Proposal | null;
  ghost: Ghost | null;
  problem: string | null;
  disclosure?: { sends: string[]; notSent: string[] };
  onSend: (message: string, acknowledged: boolean) => void;
  onAccept: () => void;
  onReject: () => void;
}) {
  const [text, setText] = createSignal("");
  const [agreed, setAgreed] = createSignal(false);
  const canSend = () => props.visible && props.hasOption && agreed() && text().trim().length > 0 && props.proposal === null;
  return (
    <Show when={props.visible} fallback={<p class="muted small" role="status">{props.reason ?? copy.chatOff}</p>}>
      <section class="yard-chat" aria-label={copy.chatTitle}>
        <h2>{copy.chatTitle}</h2>
        <Show when={props.disclosure}>{(d) => (
          <details class="small"><summary>{copy.chatWhatIsSent}</summary>
            <ul>{d().sends.map((s) => <li>{s}</li>)}</ul><ul>{d().notSent.map((s) => <li>{s}</li>)}</ul></details>
        )}</Show>
        <label class="small"><input type="checkbox" checked={agreed()} onChange={(e) => setAgreed(e.currentTarget.checked)} /> {copy.chatConsent}</label>
        <textarea rows="2" maxlength={1000} aria-label={copy.chatPlaceholder} placeholder={copy.chatPlaceholder}
          value={text()} onInput={(e) => setText(e.currentTarget.value)} />
        <button type="button" disabled={!canSend()} onClick={() => props.onSend(text().trim(), agreed())}>{copy.chatSend}</button>
        <Show when={!props.hasOption}><p class="muted small">{copy.chatChooseOption}</p></Show>
        <Show when={props.problem}><p class="warning small" role="alert">{props.problem}</p></Show>
        <Show when={props.proposal}>{(p) => (
          <div class="chat-pending" role="group" aria-label={copy.chatTitle}>
            <p>{p().text}</p>
            <Show when={props.ghost}>{(g) => <p class="small">{copy.chatPending(g().added.length, g().changed.length, g().removed.length)} {copy.chatGhostNote}</p>}</Show>
            <button type="button" onClick={() => props.onAccept()}>{copy.chatAccept}</button>
            <button type="button" onClick={() => props.onReject()}>{copy.chatReject}</button>
          </div>
        )}</Show>
      </section>
    </Show>
  );
}
