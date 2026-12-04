// M7-02: the Make it real panel as a pure state machine (UI doc 5.16). The Solid panel only draws it.
// An AI picture is an impression, never a plan: it carries the watermark and the `illustrative` role.

/** The pass capture refused with a reason fit to show; nothing was sent. */
export class PassRefusal extends Error {}

export interface PriceInfo {
  requestSha256: string;
  priceMicrousd: number;
  picturesLeft: number;
}

export type MakeItRealState =
  | { name: "idle" }
  | { name: "confirm"; info: PriceInfo }
  | { name: "making"; info: PriceInfo }
  | { name: "done"; info: PriceInfo; image: string }
  | { name: "error"; info: PriceInfo; reason: string };

export type MakeItRealEvent =
  | { type: "open"; info: PriceInfo }
  | { type: "cancel" }
  | { type: "start" }
  | { type: "result"; image: string }
  | { type: "fail"; reason: string }
  | { type: "again" }
  | { type: "optionChanged" };

export const initial: MakeItRealState = { name: "idle" };

/** The next state. An event with no arrow from the current state returns the same object. */
export function reduce(state: MakeItRealState, event: MakeItRealEvent): MakeItRealState {
  if (event.type === "optionChanged") return initial;
  switch (state.name) {
    case "idle":
      return event.type === "open" ? { name: "confirm", info: event.info } : state;
    case "confirm":
      if (event.type === "cancel") return initial;
      return event.type === "start" ? { name: "making", info: state.info } : state;
    case "making":
      if (event.type === "result") return { name: "done", info: state.info, image: event.image };
      return event.type === "fail" ? { name: "error", info: state.info, reason: event.reason } : state;
    case "done":
    case "error":
      return event.type === "again" ? { name: "confirm", info: state.info } : state;
  }
}

/** Microdollars as the price the confirm panel shows. */
export function priceText(microusd: number): string {
  if (microusd <= 0) return "free";
  if (microusd < 10_000) return "less than $0.01";
  return `$${(Math.ceil(microusd / 10_000) / 100).toFixed(2)}`; // a price cap rounds up
}
