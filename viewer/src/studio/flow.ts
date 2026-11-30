// Guided flow: which single action should the user take next, and how to recover from a failure.
// Pure functions only. This module must not import scene3d (the three.js chunk stays lazy).
import type { Checks, Delivery, DraftState, Project } from "./types";

export type StepName = "Site" | "Design" | "Compare" | "Deliver";
export type Place = StepName | "Projects" | "Capture";

export type NextKind = "new" | "setup" | "adopt" | "start" | "check" | "standard" | "pack" | "download";
export interface NextAction {
  kind: NextKind;
  label: string;
  /** The screen the action opens, or null when the action runs where the user already is. */
  target: Place | null;
  /** True when the action needs a form on its target screen; that screen's own button then leads. */
  needsForm: boolean;
}

export interface FlowState {
  project?: Project;
  draft?: DraftState;
  checks?: Checks;
  /** null when the delivery list could not be read. */
  deliveries?: Delivery[] | null;
}

const ACTIONS: Record<NextKind, NextAction> = {
  new: { kind: "new", label: "New project", target: "Projects", needsForm: true },
  setup: { kind: "setup", label: "Finish setup", target: "Projects", needsForm: true },
  adopt: { kind: "adopt", label: "Prepare for Studio", target: null, needsForm: false },
  start: { kind: "start", label: "Start a design", target: "Design", needsForm: true },
  check: { kind: "check", label: "Run checks", target: null, needsForm: false },
  standard: { kind: "standard", label: "Use standard terrain", target: null, needsForm: false },
  pack: { kind: "pack", label: "Create client pack", target: "Deliver", needsForm: true },
  download: { kind: "download", label: "Download client pack", target: null, needsForm: false },
};

export function nextAction(state: FlowState): NextAction {
  const { project, draft, checks, deliveries } = state;
  if (!project) return ACTIONS.new;
  if (!project.ready) return ACTIONS.setup;
  if (project.needs_adopt) return ACTIONS.adopt;
  // Scan-refined terrain cannot be shared, so the guided path is back to standard terrain.
  // This comes before the design rules so the primary action is never a control that is disabled downstream.
  if (project.surface === "fused") return ACTIONS.standard;
  const designed = project.option_count > 0 || Object.keys(draft?.draft.options ?? {}).length > 0;
  if (!designed) return ACTIONS.start;
  if (checks?.status !== "current") return ACTIONS.check;
  if (!deliveries?.some(delivery => delivery.current)) return ACTIONS.pack;
  return ACTIONS.download;
}

/** The newest current delivery, which "Download client pack" fetches. */
export function latestDelivery(deliveries: Delivery[]): Delivery | undefined {
  return deliveries.filter(delivery => delivery.current)
    .sort((a, b) => Date.parse(b.generated) - Date.parse(a.generated))[0];
}

/** Actions that the Deliver screen carries on its own button (the newest pack, or leaving scan-refined terrain). */
const OWNED_BY_DELIVER: NextKind[] = ["download", "standard"];

/** True when the header button would duplicate the button already shown on the screen. */
export function hiddenInHeader(action: NextAction, place: Place): boolean {
  return (action.needsForm && action.target === place) || (place === "Deliver" && OWNED_BY_DELIVER.includes(action.kind));
}

export type RecoveryKind = "check" | "base-surface" | "open-capture" | "adopt" | "rebuild" | "show-issue";
export interface Recovery { kind: RecoveryKind; label: string; feature?: string }
export interface RecoveryContext { needsAdopt: boolean; issueFeature?: string }

/** The one button that can fix a failure with this error code, or null when the user can do nothing. */
export function recovery(code: string, context: RecoveryContext): Recovery | null {
  switch (code) {
    case "stale_checks": return { kind: "check", label: "Run checks" };
    case "private_scan": return { kind: "base-surface", label: "Use standard terrain" };
    case "dem_path": return { kind: "open-capture", label: "Open Improve terrain" };
    case "stale_surface": return context.needsAdopt
      ? { kind: "adopt", label: "Prepare for Studio" }
      : { kind: "rebuild", label: "Rebuild terrain" };
    default:
      return context.issueFeature ? { kind: "show-issue", label: "Show in Design", feature: context.issueFeature } : null;
  }
}
