import { decodeTerrain, inflateGzip, type Pack } from "../pack";
import { captureWorkspace } from "./capture";
import { compareWorkspace, deliverWorkspace } from "./evaluate";
import type { Workspace, WorkspaceContext } from "./context";
import { designWorkspace, siteWorkspace } from "./workspaces";
import { candidateMap } from "./spatial";
import { hiddenInHeader, latestDelivery, nextAction, recovery, type NextAction, type Place, type Recovery,
  type StepName } from "./flow";
import type { Candidate, Checks, Delivery, Draft, DraftState, Job, Project, Site, Slot } from "./types";
import type { DesignIssue } from "./types";
import { StudioRequestError, action, chip, el, field, formAction, input, json, remember, replace, request, select, showError,
  statusChip, store } from "./ui";
import { isYardUi } from "../yard/app/route";
import "./studio.css";

const STEPS: StepName[] = ["Site", "Design", "Compare", "Deliver"];
type Tab = Place;
type Lookup = { name: string; term: string };

/** Digits, spaces and dashes only: a Calgary parcel ID or roll number. Anything else is a street address. */
const PARCEL_ID = /^[0-9][0-9 -]*$/;
/** Spaces and dashes are typing aids; the stored parcel ID has neither. */
const parcelId = (term: string) => term.replace(/[ -]/g, "");

class Studio {
  readonly root = document.querySelector<HTMLElement>("#app")!;
  readonly body = el("main", "page");
  readonly header = el("header", "header");
  readonly nav = el("nav", "steps");
  readonly status = el("div", "status");
  readonly jobPanel = el("section", "job-panel");
  readonly notification = el("div", "notification");
  project?: Project;
  site?: Site;
  draft?: DraftState;
  checks?: Checks;
  projects: Project[] = [];
  /** null when the delivery list could not be read; only the Deliver step reports that. */
  deliveries: Delivery[] | null = [];
  candidates: Record<string, Candidate> = {};
  candidate?: string;
  tab: Tab = "Projects";
  workspace?: Workspace;
  lookup?: Lookup;
  currentJob?: Job;
  busy = false;
  loadFailed = false;
  connection?: "session" | "offline";
  message = "";
  selectedFeature?: string;
  invalid: Record<string, DesignIssue[]> = {};

  constructor() {
    this.status.setAttribute("role", "status");
    this.notification.setAttribute("role", "alert");
    this.nav.setAttribute("aria-label", "Workspaces");
    this.jobPanel.hidden = this.notification.hidden = true;
    this.root.append(this.header, this.nav, this.notification, this.body, this.jobPanel, this.status);
    window.addEventListener("studio:disconnected", () => this.disconnect("session"));
    document.addEventListener("click", event => {
      for (const menu of this.header.querySelectorAll<HTMLDetailsElement>("details.advanced-menu")) {
        if (!(event.target instanceof Node) || !menu.contains(event.target)) menu.open = false;
      }
    });
  }

  disconnect(kind: "session" | "offline") {
    this.connection = kind;
    this.currentJob = undefined;
    this.jobPanel.hidden = true;
    this.report("");
    this.render();
  }

  async init() {
    this.connection = undefined;
    this.loadFailed = false;
    this.report("");
    this.render();
    try {
      this.projects = await json<Project[]>("/projects");
      const last = store<{ id: string; tab: Tab } | null>("sp-active", null);
      if (last && this.projects.some(p => p.id === last.id && !p.archived)) {
        await this.openProject(last.id, last.tab === "Projects" ? undefined : last.tab);
      } else this.render();
    } catch (e) {
      if (e instanceof StudioRequestError && (e.code === "session" || e.code === "offline")) this.disconnect(e.code);
      else {
        this.loadFailed = true;
        this.render();
      }
    }
  }

  get path() { return this.project ? `/projects/${this.project.id}` : ""; }
  get slot() { return store<Slot | null>(`sp-slot-${this.project?.id}`, null); }
  set slot(value: Slot | null) { remember(`sp-slot-${this.project?.id}`, value); }

  /** Forget everything about the open project so no option count or pack state leaks into the next one. */
  clearProject() {
    this.project = undefined;
    this.site = undefined;
    this.draft = undefined;
    this.checks = undefined;
    this.deliveries = [];
  }

