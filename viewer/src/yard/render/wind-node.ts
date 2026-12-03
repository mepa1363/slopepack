// The wind field of wind.ts as TSL nodes. Import only from lazy chunks (it loads three/tsl).
import type { Node } from "three/webgpu";
import { Fn, sin, uniform, vec2, vec3 } from "three/tsl";
import { WIND_DEFAULT } from "./wind.ts";

/** Update `time.value` from loop.ambientMs each frame, so the wind freezes with the loop when idle. */
export const windUniforms = {
  time: uniform(0),
  strength: uniform(WIND_DEFAULT.strength),
};

const dirLen = Math.hypot(WIND_DEFAULT.dirX, WIND_DEFAULT.dirZ) || 1;
const dir = vec2(WIND_DEFAULT.dirX / dirLen, WIND_DEFAULT.dirZ / dirLen);

/** Offset (x, 0, z) to add to a vertex at ground position `base` (world x, y, z); scaled by heightFrac 0..1 so roots stay put. */
export const windOffset = Fn(([base, heightFrac]: [Node<"vec3">, Node<"float">]) => {
  const u = base.x.mul(dir.x).add(base.z.mul(dir.y));
  const s = sin(u.mul(WIND_DEFAULT.k1).sub(windUniforms.time.mul(WIND_DEFAULT.w1))).mul(WIND_DEFAULT.a1)
    .add(sin(u.mul(WIND_DEFAULT.k2).sub(windUniforms.time.mul(WIND_DEFAULT.w2))).mul(WIND_DEFAULT.a2));
  const f = s.mul(windUniforms.strength).mul(heightFrac);
  return vec3(f.mul(dir.x), 0, f.mul(dir.y));
});
// Known limit: `time` is raw ms in float32; on a mediump GPU the phase loses accuracy after ~17 min awake.
// If a device shows steppy sway, upload the two phases reduced mod 2*pi instead.
