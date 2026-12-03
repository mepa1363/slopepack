// Binding only: the protocol lives in kernel/solids-handler.ts. The manifold WASM is imported lazily by
// kernel/solids.ts, so it is fetched on the first solid request and not before.
import { bindSolids } from "../kernel/solids-handler.ts";
import type { PortLike } from "../kernel/handler.ts";

bindSolids(self as unknown as PortLike);