  /** An unreadable manifest must not block the screen. The Deliver step then shows "Pack status unknown". */
  loadDeliveries(path: string): Promise<Delivery[] | null> {
    return json<Delivery[]>(path + "/deliveries").catch((e: unknown) => {
      if (e instanceof StudioRequestError && (e.code === "session" || e.code === "offline")) throw e;
      return null;
    });
  }

  async refresh() {
    if (!this.project) return;
    const path = this.path;
    const previous = this.project;
    const project = await json<Project>(path);
    const [draft, checks, deliveries] = await Promise.all([
      json<DraftState>(path + "/draft"), json<Checks>(path + "/checks"), this.loadDeliveries(path),
    ]);
    if (project.ready && (!this.site || previous.preview_id !== project.preview_id)) {
      const prefix = path + "/artifacts/" + (project.preview_id ? project.preview_id + "/" : "");
      const pack = await json<Pack>(prefix + "pack.json");
      const compressed = pack.heightfield.encoding === "gzip";
      const bin = await (await request(prefix + (compressed ? "terrain.bin.gz" : "terrain.bin"))).arrayBuffer();
      this.site = { pack, terrain: decodeTerrain(pack, compressed ? await inflateGzip(bin) : bin) };
    }
    this.project = project;
    this.draft = draft;
    this.checks = checks;
    this.deliveries = deliveries;
  }

  async openProject(id: string, tab?: Tab) {
    try {
      this.report("");
      this.lookup = undefined;
      this.candidate = undefined;
      this.selectedFeature = undefined;
      this.invalid = {};
      this.clearProject();
      this.project = await json<Project>(`/projects/${id}`);
      await this.refresh();
      if (!this.project.ready) {
        this.lookup = { name: this.project.name, term: this.project.address || this.project.parcel_id || "" };
      }
      const jobs = await json<Job[]>(this.path + "/jobs");
      this.currentJob = jobs[0]?.state === "interrupted" ? jobs[0] : undefined;
      this.renderJob();
      this.candidates = await json<Record<string, Candidate>>(this.path + "/resolve");
      const confirmed = store<string | null>(`sp-candidate-${id}`, null);
      if (confirmed && this.candidates[confirmed]) this.candidate = confirmed;
      this.navigate(this.project.ready ? tab ?? "Site" : "Projects");
    } catch (e) { this.report(showError(e)); }
  }

  navigate(tab: Tab, selectedFeature?: string) {
    if (tab !== "Projects" && !this.project?.ready) return;
    this.tab = tab;
    this.selectedFeature = selectedFeature;
    if (this.project) remember("sp-active", { id: this.project.id, tab });
    this.report("");
    this.render();
  }

  report(message: string, fix?: Recovery | null) {
    if (this.connection) message = "";
    this.message = message;
    this.notification.hidden = !message;
    replace(this.notification, el("span", "", message),
      fix ? action(fix.label, () => void this.recover(fix), "primary") : null,
      action("Dismiss", () => this.report(""), "quiet"));
  }

  async recover(fix: Recovery) {
    switch (fix.kind) {
      case "check": await this.run("/jobs", { kind: "check" }); break;
      case "base-surface": await this.run("/active-surface", { surface: "base" }, "PUT"); break;
      case "open-capture": this.navigate("Capture"); break;
      case "adopt": await this.adopt(); break;
      case "rebuild": await this.rebuild(); break;
      case "show-issue": this.navigate("Design", fix.feature); break;
    }
  }

  async rebuild() {
    if (this.project?.surface === "fused" && !window.confirm("Rebuild the terrain from source and make it the active surface?")) return;
    await this.run("/jobs", { kind: "build" });
  }

  flow() {
    return { project: this.project, draft: this.draft, checks: this.checks, deliveries: this.deliveries };
  }

  /** Open the create form for the project that still needs setup. */
  reopenLookup() {
    const project = this.project;
    if (project && !project.ready) {
      this.lookup = { name: project.name, term: project.address || project.parcel_id || "" };
    }
    this.navigate("Projects");
  }

  async perform(next: NextAction) {
    switch (next.kind) {
      case "new": this.navigate("Projects"); break;
      case "setup": this.reopenLookup(); break;
      case "standard": await this.run("/active-surface", { surface: "base" }, "PUT"); break;
      case "start": this.navigate("Design"); break;
      case "pack": this.navigate("Deliver"); break;
      case "adopt": await this.adopt(); break;
      case "check": await this.run("/jobs", { kind: "check" }); break;
      case "download": await this.downloadLatest(); break;
    }
  }

