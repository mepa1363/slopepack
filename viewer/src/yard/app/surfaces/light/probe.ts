// The example surface's last ground pick, shared by its tool and its panel (a Solid signal).
import { createSignal } from "solid-js";
import type { GroundPoint } from "../../ground.ts";

export const [lastPick, setLastPick] = createSignal<GroundPoint | null>(null);
