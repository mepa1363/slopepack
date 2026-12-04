// The photo overlay (M7-03, ADR 0026): add a photo, read its lens from EXIF, match spots on the photo to spots on
// the 3D ground (PhotoView) and draw the design over it only when the engine says the pose is inferred.
// Nothing here invents a status.
import { createSignal, Show } from "solid-js";
import * as copy from "../../../hud/copy.ts";
import type { AppContext } from "../../surface.ts";
import type { LightApi } from "./env.ts";
import { PhotoView } from "./PhotoView.tsx";
import { uploadPhoto, type PhotoInfo } from "./photo-client.ts";

export function PhotoPanel(props: { api: LightApi; ctx: AppContext }) {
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
            <PhotoView api={props.api} ctx={props.ctx} photo={photo} />
          </div>
        )}
      </Show>
    </section>
  );
}
