// The photo upload (M7-03, ADR 0026): the engine reads the EXIF intrinsics. The pose solve needs matched points
// on the photo and the model, which need the 3D ground; with none, the status stays unknown and no pose call is made.
import type { LightApi } from "./env.ts";

export interface PhotoInfo {
  id: string;
  width_px: number;
  height_px: number;
  focal_px: number | null;
  ultra_wide: boolean;
}

export async function uploadPhoto(api: LightApi, bytes: ArrayBuffer): Promise<PhotoInfo> {
  const reply = await api.post("photos", bytes, "image/jpeg");
  const body = (await reply.json().catch(() => null)) as (PhotoInfo & { message?: string }) | null;
  if (!reply.ok || body === null) throw new Error(body?.message ?? `upload failed (${reply.status})`);
  return body;
}
