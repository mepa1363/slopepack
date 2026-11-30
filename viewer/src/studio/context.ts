import type { Checks, DesignIssue, Delivery, Draft, DraftState, Project, Site, Slot } from "./types";

export interface WorkspaceContext {
  project: Project;
  site: Site;
  draft: DraftState;
  checks: Checks;
  /** null when the pack list could not be read. */
  deliveries: Delivery[] | null;
  run: (path: string, payload: object, method?: string) => Promise<boolean>;
  save: (draft: Draft | null, action?: "edit" | "undo" | "redo" | "import") => Promise<boolean>;
  open: (workspace: "Site" | "Design" | "Compare" | "Deliver" | "Capture", feature?: string) => void;
  report: (message: string) => void;
  slot: Slot | null;
  option: (slot: Slot | null) => void;
  feature?: string;
  invalid: Record<string, DesignIssue[]>;
}

export type Workspace = { node: HTMLElement; dispose?: () => void };
