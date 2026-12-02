// The chat panel: "Describe a change". The homeowner's text becomes typed edits that the engine
// grounds and checks (ADR 0025). Every reply shown here is built by the engine; this module shows
// text, it computes nothing. No three.js import.
import type { WorkspaceContext } from "./context";
import type { ChatStatus, Slot } from "./types";
import { action, el, json, remember, store } from "./ui";

const SUGGESTIONS = ["Plant a privacy hedge", "Add a fire pit next to the deck"];

export function chatPanel(ctx: WorkspaceContext, slot: Slot | null): HTMLElement {
  const host = el("section", "chat-panel", el("h2", "", "Describe"));
  const key = `sp-chat-consent-${ctx.project.id}`;
  const body = el("div", "chat-body", el("p", "muted small", "Loading chat…"));
  host.append(body);
  void json<ChatStatus>(`/projects/${ctx.project.id}/chat`).then(status => render(status), () => {
    body.replaceChildren(el("p", "muted small", "Chat is not available right now."));
  });

  function render(status: ChatStatus) {
    const log = el("div", "chat-log", ...status.log.filter(e => e.option === slot).slice(-6).flatMap(e => [
      el("div", "chat-user", e.message),
      el("div", `chat-reply ${e.outcome}`, el("span", `chip ${e.outcome}`, e.outcome), ` ${e.text}`),
    ]));
    const consent = el("input"); consent.type = "checkbox"; consent.checked = store<boolean>(key, false);
    consent.addEventListener("change", () => { remember(key, consent.checked); sync(); });
    const text = el("textarea"); text.rows = 2; text.maxLength = 1000; text.placeholder = "Describe a change";
    text.setAttribute("aria-label", "Describe a change");
    const send = action("Send", () => {
      const message = text.value.trim();
      if (message && slot) void ctx.run("/chat", { message, option: slot, acknowledged: consent.checked });
    });
    const sync = () => { send.disabled = !status.available || !slot || !consent.checked; };
    const chips = SUGGESTIONS.map(s => action(s, () => { text.value = s; text.focus(); }, "quiet"));
    body.replaceChildren(
      log,
      el("details", "chat-disclosure", el("summary", "", "What is sent"),
        el("p", "small", `Your message goes to Anthropic (${status.model}) to be read as an edit. Sent:`),
        el("ul", "small", ...status.sends.map(s => el("li", "", s))),
        el("p", "small", "Not sent:"), el("ul", "small", ...status.not_sent.map(s => el("li", "", s)))),
      el("label", "small chat-consent", consent, " Send my message to Anthropic to read it"),
      text, el("div", "button-row", send, ...chips),
      ...(!status.available ? [el("p", "warning small", status.reason ?? "Chat is off.")]
        : !slot ? [el("p", "muted small", "Choose an option first.")] : []));
    sync();
  }
  return host;
}