  async downloadLatest() {
    const delivery = latestDelivery(this.deliveries ?? []);
    if (!delivery) return;
    try {
      const blob = await (await request(`${this.path}/deliveries/${delivery.id}/pack.zip`)).blob();
      const url = URL.createObjectURL(blob);
      const link = el("a");
      link.href = url;
      link.download = "slopepack-delivery.zip";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
    } catch (e) { this.fail(e); }
  }

  nextStepButton(next: NextAction): HTMLButtonElement {
    const button = action(next.label, () => void this.perform(next), "primary");
    button.dataset.nextStep = "";
    return button;
  }

  /** The step label with a status line. The line describes the button, so the button's name stays short. */
  stepStatus(step: StepName): HTMLElement {
    const project = this.project;
    const checks = this.checks;
    switch (step) {
      case "Site": return !project?.ready ? chip("neutral", "– Not built yet")
        : project.needs_adopt ? chip("warn", "! Needs preparing") : chip("ok", "✓ Terrain ready");
      case "Design": {
        const count = Object.keys(this.draft?.draft.options ?? {}).length;
        return chip("neutral", count ? `${count} option${count === 1 ? "" : "s"}` : "– No design yet");
      }
      case "Compare": return !checks || checks.status === "missing" ? statusChip("missing")
        : statusChip(checks.status, checks.revision);
      case "Deliver": {
        if (!this.deliveries) return chip("neutral", "– Pack status unknown");
        const latest = latestDelivery(this.deliveries);
        if (!project || !latest) return this.deliveries.length ? chip("warn", "! Pack out of date") : chip("neutral", "– No pack yet");
        const flags = [latest.qa_status === "failed" ? "QA failed" : "", latest.over_budget ? "over size budget" : ""].filter(Boolean);
        return flags.length ? chip("warn", `! Pack ready · revision ${project.revision} · ${flags.join(" · ")}`)
          : chip("ok", `✓ Pack ready · revision ${project.revision}`);
      }
    }
  }

