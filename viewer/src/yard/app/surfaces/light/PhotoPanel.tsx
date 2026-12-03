// The photo overlay's first step (M7-03, ADR 0026): add a photo, read its lens from EXIF. Drawing the design over it
// needs matched points on the model, which need the 3D ground; until the app offers it the status stays
// unknown and no overlay is drawn. Nothing here invents a status.
import { createSignal, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import type { LightApi } from "./env.ts";
import { uploadPhoto, type PhotoInfo } from "./photo-client.ts";

export function PhotoPanel(props: { api: LightApi }) {
  const [info, setInfo] = createSignal<PhotoInfo | null>(null);
  const [error, setError] = createSignal("");
  const pick = async (file: File | undefined): Promise<void> => {
    if (!file) return;
    setError("");
    try {
      setInfo(await uploadPhoto(props.api, await file.arrayBuffer()));
    } catch {
      setInfo(null);
      setError(copy.photoNotUsable);
    }
  };
  return (
    <section class="light-photo" aria-label={copy.photoTitle}>
      <h3>{copy.photoTitle}</h3>
      <label>
        {copy.photoAdd}
        <input type="file" accept="image/jpeg" onChange={(e) => void pick(e.currentTarget.files?.[0])} />
      </label>
      <Show when={error() !== ""}><p role="status">{error()}</p></Show>
      <Show when={info()} keyed>
        {(photo) => (
          <div data-photo={photo.id}>
            <p data-focal>{photo.focal_px === null ? copy.photoFocalUnknown : copy.photoFocal(String(Math.round(photo.focal_px)))}</p>
            <Show when={photo.ultra_wide}><p>{copy.photoUltraWide}</p></Show>
            <p data-pose-status="unknown"><span class="badge">{copy.photoStatusUnknown}</span> {copy.photoNeedsPoints}</p>
          </div>
        )}
      </Show>
    </section>
  );
}
