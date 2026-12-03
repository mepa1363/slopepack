// Its own worker for the sun-hours map, so a long run never blocks the grading previews on kernel.worker.ts.
import { bindKernel, type PortLike } from "../kernel/handler.ts";

bindKernel(self as unknown as PortLike);
