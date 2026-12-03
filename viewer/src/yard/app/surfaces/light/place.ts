// Where the lot is, for the sun only. The pack origin is EPSG:2955 metres; any other system is refused
// rather than guessed (the same rule as the Studio's sun, scene3d.ts).
import { utm11nToLatLon } from "../../../render/utm.ts";
import type { LightApi } from "./env.ts";

export interface PackOrigin { crs: string; e: number; n: number }
export interface SunPlace { latitude: number; longitude: number }

export function sunPlace(origin: PackOrigin): SunPlace | { reason: string } {
  if (origin.crs !== "EPSG:2955") return { reason: `unsupported coordinate system ${origin.crs}` };
  return utm11nToLatLon(origin.e, origin.n);
}

/** The lot's origin from the project's current preview (`pack.json`), as the Studio reads it. */
export async function loadPlace(api: LightApi): Promise<SunPlace | { reason: string }> {
  const project = (await (await api.get("")).json()) as { preview_id?: string };
  const prefix = project.preview_id ? `artifacts/${project.preview_id}/` : "artifacts/";
  const pack = (await (await api.get(`${prefix}pack.json`)).json()) as { origin?: PackOrigin };
  if (!pack.origin) return { reason: "the pack has no origin" };
  return sunPlace(pack.origin);
}
