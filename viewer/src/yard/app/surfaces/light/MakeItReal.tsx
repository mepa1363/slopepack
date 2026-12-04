// Make it real (M7-02, UI guide 5.16): ask, show the price, agree, make, show the picture as an impression.
// The state machine is hud/make-it-real.ts; the calls are make-real-client.ts. The picture is a view:
// it is never written to the design, and it carries the "AI impression" pill.
import { createSignal, onSettled, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import { initial, priceText, reduce, type MakeItRealEvent } from "../../../hud/make-it-real.ts";
import type { LightApi } from "./env.ts";
import { createMakeRealClient, unavailablePasses, type PassSource } from "./make-real-client.ts";

export function MakeItReal(props: { api: LightApi; passes?: PassSource; option: string | (() => string) }) {
  const [state, setState] = createSignal(initial);
  const [refusal, setRefusal] = createSignal("");
  const [agreed, setAgreed] = createSignal(false);
  const [picture, setPicture] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  let sample = 0;
  let gone = false;
  onSettled(() => () => { gone = true; revoke(); });
  const client = createMakeRealClient({
    option: props.option,
    passes: props.passes ?? unavailablePasses,
    call: async (method, path, body) => {
      const reply = method === "GET" ? await props.api.get(path) : await props.api.post(path, JSON.stringify(body));
      const json = await reply.json().catch(() => null); // a proxy's HTML error is not for the homeowner
      if (!reply.ok) throw new Error(typeof json?.message === "string" ? json.message : copy.makeRealFailed);
      if (json === null) throw new Error(copy.makeRealFailed);
      return json;
    },
  });
  const revoke = (): void => { if (picture() !== "") URL.revokeObjectURL(picture()); setPicture(""); };
  const send = (event: MakeItRealEvent): void => { setState(reduce(state(), event)); };
  const ask = async (): Promise<void> => {
    if (busy()) return;
    setBusy(true);
    setRefusal("");
    setAgreed(false);
    revoke();
    send({ type: "optionChanged" }); // back to idle first: a stale confirm, error or done state has no arrow to a new one
    try {
      const answer = await client.ask(sample);
      if (gone) return;
      if (answer.ok) send({ type: "open", info: answer.info });
      else setRefusal(answer.reason);
    } finally {
      setBusy(false);
    }
  };
  const start = async (): Promise<void> => {
    const s = state();
    if (s.name !== "confirm") return;
    send({ type: "start" });
    const made = await client.make(s.info, () => gone);
    if (gone) return;
    if (!made.ok) return send({ type: "fail", reason: made.reason });
    try {
      const reply = await props.api.get(made.image);
      if (!reply.ok) throw new Error();
      setPicture(URL.createObjectURL(await reply.blob()));
      send({ type: "result", image: made.image });
    } catch {
      send({ type: "fail", reason: copy.makeRealFailedAfterSend });
    }
  };
  return (
    <section class="light-make-real" aria-label={copy.makeItRealTitle}>
      <h3>{copy.makeItRealTitle}</h3>
      <p class="muted small">{copy.makeItRealIntro}</p>
      <Show when={state().name === "idle" || state().name === "error"}>
        <button type="button" disabled={busy()} onClick={() => { sample = 0; void ask(); }}>{copy.makeItRealAsk}</button>
      </Show>
      <Show when={refusal() !== ""}><p role="status" data-refusal>{refusal()}</p></Show>
      {(() => {
        const s = state();
        if (s.name === "confirm") {
          return (
            <div role="dialog" aria-label={copy.makeItRealTitle} class="light-confirm">
              <p data-price>{copy.makeItRealPrice(priceText(s.info.priceMicrousd), s.info.picturesLeft)}</p>
              <p class="muted small">{copy.makeRealSends}</p>
              <label><input type="checkbox" checked={agreed()} onChange={(e) => setAgreed(e.currentTarget.checked)} /> {copy.makeRealAgree}</label>
              <button type="button" disabled={!agreed()} onClick={() => void start()}>{copy.makeItRealConfirm}</button>
              <button type="button" onClick={() => send({ type: "cancel" })}>{copy.notNow}</button>
            </div>
          );
        }
        if (s.name === "making") return <p role="status">{copy.makeItRealMaking}</p>;
        if (s.name === "error") return <p role="status" data-error>{s.reason}</p>;
        if (s.name === "done") {
          return (
            <figure data-role="illustrative">
              <img src={picture()} alt={copy.makeRealImageAlt} />
              <figcaption><span class="badge">{copy.badgeAiImpression}</span></figcaption>
              <button type="button" onClick={() => { sample += 1; void ask(); }}>{copy.tryAnotherPicture}</button>
            </figure>
          );
        }
        return null;
      })()}
    </section>
  );
}