  advancedMenu(project: Project): HTMLElement {
    const menu = el("details", "advanced-menu", el("summary", "", "Advanced"));
    const item = (label: string, run: () => void, disabled = false) =>
      action(label, () => { menu.open = false; run(); }, "menu-item", disabled);
    const items = el("div", "advanced-items",
      item("Improve terrain (scan, checkpoints, City DEM)", () => this.navigate("Capture")),
      item("Rebuild terrain from source", () => { void this.rebuild(); }),
      item("Load options file edited in QGIS", () => {
        if (!window.confirm("Import the saved GeoPackage as this draft? You can undo this edit.")) return;
        void this.save(null, "import").then(saved => { if (saved) this.navigate("Design"); });
      }, !this.draft?.source_options_sha));
    if (project.needs_adopt) items.append(item("Prepare for Studio", () => { void this.adopt(); }));
    menu.append(items);
    menu.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !menu.open) return;
      menu.open = false;
      menu.querySelector("summary")?.focus();
    });
    return menu;
  }

  renderHeader() {
    const project = this.connection ? undefined : this.project;
    const next = this.connection || this.loadFailed ? undefined : nextAction(this.flow());
    replace(this.header,
      action("slopepack.", () => this.navigate("Projects"), "brand"),
      el("span", "app-name", "Studio"),
      project ? action("All projects", () => this.navigate("Projects"), "all-projects") : null,
      project ? el("span", "header-project", project.name) : null,
      el("span", "status-fill"),
      project?.ready ? this.advancedMenu(project) : null,
      next && !hiddenInHeader(next, this.tab) ? this.nextStepButton(next) : null);
  }

  /** When the header hides its next step, the screen's own form button carries `data-next-step` instead. */
  markNextStep() {
    if (this.connection || this.loadFailed) return;
    const next = nextAction(this.flow());
    if (!hiddenInHeader(next, this.tab)) return;
    const form = this.body.querySelector(`[data-form-action="${next.kind}"]`);
    if (form) form.setAttribute("data-next-step", "");
    else this.header.append(this.nextStepButton(next));
  }

  renderStatus() {
    if (this.connection) return;
    const project = this.project;
    replace(this.status, el("span", "status-light"), el("span", "", this.busy ? "Working locally" : project ? "Saved locally" : "Local workspace"),
      el("span", "status-fill"), this.site ? el("span", "", "EPSG:2955 · CGVD2013 · metres") : null,
      project ? el("span", "status-rev", `Revision ${project.revision}`) : null);
  }

  render() {
    this.workspace?.dispose?.();
    this.workspace = undefined;
    const project = this.connection ? undefined : this.project;
    this.renderHeader();
    if (this.connection) {
      this.nav.replaceChildren();
      replace(this.status, el("span", "status-light"), el("span", "", "Not connected"));
      this.body.replaceChildren(this.reconnect());
      this.focusHeading();
      return;
    }
    const compareReady = Boolean(this.checks?.document?.options.length);
    this.nav.replaceChildren(...STEPS.map(step => {
      const disabled = !project?.ready || (step === "Compare" && !compareReady);
      const button = action(step, () => this.navigate(step), this.tab === step ? "active" : "", disabled);
      button.setAttribute("aria-current", this.tab === step ? "page" : "false");
      const status = this.stepStatus(step);
      status.id = `step-status-${step.toLowerCase()}`;
      status.classList.add("step-status");
      button.setAttribute("aria-describedby", status.id);
      if (disabled) {
        button.title = step === "Compare" && project?.ready ? "Run checks on at least one option first." : "Finish setting up this project first.";
        return el("div", "nav-step", el("span", "disabled-tab", button, el("span", "visually-hidden", button.title)), status);
      }
      return el("div", "nav-step", button, status);
    }));
    this.renderStatus();
    if (this.tab === "Projects" || !project || !this.site || !this.draft || !this.checks) {
      this.body.replaceChildren(this.library());
      if (this.loadFailed) this.focusHeading();
      this.markNextStep();
      return;
    }
    const ctx: WorkspaceContext = {
      project, site: this.site, draft: this.draft, checks: this.checks, deliveries: this.deliveries, slot: this.slot,
      option: slot => { this.slot = slot; },
      run: (path, data, method) => this.run(path, data, method),
      save: (draft, action) => this.save(draft, action), report: text => this.report(text),
      open: (tab, feature) => this.navigate(tab, feature), feature: this.selectedFeature, invalid: this.invalid,
    };
    const factory = { Site: siteWorkspace, Capture: captureWorkspace, Design: designWorkspace,
      Compare: compareWorkspace, Deliver: deliverWorkspace }[this.tab];
    this.workspace = factory(ctx);
    this.body.replaceChildren(this.workspace.node);
    this.markNextStep();
  }

  async adopt() {
    await this.run("/jobs", { kind: "adopt" });
  }

  async prepare(id: string) {
    await this.openProject(id);
    if (this.project?.id === id && this.project.needs_adopt) await this.adopt();
  }

  async save(draft: Draft | null, action = "edit"): Promise<boolean> {
    if (!this.project || this.busy) return false;
    try {
      this.report("");
      replace(this.status, el("span", "", "Saving…"));
      this.draft = await json<DraftState>(this.path + "/draft", "PUT", {
        draft, action, expected_revision: this.project.revision,
        source_options_sha: this.draft?.source_options_sha ?? null,
      });
      this.project.revision = this.draft.revision;
      this.invalid = {};
      this.checks = await json<Checks>(this.path + "/checks");
      // An edit, undo, redo or import can make an existing pack out of date.
      this.deliveries = await this.loadDeliveries(this.path);
      this.renderStatus();
      return true;
    } catch (e) {
      replace(this.status, el("span", "", "Save failed · Retry the edit"));
      this.fail(e);
      return false;
    }
  }

  async run(path: string, payload: object, method = "POST"): Promise<boolean> {
    if (this.busy || !this.project) return false;
    this.busy = true;
    this.report("");
    this.renderStatus();
    try {
      const request = { ...payload, expected_revision: this.project.revision };
      const body = path === "/jobs" ? { job: request } : request;
      let job = await json<Job>(this.path + path, method, body);
      while (["queued", "running", "cancel_requested"].includes(job.state)) {
        this.currentJob = job;
        this.renderJob();
        await new Promise(resolve => setTimeout(resolve, 350));
        job = await json<Job>(`/jobs/${job.id}`);
      }
      this.currentJob = job;
      this.renderJob();
      if (job.state !== "succeeded") {
        if (job.error?.issues?.length) {
          this.invalid = {};
          for (const issue of job.error.issues) (this.invalid[issue.feature_id] ??= []).push(issue);
          if (this.tab === "Design") this.render();
        }
        this.report(job.error?.message ?? `Job ${job.state}. The last accepted result remains available.`,
          recovery(job.error?.code ?? "", { needsAdopt: Boolean(this.project.needs_adopt), issueFeature: job.error?.issues?.[0]?.feature_id }));
        return false;
      }
      if (job.kind === "validate" || job.kind === "check") this.invalid = {};
      await this.refresh();
      this.projects = await json<Project[]>("/projects");
      if (job.kind === "resolve") this.candidates = await json<Record<string, Candidate>>(this.path + "/resolve");
      if (job.kind === "build" && this.tab === "Projects") {
        this.lookup = undefined;
        this.navigate("Site");
      } else this.render();
      return true;
    } catch (e) { this.fail(e); return false; }
    finally { this.busy = false; this.renderStatus(); }
  }

  focusable(heading: HTMLElement): HTMLElement {
    heading.tabIndex = -1;
    return heading;
  }

  focusHeading() {
    this.body.querySelector<HTMLElement>("h1")?.focus();
  }

  fail(error: unknown) {
    if (error instanceof StudioRequestError && error.code === "offline") this.disconnect("offline");
    else {
      const code = error instanceof StudioRequestError ? error.code : "";
      this.report(showError(error), recovery(code, { needsAdopt: Boolean(this.project?.needs_adopt) }));
    }
  }

  reconnect(): HTMLElement {
    const offline = this.connection === "offline";
    return el("section", "reconnect",
      this.focusable(el("h1", "", offline ? "Studio isn't running" : "Reconnect to Studio")),
      el("p", "", offline
        ? "This page can't reach the Studio launcher. It may have been closed. Your projects are safe on this computer."
        : "For privacy, each Studio page only works with the launcher that opened it. This page came from an old link or a new tab, or the launcher was restarted. Your projects are safe on this computer."),
      el("ol", "",
        el("li", "", "Open ", el("strong", "", "SlopePack Studio.command"), " (or run ", el("code", "", "uv run slopepack studio"),
          "). If a launcher window is already open, close it first."),
        el("li", "", "Use the tab it opens and close this one.")));
  }

  renderJob() {
    const job = this.currentJob;
    if (!job) { this.jobPanel.hidden = true; return; }
    this.jobPanel.hidden = false;
    const running = ["running", "queued", "cancel_requested"].includes(job.state);
    const elapsed = job.started ? Math.max(0, Math.round((Date.parse(job.finished ?? new Date().toISOString()) - Date.parse(job.started)) / 1000)) : 0;
    replace(this.jobPanel,
      el("div", "job-title", el("strong", "", job.step ?? "Queued"), el("span", "muted", `${job.state.replaceAll("_", " ")} · ${elapsed} s`)),
      el("div", "job-steps", ...job.steps.map(step => el("span", "step", `${step.name} · ${step.state}`))),
      job.error ? el("div", "job-error", job.error.message) : null,
      running ? action(job.state === "cancel_requested" ? "Cancelling…" : "Cancel job", () => {
        void json<Job>(`/jobs/${job.id}/cancel`, "POST").catch(e => this.report(showError(e)));
      }, "", job.state === "cancel_requested") : action("Close job status", () => {
        this.currentJob = undefined;
        this.renderJob();
      }, "quiet"),
    );
  }

  library(): HTMLElement {
    const page = el("div", "library");
    if (this.loadFailed) {
      page.append(el("section", "reconnect",
        this.focusable(el("h1", "", "Studio couldn't load your projects.")),
        el("p", "", "Your projects are safe on this computer. Try again, or restart the launcher if this keeps happening."),
        action("Try again", () => void this.init(), "primary")));
      return page;
    }
    const list = el("div", "project-list");
    const search = input("", "search", "Filter by name or address");
    search.setAttribute("aria-label", "Search projects");
    const archived = toggleLocal("Show archived");
    const update = () => {
      const query = search.value.toLowerCase();
      const rows = this.projects.filter(p => (!p.archived || archived.control.checked) &&
        `${p.name} ${p.address}`.toLowerCase().includes(query));
      list.replaceChildren(...rows.map(project => el("article", "project-row",
        el("div", "project-symbol", "▱"), el("div", "project-text", el("h3", "", project.name),
          el("p", "muted", [project.address || project.parcel_id || "Calgary",
            project.option_count ? `${project.option_count} option${project.option_count === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · "))),
        project.needs_adopt ? el("span", "badge", "Made with the command line") : null,
        el("span", `badge ${project.ready ? "healthy" : ""}`, project.ready ? "Ready" : "Needs setup"),
        project.needs_adopt ? action("Prepare for Studio", () => {
          if (!this.busy) void this.prepare(project.id);
        }, "primary", !!project.archived) : null,
        action("Open", () => { if (!this.busy) void this.openProject(project.id); }, "", !!project.archived),
        action(project.archived ? "Restore" : "Archive", async () => {
          if (this.busy || !window.confirm(project.archived ? "Restore this project to the library?"
            : "Archive this project? Its local files and deliveries remain available when restored.")) return;
          try {
            const updated = await json<Project>(`/projects/${project.id}/archive`, "PUT",
              { archived: !project.archived, expected_revision: project.revision });
            this.projects = this.projects.map(existing => existing.id === updated.id ? updated : existing);
            if (this.project?.id === updated.id) {
              if (updated.archived) this.clearProject();
              else this.project = updated;
            }
            this.render();
          } catch (e) { this.report(showError(e)); }
        }, "quiet"),
      )));
      if (!rows.length) list.append(el("p", "empty", query ? "No projects match this filter."
        : "No projects yet. Choose New project and enter a Calgary address. Projects built with the command line in the Studio library folder appear here automatically."));
    };
    search.addEventListener("input", update);
    archived.control.addEventListener("change", update);
    update();
    const newProject = action("New project", () => {
      if (this.busy) return;
      this.clearProject();
      this.candidates = {};
      this.candidate = undefined;
      this.lookup = { name: "", term: "" };
      this.render();
    }, "primary");
    // While the create form is open its own button leads, so the heading's button is not marked.
    if (!this.lookup) formAction(newProject, "new");
    page.append(el("div", "page-heading", el("div", "", el("h1", "", "Projects"),
      el("p", "muted", "Each project is one Calgary property.")), newProject));
    if (this.lookup) page.append(this.createPanel(this.lookup));
    page.append(el("section", "library-list", el("div", "row-heading", el("h2", "", "Project library"), archived.label, search), list));
    return page;
  }

  createPanel(values: Lookup): HTMLElement {
    const name = input(values.name, "text", "Optional");
    const term = input(values.term, "text", "Calgary street address or parcel ID");
    // One address box first; a project name is optional and stays out of the way.
    const form = el("form", "form-grid", field("Home address", term),
      el("p", "muted small", "Calgary addresses only for now. A parcel ID works too."),
      el("details", "name-project", el("summary", "", "Name this project (optional)"), field("Project name", name)));
    term.required = true;
    const find = el("button", "primary", "Find my yard");
    find.type = "submit";
    if (!this.candidate) formAction(find, this.project ? "setup" : "new");
    form.append(find);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (this.busy || !form.reportValidity()) return;
      const lookup = { name: name.value.trim(), term: term.value.trim() };
      this.lookup = lookup;
      if (!lookup.term) return;
      this.candidates = {};
      this.candidate = undefined;
      this.render();
      try {
        const payload = PARCEL_ID.test(lookup.term) ? { parcel_id: parcelId(lookup.term) } : { address: lookup.term };
        if (!this.project) {
          this.project = await json<Project>("/projects", "POST", { ...payload, name: lookup.name || null });
          this.projects = await json<Project[]>("/projects");
          remember("sp-active", { id: this.project.id, tab: "Projects" });
        }
        await this.run("/resolve", payload);
      } catch (e) { this.report(showError(e)); }
    });
    const panel = el("section", "create-panel", el("div", "row-heading",
      el("h2", "", this.project ? "Is this the right property?" : "Put in your address. See your yard, then design it."),
      action("Close", () => { this.lookup = undefined; this.render(); }, "quiet")),
      this.project ? null : el("p", "muted", "We pull the terrain, house outline and estimated trees for your lot. " +
        "Terrace options you draw are checked against the real slope."), form);
    const entries = Object.entries(this.candidates);
    if (!entries.length) return panel;
    const picks = el("fieldset", "candidate-list", el("legend", "", "Matching properties"));
    for (const [id, candidate] of entries) {
      const radio = input(id, "radio");
      radio.name = "candidate";
      radio.checked = this.candidate === id;
      radio.addEventListener("change", () => {
        this.candidate = id;
        remember(`sp-candidate-${this.project?.id}`, id);
        this.render();
      });
      picks.append(el("label", "candidate", radio, el("span", "", candidate.parcel.address ?? "Calgary property",
        el("small", "", candidate.parcel.roll_number ?? candidate.parcel.cpid ?? ""))));
    }
    panel.append(picks);
    const selected = this.candidate ? this.candidates[this.candidate] : undefined;
    if (!selected) return panel;
    const cover = selected.terrain.filter(row => row.coverage >= 1);
    const terrain = select([["", "Select a terrain source"], ...cover.map(row => [
      row.id, `${row.id} · ${row.resolution_m} m · ${row.acquired}`,
    ] as [string, string])], cover.length === 1 ? cover[0].id : undefined);
    const dem = input("", "file");
    dem.accept = ".asc";
    const projection = input("", "file");
    projection.accept = ".prj";
    const datum = input("", "text", "From delivery notes, e.g. CGVD28");
    const confirm = toggleLocal("I confirmed the City grid uses EPSG:3776 and the declared vertical datum.");
    const options = el("details", "upload-details", el("summary", "", "Use a purchased City 20 cm DEM instead (advanced)"),
      field("City ASCII grid", dem), field("Matching City projection file", projection),
      field("Declared vertical datum", datum), confirm.label);
    const coverage = (row: Candidate["terrain"][number]) => `${(row.coverage * 100).toFixed(1)}% coverage`;
    // One source with full coverage needs no choice: say which data will be used. Otherwise let the user pick.
    const only = cover.length === 1 ? cover[0] : undefined;
    const details = el("div", "coverage",
      only ? el("p", "terrain-line", el("strong", "", "Terrain data: "),
        `${only.id} · ${only.resolution_m} m · ${only.acquired} · ${coverage(only)}`) : field("Terrain data", terrain),
      ...selected.terrain.filter(row => !only || row !== only)
        .map(row => el("p", "muted", `${row.id} · ${coverage(row)}`)),
      el("small", "muted", selected.coverage_error ?? selected.licence), options);
    details.append(formAction(action("Build site model", async () => {
      try {
        const file = dem.files?.[0];
        const prj = projection.files?.[0];
        if (file && (!datum.value.trim() || !confirm.control.checked || !prj)) {
          this.report("Add the matching City projection file and confirm the declared datum."); return;
        }
        if (!file && !terrain.value) { this.report("Select terrain with complete coverage or upload a City grid."); return; }
        const upload = file ? await (await request(this.path + "/uploads", "POST", undefined, file, "dem")).json() as { id: string } : null;
        const projectionUpload = prj ? await (await request(this.path + "/uploads", "POST", undefined, prj, "projection")).json() as { id: string } : null;
        await this.run("/jobs", { kind: "build", candidate_id: this.candidate,
          terrain_id: file ? null : terrain.value, dem_upload: upload?.id, projection_upload: projectionUpload?.id,
          vertical_datum: file ? datum.value.trim() : null });
      } catch (e) { this.report(showError(e)); }
    }, "primary"), "setup"));
    panel.append(el("div", "candidate-preview", candidateMap(selected.parcel.geometry,
      selected.footprints.map(f => f.geometry)), details));
    return panel;
  }
}

function toggleLocal(label: string) {
  const control = input("", "checkbox");
  return { control, label: el("label", "toggle", control, el("span", "", label)) };
}

// The Yard app (APP-01) is a lazy chunk: Studio's ordinary views never load it.
if (isYardUi(location.search)) void import("../yard/app/mount").then(m => m.mountYardApp(document.querySelector<HTMLElement>("#app")!))
    .catch(error => console.error("Yard app failed to start", error));
else void new Studio().init();
