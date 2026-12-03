// Where a wall edge stands in the scene. Pure. The scene is y-up with north at -z: a point (east, north)
// local to the pack origin sits at (east, base, -north). The wall solid is built z-up, so the caller
// gives it an inner rotation.x = -PI/2 (as in testpage/cases/solids.ts).
/** The drawing thickness of a wall (m): a size to draw, not a design number. */
export const WALL_THICKNESS_M = 0.2;

export interface WallPose { position: [number, number, number]; rotationY: number; length: number }

/** The pose of the wall along a -> b (local metres), its foot at `base`. The solid is centred on the line. */
export function wallPose(a: readonly [number, number], b: readonly [number, number], base: number): WallPose {
  const de = b[0] - a[0], dn = b[1] - a[1];
  return {
    position: [(a[0] + b[0]) / 2, base, -(a[1] + b[1]) / 2],
    rotationY: Math.atan2(dn, de),
    length: Math.hypot(de, dn),
  };
}
