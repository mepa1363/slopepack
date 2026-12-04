// Photo point pairing (M7-03, ADR 0026), pure: a click on the photo, then the matching click on the 3D ground.
// The engine solves the pose from at least five pairs; this module only collects them and builds the request.
export const MIN_PAIRS = 5;

export interface PhotoSize { width_px: number; height_px: number }
export interface Rect { left: number; top: number; width: number; height: number }
export interface Pair { u: number; v: number; /** EPSG:2955 east, north and CGVD2013 height (m). */ point: [number, number, number] }
export interface PairState { pending: { u: number; v: number } | null; pairs: Pair[] }
export type PairEvent =
  | { type: "photo"; u: number; v: number }
  | { type: "model"; point: [number, number, number] }
  | { type: "undo" }
  | { type: "clear" };

export const initialPairs: PairState = { pending: null, pairs: [] };

/** A client click on the shown photo as a pixel of the photo itself; null outside the picture. */
export function photoPixel(e: { clientX: number; clientY: number }, rect: Rect, photo: PhotoSize): { u: number; v: number } | null {
  const fx = (e.clientX - rect.left) / rect.width;
  const fy = (e.clientY - rect.top) / rect.height;
  if (!(fx >= 0 && fx <= 1 && fy >= 0 && fy <= 1)) return null;
  return { u: fx * photo.width_px, v: fy * photo.height_px };
}

/** A ground pick (`h` above the pack origin) as the engine's projected point. */
export function modelPoint(g: { east: number; north: number; h: number }, originH: number): [number, number, number] {
  return [g.east, g.north, g.h + originH];
}

/** The next state. A model point with no photo point pending returns the same object. */
export function reducePairs(state: PairState, event: PairEvent): PairState {
  switch (event.type) {
    case "photo": return { ...state, pending: { u: event.u, v: event.v } };
    case "model":
      return state.pending === null ? state : { pending: null, pairs: [...state.pairs, { ...state.pending, point: event.point }] };
    case "undo":
      if (state.pending !== null) return { ...state, pending: null };
      return state.pairs.length === 0 ? state : { pending: null, pairs: state.pairs.slice(0, -1) };
    case "clear": return initialPairs;
  }
}

export const canSolve = (state: PairState): boolean => state.pairs.length >= MIN_PAIRS;

export function poseBody(option: string, pairs: readonly Pair[]): string {
  return JSON.stringify({ option, pairs: pairs.map(({ u, v, point }) => ({ u, v, point })) });
}
