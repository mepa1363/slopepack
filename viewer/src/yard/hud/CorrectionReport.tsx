// The drawing review in the Yard look: what the engine changed, in its own words, and the choice between
// the cleaned shape and the raw stroke. Draws what correction-report-model.ts returns.
import { For, Show } from "solid-js";
import * as copy from "./copy.ts";
import { reportModel, type ReportInput } from "./correction-report-model.ts";

export function CorrectionReport(props: { preview: ReportInput; cleanup: boolean; busy?: boolean; onCleanup: (cleanup: boolean) => void }) {
  const model = () => reportModel(props.preview);
  return (
    <section class="correction-report" aria-label={copy.drawReview}>
      <p class="correction-headline">{model().headline}</p>
      <Show when={model().noChanges}>{(text) => <p class="correction-quiet">{text()}</p>}</Show>
      <Show when={model().changes.length > 0}>
        <ul class="correction-changes" aria-label={copy.drawChanges}>
          <For each={model().changes}>{(words) => <li>{words}</li>}</For>
        </ul>
      </Show>
      <For each={model().flags}>{(flag) => <p class="correction-flag">{flag}</p>}</For>
      <div class="correction-choice" role="group" aria-label={copy.drawChoice}>
        <button type="button" aria-pressed={props.cleanup ? "true" : "false"} disabled={props.busy} onClick={() => props.onCleanup(true)}>{copy.drawUseCleaned}</button>
        <button type="button" aria-pressed={props.cleanup ? "false" : "true"} disabled={props.busy} onClick={() => props.onCleanup(false)}>{copy.drawKeepStroke}</button>
      </div>
      <p class="correction-quiet">{model().canBe}</p>
    </section>
  );
}
