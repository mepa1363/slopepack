import type { PackTree, Point, Pack, Structures } from "../pack";
import { mountObservations } from "../observations";
import { eaveOf, fenceLayerState, heightText, primaryBuilding, treeNote } from "./structures-view.ts";
import { deleteTarget, placeToolState, type SelectionKind } from "./selection.ts";
import { formatHeight, readingAt } from "../probe";
import type { Workspace, WorkspaceContext } from "./context";
import { defaultLayers, designPack, layers, localPoint, structureLayers, probeCard, projectedPoint, renderPlan,
  rings, section, type Visibility } from "./spatial";
import { drawPanel } from "./draw-panel.ts";
import { strokeVerdict, previewPoints, type DrawPreview } from "./drawing.ts";
import { libraryPanel, objectsPanel } from "./object-panel.ts";
import { toLocalObjects, type ObjectScene } from "./objects3d.ts";
import type { Draft, Feature, Kind, ObjectKind, Slot } from "./types";
import { action, el, field, formAction, input, json, remember, replace, select, sessionRemember, sessionStore, showError, statusChip, store, toggle } from "./ui";

type View = "3D" | "Plan" | "Section";
type Measurement = "Distance" | "Area" | "Height difference" | "Section";
type Annotation = { name: string; kind: Measurement; points: Point[] };
const FORMATS: Record<Kind, string[]> = {
  terrace: ["lawn", "patio", "bed"], wall: ["block", "boulder", "timber"], keep: ["house", "deck", "tree", "other"],
};
const SLOTS: Slot[] = ["A", "B", "C"];
const uuid = () => crypto.randomUUID().replaceAll("-", "");

function heading(title: string, detail: string, ...actions: Node[]): HTMLElement {
  return el("div", "workspace-heading", el("div", "", el("h1", "", title), el("p", "muted", detail)), ...actions);
}

function spatialLayout(title: string, detail: string, left: HTMLElement, viewport: HTMLElement,
                       inspector: HTMLElement, headerDetails: HTMLElement[] = [], actions: HTMLElement[] = []): HTMLElement {
  const grid = el("div", "spatial-grid", left, viewport, inspector);
  const button = action("Show tools", () => {
    const open = grid.dataset.toolsOpen !== "true";
    grid.dataset.toolsOpen = String(open);
    button.textContent = open ? "Hide tools" : "Show tools";
    button.setAttribute("aria-expanded", String(open));
  }, "compact-tools");
  left.id = "workspace-tools";
  button.setAttribute("aria-controls", left.id);
  button.setAttribute("aria-expanded", "false");
  return el("div", "workspace", heading(title, detail, ...actions, button), ...headerDetails, grid);
}

class Viewport {
  readonly element = el("section", "viewport");
  readonly toolbar = el("div", "viewport-toolbar");
  readonly canvas = el("div", "viewport-canvas");
  readonly prefs: string;
  view: View;
  visibility: Visibility;
  zoom = 1;
  private generation = 0;
  private loading = false;
  marker: Point | undefined;
  points: Point[] = [];
  sectionLine: Point[] = [];
  scene?: ReturnType<typeof import("./scene3d").renderScene>;
  /** Placed objects, and the place, select, move and turn handlers for the 3D view (Design only). */
  objectScene?: ObjectScene;
  overlay?: ReturnType<typeof renderPlan>["overlay"];
  readonly pack: Pack;
  onPick: (point: Point, tolerance: number) => void = () => undefined;
  onSelect?: (id: string) => void;
  onMove?: (index: number, point: Point, tolerance: number) => void;

  constructor(readonly ctx: WorkspaceContext, readonly kind: "site" | "design", pack: Pack,
              readonly features: Feature[] = [], readonly selected?: string) {
    this.prefs = `sp-${kind}-${ctx.project.id}`;
    this.pack = pack;
    this.view = store<View>(this.prefs + "-view", kind === "site" ? "3D" : "Plan");
    // Saved choices from before a layer existed lack its key; defaults fill the gap.
    this.visibility = { ...defaultLayers, ...store<Partial<Visibility>>(this.prefs + "-layers", {}) };
    const marker = store<Point | null>(`sp-probe-${ctx.project.id}`, null);
    if (marker) this.marker = localPoint(marker, pack.origin);
    const savedSection = store<Point[]>(`sp-section-${ctx.project.id}`, []);
    this.sectionLine = savedSection.map(p => localPoint(p, pack.origin));
    this.element.append(this.toolbar, this.canvas);
  }

  setView(view: View) {
    this.view = view;
    remember(this.prefs + "-view", view);
    this.render();
  }

  layerPanel() {
    const designedFences = (this.ctx.draft?.draft.objects ?? []).filter(o => o.kind === "fence").length;
    const fenceState = fenceLayerState(this.pack.structures, designedFences);
    return el("div", "layer-options", ...layers.filter(([key]) => this.pack.structures || !structureLayers.includes(key)).map(([key, name]) => {
      if (key === "fences" && fenceState.disabled) {
        // Nothing to show: the toggle is off and disabled, and says what to do instead.
        const box = toggle(name, false);
        box.querySelector("input")!.disabled = true;
        return el("div", "layer-empty", box, el("small", "muted", fenceState.message),
          action("Draw a fence", () => { sessionRemember(`sp-place-tool-${this.ctx.project.id}`, "fence"); this.ctx.open("Design"); }, "quiet"));
      }
      return toggle(name, this.visibility[key], visible => {
        this.visibility[key] = visible;
        remember(this.prefs + "-layers", this.visibility);
        this.render();
      });
    }));
  }

  mark(point: Point) {
    this.marker = point;
    remember(`sp-probe-${this.ctx.project.id}`, projectedPoint(point, this.pack.origin));
    this.overlay?.(this.points, this.marker);
  }

  setPoints(points: Point[]) {
    this.points = points;
    this.overlay?.(this.points, this.marker);
  }

  defineSection(points: Point[]) {
    this.sectionLine = points;
    remember(`sp-section-${this.ctx.project.id}`, points.map(p => projectedPoint(p, this.pack.origin)));
    this.setView("Section");
  }

  render() {
    this.dispose();
    this.canvas.replaceChildren();
    this.overlay = undefined;
    const views = (["3D", "Plan", "Section"] as View[]).map(view => {
      const button = action(view, () => this.setView(view), this.view === view ? "selected-view" : "");
      button.setAttribute("aria-pressed", String(view === this.view));
      return button;
    });
    replace(this.toolbar, el("div", "segmented", ...views), el("span", "status-fill"),
      this.view === "Plan" ? action("−", () => { this.zoom = Math.max(0.7, this.zoom / 1.35); this.render(); }, "quiet") : null,
      this.view === "Plan" ? action("+", () => { this.zoom = Math.min(5, this.zoom * 1.35); this.render(); }, "quiet") : null,
      action("Fit", () => { if (this.loading) return; this.zoom = 1; if (this.scene) this.scene.fit(); else this.render(); }, "quiet"),
      action("North", () => { if (this.loading) return; if (this.scene) this.scene.north(); else this.setView("Plan"); }, "quiet"));
    if (this.view === "Plan") {
      const plan = renderPlan({
        site: this.ctx.site, visibility: this.visibility, features: this.features, points: this.points,
        marker: this.marker, zoom: this.zoom, selected: this.selected, invalid: this.ctx.invalid,
        checkedTerraces: this.kind === "design" && this.ctx.checks.status === "current"
          ? Object.fromEntries((this.pack.options?.find(o => o.option === this.ctx.slot)?.terraces ?? [])
            .map(t => [this.ctx.checks.feature_map?.[t.id] ?? t.id, t.polygons]))
          : undefined,
        onPick: this.onPick, onSelect: this.onSelect, onMove: this.onMove,
      });
      this.canvas.append(plan.map);
      this.overlay = plan.overlay;
    } else if (this.view === "Section") {
      this.canvas.append(this.sectionLine.length >= 2 ? section(this.ctx.site,
        this.sectionLine[0], this.sectionLine[1], this.kind === "design" ? this.pack : undefined, this.ctx.slot)
        : el("div", "center-empty", el("h3", "", "No section line"), el("p", "muted",
          "Choose Draw section and select two points on the plan.")));
    } else void this.mountScene();
  }

  private async mountScene() {
    const generation = this.generation;
    const unavailable = () => this.canvas.replaceChildren(el("div", "center-empty",
      el("p", "", "3D is unavailable. Use the terrain plan."), action("Open Plan", () => this.setView("Plan"), "primary")));
    this.loading = true;
    this.canvas.setAttribute("aria-busy", "true");
    try {
      const { renderScene } = await import("./scene3d");
      if (generation !== this.generation) return;
      this.scene = renderScene(this.canvas, this.ctx.site, this.pack,
        this.kind === "site" ? null : this.ctx.slot, this.visibility,
        this.marker, point => this.onPick(point, 0),
        store<number[]>(this.prefs + "-camera", []), camera => remember(this.prefs + "-camera", camera), this.objectScene);
    } catch (error) {
      console.error("3D scene failed", error);
      if (generation === this.generation) unavailable();
    } finally {
      if (generation === this.generation) {
        this.loading = false;
        this.canvas.removeAttribute("aria-busy");
      }
    }
  }

  dispose() { this.generation++; this.loading = false; this.scene?.dispose(); this.scene = undefined; }
}

function area(points: Point[]): number {
  if (points.length < 3) return 0;
  const [e, n] = points[0];
  return Math.abs(points.reduce((sum, [x, y], i) => {
    const [xx, yy] = points[(i + 1) % points.length];
    return sum + (x - e) * (yy - n) - (xx - e) * (y - n);
  }, 0)) / 2;
}

function annotationValue(ctx: WorkspaceContext, annotation: Annotation): string {
  const { points, kind } = annotation;
  if (kind === "Area") return `${area(points).toFixed(2)} m² · uncertainty unknown (user-drawn points)`;
  const [a, b] = points;
  if (kind === "Height difference") {
    const readings = [a, b].map(p => readingAt(ctx.site.pack, ctx.site.terrain, ...localPoint(p, ctx.site.pack.origin)));
    if (!readings[0] || !readings[1]) return "Unknown · both points need terrain coverage";
    return `${formatHeight(readings[1].h - readings[0].h, readings[0].sigma + readings[1].sigma)} · conservative sum of endpoint σ`;
  }
  return `${Math.hypot(b[0] - a[0], b[1] - a[1]).toFixed(2)} m in plan · point uncertainty unknown`;
}

function sectionEntry(callback: (points: Point[]) => void, ctx: WorkspaceContext) {
  const values = el("textarea");
  values.rows = 3;
  values.placeholder = "Easting Northing, one point per line";
  return el("details", "numeric-section", el("summary", "", "Enter section endpoints"),
    field("Projected endpoints (EPSG:2955)", values), action("Plot section", () => {
      const projected = parsePoints(values.value);
      if (projected?.length !== 2) { ctx.report("Enter two valid EPSG:2955 points."); return; }
      const distance = Math.hypot(projected[0][0] - projected[1][0], projected[0][1] - projected[1][1]);
      if (!(distance > 0 && distance <= 10_000)) {
        ctx.report("Enter distinct section endpoints within 10 km of each other."); return;
      }
      callback(projected);
    }));
}

function parsePoints(value: string): Point[] | null {
  const lines = value.trim().split(/\n+/).map(row => row.trim().split(/[ ,;]+/).map(Number));
  if (lines.some(p => p.length !== 2 || p.some(v => !Number.isFinite(v))
    || p[0] < 100000 || p[0] > 1000000 || p[1] < 0 || p[1] > 10000000)) return null;
  return lines as Point[];
}

const year = (date: string) => date.slice(0, 4);

/** Every tree candidate: its estimate, why it may not be yours, and confirm or remove. */
function treeList(ctx: WorkspaceContext, s: Structures): HTMLElement {
  const list = el("div", "tree-list");
  list.append(el("h4", "", "Tree candidates"));
  const decide = (tree: PackTree, decision: "user-confirmed" | "removed" | null) =>
    void ctx.run("/trees", { fingerprint: tree.fingerprint, decision }, "PUT");
  s.trees.forEach((tree, i) => {
    const note = treeNote(tree);
    const state = tree.status === "user-confirmed" ? `Confirmed by you ${tree.decided ?? ""}`
      : tree.status === "removed" ? `Removed by you ${tree.decided ?? ""}` : "Not yet confirmed";
    const row = el("article", `tree-row ${tree.status}`,
      el("strong", "", `Tree ${i + 1} · ${heightText(tree.height_m, tree.sigma_v_m, formatHeight)} (estimated ${s.acquired})`),
      el("small", "muted", state),
      note ? el("small", note.includes("probably") ? "warning" : "muted", note) : null);
    if (tree.fingerprint) {
      const buttons = el("div", "button-row");
      if (tree.status !== "user-confirmed") buttons.append(action("Confirm", () => decide(tree, "user-confirmed"), "quiet"));
      if (tree.status !== "removed") buttons.append(action("Remove", () => decide(tree, "removed"), "quiet"));
      if (tree.status !== "inferred") buttons.append(action("Undo my choice", () => decide(tree, null), "quiet"));
      row.append(buttons);
    }
    list.append(row);
  });
  const stale = s.unapplied_trees ?? [];
  if (stale.length) {
    list.append(el("p", "warning small", `${stale.length} choice${stale.length === 1 ? "" : "s"} of yours matches no tree candidate in this pack.`),
      ...stale.map(item => el("div", "tree-row stale", el("small", "", `${item.status === "removed" ? "Removed" : "Confirmed"} ${item.decided}`),
        action("Clear this choice", () => { void ctx.run("/trees", { fingerprint: item.fingerprint, decision: null }, "PUT"); }, "quiet"))),
      action("Clear all my tree choices", () => { void ctx.run("/trees", { clear_all: true }, "PUT"); }, "quiet"));
  }
  return list;
}

/** House and trees: every height as value ± sigma with its source date; the eave can be confirmed. */
function structuresCard(ctx: WorkspaceContext): HTMLElement {
  const section = el("section", "evidence structures-card");
  const s = ctx.site.pack.structures;
  section.append(el("h3", "", "House and trees"));
  if (!s) {
    section.append(el("p", "muted small", "No building heights for this project."));
    return section;
  }
  const unapplied = s.unapplied_eaves ?? [];
  // A stored confirmation can match no building (or no estimate) any more; it can always be removed.
  const removeStale = () => unapplied.length
    ? action("Remove my eave height", () => { void ctx.run("/eave", { footprint: null, height_m: null }, "PUT"); }, "quiet")
    : null;
  if (s.status === "unknown") {
    section.append(el("p", "warning small", `Heights unknown. ${s.reason ?? ""}`),
      el("p", "muted small", "Only the house outline is drawn, with no height. The roof shape is not shown."));
    if (s.note) section.append(el("p", "warning small", s.note));
    const stale = removeStale();
    if (stale) section.append(stale);
    return section;
  }
  const house = primaryBuilding(s, ctx.site.pack.layers.footprints.map(f => f.area_m2));
  const eave = house ? eaveOf(house) : null;
  const fmt = formatHeight;
  const dl = el("dl", "");
  const row = (name: string, value: string, note: string) =>
    dl.append(el("div", "", el("dt", "", name), el("dd", "", value, el("small", "", note))));
  if (house && eave) {
    const estimate = `Estimated from the ${year(s.acquired)} surface model (${s.acquired}).`;
    if (house.eave) {
      row("Eave", heightText(eave.value, eave.sigma, fmt), `Confirmed by you on ${house.eave.confirmed}; shown with its estimated accuracy. ` +
        `The surface model's lower roof (not the eave) was ${heightText(house.eave.estimate_m, house.sigma_v_m, fmt)}, ${s.acquired}.`);
    } else row("Lower roof", heightText(eave.value, eave.sigma, fmt), estimate);
    row("Upper roof", heightText(house.upper_roof_m!, house.sigma_v_m, fmt), estimate + " The roof shape is a schematic block.");
  } else row("House", "Height unknown", "No usable height estimate for the house.");
  const kept = s.trees.filter(t => t.status !== "removed").length;
  row("Trees", s.trees.length ? `${kept} of ${s.trees.length} found${kept < s.trees.length ? " (you removed some)" : ""}` : "None found",
    `Height estimated from the ${year(s.acquired)} surface model; crown size not measured. Candidates, not a survey.`);
  section.append(dl);
  if (s.trees.length) section.append(treeList(ctx, s));
  for (const b of s.buildings) {
    if (b.status === "unknown") section.append(el("p", "warning small", `Building ${b.footprint + 1}: height unknown. ${b.reason ?? ""}`));
  }
  if (s.note) section.append(el("p", "warning small", s.note));
  if (s.stale && !s.note) section.append(el("p", "warning small", "The ground is newer than these heights, so the house or trees may have changed."));
  const stale = removeStale();
  if (stale) section.append(stale);
  if (house) {
    const value = input(house.eave ? String(house.eave.value_m) : "", "number", "e.g. 6.2");
    value.step = "0.05";
    value.min = "1.5";
    value.max = "15";
    const use = action("Use my height", () => {
      const n = Number(value.value);
      if (!value.value.trim() || !Number.isFinite(n) || n < 1.5 || n > 15) {
        ctx.report("Enter an eave height between 1.5 m and 15 m."); return;
      }
      void ctx.run("/eave", { footprint: house.footprint, height_m: n }, "PUT");
    }, "primary");
    const form = el("div", "eave-form", el("p", "small", el("strong", "", "Fix a number? "),
      "Tell us the real eave height and we will use yours."),
      el("div", "row", field("Eave height (m)", value), use));
    if (house.eave) form.append(action("Use the estimate again", () => {
      void ctx.run("/eave", { footprint: house.footprint, height_m: null }, "PUT");
    }, "quiet"));
    section.append(form);
  }
  return section;
}

export function siteWorkspace(ctx: WorkspaceContext): Workspace {
  const { pack, terrain } = ctx.site;
  const viewport = new Viewport(ctx, "site", pack);
  const boundary = pack.provenance.parcel?.all;
  const boundaryLabel = boundary?.status === "designed" ? "Analysis window" : "Site boundary";
  const left = el("aside", "rail left", el("h2", "", "Map layers"), viewport.layerPanel(),
    el("div", "legend", el("span", "swatch measured"), "Measured ground",
      el("span", "swatch inferred"), "Estimated ground (not measured)", el("span", "swatch outline"), boundaryLabel,
      ...(pack.structures ? [el("span", "swatch hatched"), "House and trees: estimated (hatched); roof shape schematic",
        el("span", "swatch yours"), "Confirmed by you"] : [])),
    el("p", "muted small", "Building outlines are roof footprints. Flow shows modeled terrain flow."));
  const inspector = el("aside", "rail inspector");
  const observations = el("details", "source-observations",
    el("summary", "", "Federal surface observations"));
  // Provenance stays one click away: sources, observations and the survey-grid note share one collapsed section.
  const sources = el("details", "where-from");
  if (pack.observations && terrain.observations) {
    const content = el("div");
    mountObservations(content, pack, terrain, { showHeading: false });
    observations.append(content);
  } else {
    observations.append(el("p", "muted small", ctx.project.surface === "fused"
      ? "Paired federal observations are tied to the base surface. Activate base terrain to inspect them."
      : "No paired federal observations included in this preview."));
  }
  const notice = el("p", "tool-note muted");
  let tool: Measurement | null = null;
  const name = input("", "text", "e.g. Patio width");
  const shelf = `sp-annotations-${ctx.project.id}`;
  let annotations = store<Annotation[]>(shelf, []);
  const projected = (p: Point) => projectedPoint(p, pack.origin);
  const toLocal = (p: Point) => localPoint(p, pack.origin);
  const annotationsList = el("div", "annotations-list");
  const savedCount = el("summary", "");
  const saveAnnotation = (kind: Measurement, points: Point[]) => {
    annotations = [...annotations, { name: name.value.trim() || kind, kind, points }];
    remember(shelf, annotations);
    name.value = "";
    renderAnnotations();
    notice.textContent = annotationValue(ctx, annotations.at(-1)!);
  };
  const renderAnnotations = () => {
    savedCount.textContent = `More measuring options · ${annotations.length} saved`;
    annotationsList.replaceChildren(...annotations.map(item => el("div", "annotation-row",
      action(item.name, () => {
        if (item.kind === "Section") viewport.defineSection(item.points.map(toLocal));
        else { viewport.setPoints(item.points.map(toLocal)); viewport.setView("Plan"); }
        notice.textContent = annotationValue(ctx, item);
      }, "quiet"), el("small", "muted", annotationValue(ctx, item)))));
  };
  renderAnnotations();
  const controls = el("div", "tool-buttons");
  // Only the Area tool needs a finishing step, so the button appears while it is active.
  const finishArea = action("Finish area", () => {
    if (tool !== "Area" || viewport.points.length < 3) { ctx.report("Add at least three plan vertices."); return; }
    const polygon = viewport.points.map(projected);
    selectTool(null);
    saveAnnotation("Area", polygon);
    viewport.setPoints([...polygon, polygon[0]].map(toLocal));
  }, "primary");
  const selectTool = (next: Measurement | null) => {
    tool = next;
    finishArea.hidden = next !== "Area";
    viewport.setPoints([]);
    notice.textContent = next ? next === "Area"
      ? "Click three or more vertices, then finish the area."
      : "Choose a start and end point on the plan." : "Select a point to inspect elevation and slope.";
    if (tool) viewport.setView("Plan");
    for (const b of controls.querySelectorAll("button")) b.setAttribute("aria-pressed",
      String(b.dataset.tool === (tool ?? "probe")));
  };
  for (const [label, next] of [["Check a point", null], ["Distance", "Distance"], ["Area", "Area"],
    ["Height difference", "Height difference"], ["Draw section", "Section"]] as [string, Measurement | null][]) {
    const b = action(label, () => selectTool(next));
    b.dataset.tool = next ?? "probe";
    controls.append(b);
  }
  const commitSection = (points: Point[]) => {
    saveAnnotation("Section", points);
    viewport.defineSection(points.map(toLocal));
    selectTool(null);
  };
  viewport.onPick = point => {
    viewport.mark(point);
    renderInspector();
    if (!tool) return;
    viewport.setPoints([...viewport.points, point]);
    if (tool === "Area" || viewport.points.length < 2) return;
    const points = viewport.points.map(projected);
    if (tool === "Section") commitSection(points);
    else { const kind = tool; selectTool(null); saveAnnotation(kind, points); viewport.setPoints(points.map(toLocal)); }
  };
  const sourceList = el("div", "evidence-list");
  const sourceNames = new Set<string>();
  for (const [status, prov] of Object.entries(pack.provenance.dem ?? {})) {
    sourceNames.add(prov.source);
    sourceList.append(el("article", "evidence", el("span", "eyebrow", status),
      el("strong", "", prov.source), el("span", "muted", `Acquired ${prov.acquired}`),
      el("span", "", prov.sigma_v_m == null ? "Vertical sigma unknown" : `Vertical σ ${Number(prov.sigma_v_m.toPrecision(1))} m · ${prov.sigma_from}`)));
  }
  let min = Infinity, max = -Infinity, inferred = 0, valid = 0;
  for (let i = 0; i < terrain.z.length; i++) {
    if (!terrain.status[i] || !Number.isFinite(terrain.z[i])) continue;
    min = Math.min(min, terrain.z[i]); max = Math.max(max, terrain.z[i]);
    inferred += Number(terrain.status[i] === 2); valid++;
  }
  const renderInspector = () => {
    replace(inspector, el("h2", "", viewport.marker ? "Point inspector" : "Site summary"),
      viewport.marker ? probeCard(ctx.site, viewport.marker) : el("section", "evidence",
        el("strong", "hero-value", valid ? `${(min + pack.origin.h).toFixed(1)}–${(max + pack.origin.h).toFixed(1)} m` : "Unknown"),
        el("p", "muted", "Range of supported terrain cells including the buffer · CGVD2013"),
        el("p", "", valid ? `${(inferred / valid * 100).toFixed(1)}% of supported cells are inferred` : "No supported cells"),
        el("p", "", `${pack.layers.parcel.polygons.reduce((sum, polygon) => sum + area(polygon[0]) -
          polygon.slice(1).reduce((holes, ring) => holes + area(ring), 0), 0).toFixed(0)} m² · ${boundary?.source ?? boundaryLabel}`)),
      structuresCard(ctx), sources);
  };
  replace(sources, el("summary", "", `Where these numbers come from · ${sourceNames.size} source${sourceNames.size === 1 ? "" : "s"}${ctx.project.dls?.reason ? " · DLS unknown" : ""}`),
    sourceList, observations,
    ctx.project.dls?.reason ? el("p", "warning small", `DLS unknown · ${ctx.project.dls.reason}`) : null);
  renderInspector();
  selectTool(null);
  viewport.render();
  left.append(el("h2", "", "Measure"), controls, notice, finishArea,
    el("details", "more-measuring", savedCount, field("Name (optional)", name), sectionEntry(commitSection, ctx),
      el("h3", "", "Saved measurements (this browser only)"), annotationsList));
  return { node: spatialLayout("Site", `${ctx.project.surface === "fused" ? "Scan-refined" : "Standard"} terrain · ${terrain.cell} m grid`,
    left, viewport.element, inspector), dispose: () => viewport.dispose() };
}

function capital(value: string): string { return value[0].toUpperCase() + value.slice(1); }
/** The contractor's word for each feature kind. "keep" is the stored kind; the screen says protected area. */
const KIND_LABEL: Record<Kind, string> = { terrace: "terrace", wall: "wall", keep: "protected area" };
function mutablePoints(feature: Feature): Point[] | null {
  const g = feature.geometry_projected;
  if (g.type === "LineString") return g.coordinates;
  if (g.type === "Polygon" && g.coordinates.length === 1) return g.coordinates[0].slice(0, -1);
  return null;
}
function changePoints(feature: Feature, points: Point[]): Feature {
  return { ...feature, geometry_projected: feature.kind === "wall" ? { type: "LineString", coordinates: points }
    : { type: "Polygon", coordinates: [[...points, points[0]]] } };
}

export function designWorkspace(ctx: WorkspaceContext): Workspace {
  const { draft } = ctx.draft;
  const slot = ctx.slot && draft.options[ctx.slot] ? ctx.slot : null;
  const pref = `sp-design-selection-${ctx.project.id}`;
  const selectedId = ctx.feature ?? store<string | null>(pref, null);
  const visible = draft.features.filter(f => f.kind === "keep" || f.option === slot);
  const selected = visible.find(f => f.id === selectedId);
  const pack = ctx.checks.status === "current" ? ctx.site.pack : designPack(ctx.site, visible, slot);
  const viewport = new Viewport(ctx, "design", pack, visible, selected?.id);
  const origin = ctx.site.pack.origin;
  const project = (p: Point) => projectedPoint(p, origin);
  const local = (p: Point) => localPoint(p, origin);
  const inspector = el("aside", "rail inspector");
  const hint = el("p", "tool-note muted", "Select an option or add a new one.");
  let tool: Kind | "section" | null = null;
  const material = select<string>([["lawn", "Lawn"]]);
  const grade = input("", "number");
  grade.step = "any";
  const levelSeed = el("small", "muted");
  const coords = el("textarea");
  coords.rows = 5;
  // Typed corner coordinates are the keyboard alternative to clicking the plan. Always open while drawing.
  const coordsBox = el("details", "corner-coordinates");
  coordsBox.addEventListener("toggle", () => { if (tool && tool !== "section" && !coordsBox.open) coordsBox.open = true; });
  coords.placeholder = "705002.125 5659022.250";
  const snap = toggle("Snap to parcel and terrace edges", store(`${pref}-snap`, true),
    value => remember(`${pref}-snap`, value));
  const snapEnabled = () => snap.querySelector("input")!.checked;
  const activeHint = (text: string) => { hint.textContent = text; };
  const update = async (value: Draft, id: string | null = null) => {
    remember(pref, id);
    if (!await ctx.save(value)) return;
    ctx.open("Design", id ?? undefined);
  };
  const choose = (next: Slot | null) => { ctx.option(next); remember(pref, null); ctx.open("Design"); };
  const candidate = SLOTS.find(s => !(s in draft.options));
  const name = input(slot ? draft.options[slot] ?? "" : "", "text", "Option name");
  const newAlternative = async (copy: boolean) => {
    if (!candidate) return;
    const next = structuredClone(draft);
    next.options[candidate] = copy && slot ? `${draft.options[slot]} copy` : `Option ${candidate}`;
    if (copy) {
      next.features.push(...next.features.filter(f => f.option === slot)
        .map(f => ({ ...f, id: uuid(), option: candidate })));
      next.objects.push(...next.objects.filter(o => o.option === slot)
        .map(o => ({ ...o, id: uuid(), option: candidate })));
    }
    ctx.option(candidate);
    await update(next);
  };
  const choice = (label: string, selected: boolean, run: () => void) => {
    const button = action(label, run, selected ? "active-option" : "");
    button.setAttribute("aria-pressed", String(selected));
    return button;
  };
  const options = el("div", "option-bar", choice("Existing", !slot, () => choose(null)),
    ...SLOTS.filter(s => draft.options[s]).map(s => choice(draft.options[s]!, s === slot, () => choose(s))),
    el("span", "status-fill"), formAction(action("New option", () => { void newAlternative(false); }, "", !candidate), "start"),
    action("Duplicate option", () => { void newAlternative(true); }, "", !candidate || !slot));
  const editOption = el("div", "option-edit", slot ? el("details", "option-settings", el("summary", "", "Option settings"),
    el("div", "option-edit-row", field("Option name", name), action("Rename", () => {
      if (!name.value.trim()) { ctx.report("Enter a name for this option."); return; }
      void update({ ...draft, options: { ...draft.options, [slot]: name.value.trim() } });
    }), action("Delete option", () => {
      if (!window.confirm("Delete this option and its geometry? You can undo this edit.")) return;
      const next = structuredClone(draft);
      delete next.options[slot];
      next.features = next.features.filter(f => f.option !== slot);
      next.objects = next.objects.filter(o => o.option !== slot);
      ctx.option(null);
      void update(next);
    }, "quiet danger"))) : null);
  const history = (which: "undo" | "redo") => {
    void ctx.save(null, which).then(saved => { if (saved) ctx.open("Design"); });
  };
  const tools = el("div", "tool-buttons", action("Select", () => start(null)));
  // Objects: placed by clicking the 3D yard; every dimension is an engine default (no typed numbers).
  const placeKey = `sp-place-tool-${ctx.project.id}`, pickKey = `sp-object-selection-${ctx.project.id}`;
  const optionObjects = (draft.objects ?? []).filter(o => o.option === slot);
  const armed = placeToolState(sessionStore<ObjectKind | null>(placeKey, null), slot);
  if (armed.clear) sessionRemember(placeKey, null);
  if (armed.hint) hint.textContent = armed.hint;
  let placing: ObjectKind | null = armed.tool;
  const lastKey = `sp-last-selected-${ctx.project.id}`; // this tab only: a stored choice from an earlier visit deletes nothing
  let lastSelected = sessionStore<SelectionKind | null>(lastKey, null);
  const setLast = (kind: SelectionKind | null) => { lastSelected = kind; sessionRemember(lastKey, kind); };
  let pickedObject = store<string | null>(pickKey, null);
  if (pickedObject && !optionObjects.some(o => o.id === pickedObject)) pickedObject = null;
  const checkedObjects = ctx.checks.status === "current"
    ? ctx.checks.document?.options.find(o => o.option === slot)?.objects ?? null : null;
  const groundSigma: Record<string, number | null> = {};
  for (const o of optionObjects) {
    groundSigma[o.id] = ctx.checks.status === "current"
      ? ctx.checks.document?.provenance[`object.${o.id}`]?.sigma_v_m ?? null : null;
  }
  const floors: Record<string, number> = {};
  for (const c of checkedObjects ?? []) {
    if (c.floor_level_m?.value != null) floors[c.id] = c.floor_level_m.value - ctx.site.pack.origin.h;
  }
  const libraryHost = el("div", "object-host"), objectsHost = el("div", "object-host");
  const objectTurn = (id: string, delta: number) => {
    const o = optionObjects.find(x => x.id === id);
    if (o) void ctx.run(`/objects/${id}`, { heading_deg: (((o.heading_deg + delta) % 360) + 360) % 360 }, "PUT");
  };
  const objectDelete = (id: string) => { remember(pickKey, null); void ctx.run(`/objects/${id}`, {}, "DELETE"); };
  // Freehand drawing (ADR 0024): the pen raycasts to the terrain, the engine cleans the stroke and
  // reports every change, the user says what the shape is. `stroke` is projected EPSG:2955 metres.
  const drawHost = el("div", "object-host");
  let drawing = false;
  let drawn: { stroke: Point[]; preview: DrawPreview | null; cleanup: boolean; busy: boolean } | null = null;
  let drawError: string | null = null;
  let reviewToken = 0; // only the newest stroke's answer may be shown
  const refreshDraw = () => replace(drawHost, drawPanel({
    drawing, preview: drawn?.preview ?? null, cleanup: drawn?.cleanup ?? true, error: drawError, busy: drawn?.busy ?? false,
    onKind: kind => {
      if (!drawn || !slot) return;
      const { stroke, cleanup } = drawn;
      drawn.busy = true; refreshDraw();
      void ctx.run("/objects/drawn", { kind, option: slot, stroke, cleanup }).then(ok => {
        if (ok) return; // the workspace is rebuilt from the saved design
        if (drawn) { drawn.busy = false; refreshDraw(); }
      });
    },
    onCleanup: cleanup => void reviewStroke(cleanup),
    onAgain: () => { drawn = null; drawError = null; reviewToken++; viewport.objectScene = objectScene(); refreshDraw(); viewport.render(); },
    onStop: () => chooseDraw(false),
  }));
  async function reviewStroke(cleanup: boolean) {
    if (!drawn || !slot) return;
    const token = ++reviewToken;
    drawn.busy = true; drawError = null; refreshDraw();
    try {
      const out = await json<DrawPreview>(`/projects/${ctx.project.id}/drawings/preview`, "POST",
        { expected_revision: ctx.project.revision, option: slot, stroke: drawn.stroke, cleanup });
      if (token !== reviewToken || !drawn) return;
      drawn = { ...drawn, preview: out, cleanup, busy: false };
    } catch (e) {
      if (token !== reviewToken) return;
      drawn = null; // the pen stays armed: draw again
      drawError = showError(e);
    }
    viewport.objectScene = objectScene(); refreshDraw(); viewport.render();
  }
  function chooseDraw(on: boolean) {
    drawing = slot ? on : false;
    drawn = null; drawError = null; reviewToken++;
    if (drawing && placing) { placing = null; sessionRemember(placeKey, null); refreshObjects(); }
    if (drawing) { tool = null; viewport.setPoints([]); remember(pickKey, null); pickedObject = null; activeHint("Drawing: press on the 3D yard, draw the outline and let go. Escape stops."); }
    viewport.objectScene = objectScene(); refreshObjects(); refreshDraw();
    if (drawing && viewport.view !== "3D") viewport.setView("3D"); else viewport.render();
  }
  const objectInput = () => ({
    slot, objects: optionObjects, checks: checkedObjects, checksStatus: ctx.checks.status, placing, drawing, onDraw: () => chooseDraw(!drawing),
    selected: pickedObject, onTool: chooseTool, onSelect: pickObject, onTurn: objectTurn, onDelete: objectDelete, groundSigma,
  });
  const refreshObjects = () => {
    replace(libraryHost, libraryPanel(objectInput()));
    replace(objectsHost, objectsPanel(objectInput()));
  };
  function objectScene(): ObjectScene {
    return {
      objects: toLocalObjects(draft.objects ?? [], origin, slot), floors, selected: pickedObject, tool: placing,
      onPlace: (point, end) => {
        if (!placing || !slot) return;
        const [x, y] = project(point);
        const to = end ? project(end) : null;
        void ctx.run("/objects", { kind: placing, option: slot, x, y, heading_deg: 0, ...(to ? { end_x: to[0], end_y: to[1] } : {}) });
      },
      onSelect: pickObject,
      onMove: (id, centre) => { const [x, y] = project(centre); void ctx.run(`/objects/${id}`, { x, y }, "PUT"); },
      onRotate: (id, heading) => void ctx.run(`/objects/${id}`, { heading_deg: heading }, "PUT"),
      draw: {
        active: drawing && !drawn, closed: drawn?.preview?.closed ?? false,
        raw: drawn ? drawn.stroke.map(local) : null,
        cleaned: drawn?.preview ? previewPoints(drawn.preview.geometry).map(local) : null,
        onStroke: (points, misses) => {
          const why = strokeVerdict(points.length, misses);
          if (why) { activeHint(why); return; }
          drawn = { stroke: points.map(project), preview: null, cleanup: true, busy: false };
          viewport.objectScene = objectScene();
          viewport.render(); // the pen is now disarmed: orbiting works while the stroke is reviewed
          void reviewStroke(true);
        },
      },
    };
  }
  function chooseTool(kind: ObjectKind | null) {
    if (kind && drawing) { drawing = false; drawn = null; drawError = null; reviewToken++; refreshDraw(); }
    placing = slot ? kind : null;
    sessionRemember(placeKey, placing);
    if (placing) { remember(pickKey, null); pickedObject = null; }
    viewport.objectScene = objectScene();
    refreshObjects();
    if (placing) { tool = null; viewport.setPoints([]); activeHint(`Placing ${placing.replace("_", " ")}: click the 3D yard. Escape stops.`); }
    if (placing && viewport.view !== "3D") viewport.setView("3D"); else viewport.render();
  }
  function pickObject(id: string | null) {
    pickedObject = id;
    if (id) setLast("object"); else if (lastSelected === "object") setLast(null);
    remember(pickKey, id);
    viewport.objectScene = objectScene();
    refreshObjects();
    viewport.render();
  }
  const left = el("aside", "rail left", el("h2", "", "Draw"), tools, snap, hint, libraryHost, drawHost,
    el("div", "history", action("Undo", () => history("undo"), "", !ctx.draft.can_undo),
      action("Redo", () => history("redo"), "", !ctx.draft.can_redo)), el("h2", "", "In this option"));
  for (const kind of ["terrace", "wall", "keep", "section"] as const) {
    tools.append(action(kind === "section" ? "Draw section" : capital(KIND_LABEL[kind]), () => start(kind),
      "", !slot && (kind === "wall" || kind === "terrace")));
  }
  for (let i = 0; i < visible.length; i++) {
    const f = visible[i];
    left.append(action(`${capital(KIND_LABEL[f.kind])} ${i + 1} · ${capital(f.material)}${ctx.invalid[f.id] ? " · Review" : ""}`, () => chooseFeature(f.id),
      `feature-select ${selected?.id === f.id ? "selected-view" : ""} ${ctx.invalid[f.id] ? "danger" : ""}`));
  }
  function chooseFeature(id: string) { remember(pref, id); remember(pickKey, null); setLast("feature"); ctx.open("Design", id); }
  function selectMaterial(kind: Kind, selected?: string) {
    material.replaceChildren(...FORMATS[kind].map(value => {
      const option = el("option", "", capital(value)); option.value = value; return option;
    }));
    if (selected) material.value = selected;
  }
  function inspectorForm() {
    const kind = tool && tool !== "section" ? tool : selected?.kind;
    const editing = tool ? undefined : selected;
    if (!kind) {
      replace(inspector, el("h2", "", "Design inspector"),
        el("p", "muted", "Select a feature or choose a drawing tool."),
        el("p", "muted small", "Preview elevations use the accepted surface and draft terrace levels."));
    } else {
      selectMaterial(kind, editing?.material);
      grade.value = editing?.level_m != null ? String(editing.level_m) : "";
      levelSeed.textContent = "";
      coords.value = (editing ? mutablePoints(editing) ?? [] : []).map(p => p.join(" ")).join("\n");
      const seed = action("Use height at checked point", () => {
        const point = viewport.marker ?? (viewport.points.length ? viewport.points[0] : undefined);
        const reading = point ? readingAt(ctx.site.pack, ctx.site.terrain, ...point) : null;
        if (!reading) { ctx.report("Check a point on supported terrain in Site or Plan first."); return; }
        grade.value = String(reading.h);
        levelSeed.textContent = `${formatHeight(reading.h, reading.sigma)} · ${reading.status} · ${reading.prov.source}`;
      });
      const drawing = Boolean(tool);
      coordsBox.open = drawing;
      replace(coordsBox, el("summary", "", "Corner coordinates (EPSG:2955)"),
        field("Corner coordinates (EPSG:2955)", coords),
        el("p", "muted small", "One easting and northing per line. Add or remove lines to edit corners."));
      replace(inspector, el("h2", "", editing ? `Edit ${KIND_LABEL[kind]}` : `Draw ${KIND_LABEL[kind]}`),
        ...(editing ? (ctx.invalid[editing.id] ?? []).map(issue => el("p", "warning", issue.message)) : []),
        field(kind === "terrace" ? "Surface" : "Type", material),
        kind === "terrace" ? field("Finished level (m, CGVD2013)", grade) : null,
        kind === "terrace" ? seed : null, kind === "terrace" ? levelSeed : null,
        kind === "wall" ? el("p", "muted small", "Retained height is derived when you run checks.") : null,
        coordsBox,
        action(editing ? "Apply edit" : "Finish drawing", finish, "primary"),
        editing ? action("Delete feature", deleteFeature, "danger") : action("Cancel drawing", () => start(null), "quiet"));
    }
    inspector.append(objectsHost, el("div", "recalc-card", el("h3", "", "Results"),
      ctx.checks.status === "current" ? statusChip("current", ctx.checks.revision)
        : statusChip(ctx.checks.status, ctx.checks.status === "stale" ? ctx.checks.revision : undefined),
      el("div", "button-row", action("Check drawing", () => {
        void ctx.run("/validate-design", { kind: "check" });
      }))), sectionEntry(points => {
        viewport.defineSection(points.map(local));
      }, ctx));
  }

  function start(kind: typeof tool) {
    tool = kind;
    if (kind && drawing) { drawing = false; drawn = null; drawError = null; reviewToken++; refreshDraw(); }
    if (kind && placing) { placing = null; sessionRemember(placeKey, null); viewport.objectScene = objectScene(); refreshObjects(); }
    viewport.onSelect = kind ? undefined : chooseFeature;
    viewport.onMove = kind ? undefined : moveVertex;
    viewport.setPoints([]);
    activeHint(kind === "section" ? "Choose two points for the section."
      : kind ? "Click corners in the plan, or enter EPSG:2955 coordinates. Enter finishes and Escape cancels."
        : "Select a feature to edit its corners and properties.");
    inspectorForm();
    if (kind) viewport.setView("Plan");
    else viewport.render();
  }

  function nearest(point: Point, tolerance: number, exclude?: string): Point {
    if (!snapEnabled()) return point;
    const paths = [...originRings(), ...visible.filter(f => f.kind === "terrace" && f.id !== exclude)
      .flatMap(f => rings(f.geometry_projected).map(line => line.map(local)))];
    let best = point, distance = tolerance;
    for (const ring of paths) for (let i = 1; i < ring.length; i++) {
      const a = ring[i - 1], b = ring[i];
      const x = b[0] - a[0], y = b[1] - a[1];
      const t = Math.min(1, Math.max(0, ((point[0] - a[0]) * x + (point[1] - a[1]) * y) / (x*x + y*y || 1)));
      const p: Point = [a[0] + t * x, a[1] + t * y];
      const next = Math.hypot(point[0] - p[0], point[1] - p[1]);
      if (next < distance) { best = p; distance = next; }
    }
    return best;
  }
  function originRings() { return ctx.site.pack.layers.parcel.polygons.flat(); }

  function moveVertex(index: number, point: Point, tolerance: number) {
    if (!selected) return;
    const points = mutablePoints(selected);
    if (!points) return;
    points[index] = project(nearest(point, tolerance, selected.id));
    void update({ ...draft, features: draft.features.map(f => f.id === selected.id
      ? changePoints(selected, points) : f) }, selected.id);
  }
  function deleteFeature() {
    if (selected && window.confirm("Delete this feature? You can undo this edit.")) {
      void update({ ...draft, features: draft.features.filter(f => f.id !== selected.id) });
    }
  }
  function finish() {
    const kind = tool && tool !== "section" ? tool : selected?.kind;
    if (!kind || tool === "section") return;
    const points = parsePoints(coords.value);
    if (!points || points.length < (kind === "wall" ? 2 : 3)) {
      ctx.report(kind === "wall" ? "At least two corner coordinates are required." : "At least three corner coordinates are required.");
      return;
    }
    const level = kind === "terrace" ? grade.valueAsNumber : null;
    if (level !== null && !Number.isFinite(level)) { ctx.report("Enter a finished level in CGVD2013 metres."); return; }
    const editing = !tool ? selected : undefined;
    const feature = changePoints({
      id: editing?.id ?? uuid(), option: kind === "keep" ? null : slot, material: material.value,
      kind, level_m: level, geometry_projected: { type: "LineString", coordinates: [] },
    }, points);
    const features = editing ? draft.features.map(f => f.id === editing.id ? feature : f) : [...draft.features, feature];
    void update({ ...draft, features }, feature.id);
  }
  viewport.onPick = (point, tolerance) => {
    if (!tool) {
      viewport.mark(point);
      const reading = readingAt(ctx.site.pack, ctx.site.terrain, ...point);
      activeHint(reading ? `Checked point ${formatHeight(reading.h, reading.sigma)} · ${reading.status}` : "Terrain coverage unknown at this point");
      return;
    }
    const next = tool === "section" ? point : nearest(point, tolerance);
    const points = [...viewport.points, next];
    viewport.setPoints(points);
    if (tool === "section") {
      if (points.length === 2) { viewport.defineSection(points); tool = null; inspectorForm(); }
      return;
    }
    coords.value = points.map(p => project(p).join(" ")).join("\n");
    activeHint(`${points.length} points${next !== point ? " · snapped to edge" : ""}`);
  };
  viewport.onSelect = chooseFeature;
  viewport.onMove = moveVertex;
  viewport.objectScene = objectScene();
  refreshObjects();
  refreshDraw();
  inspectorForm();
  if (placing && viewport.view !== "3D") viewport.setView("3D"); else viewport.render();
  const keys = (event: KeyboardEvent) => {
    if (event.target instanceof HTMLElement && event.target.closest("input, textarea, select, [contenteditable]")) return;
    if (event.key === "Escape" && placing) chooseTool(null);
    if (event.key === "Escape" && drawing) chooseDraw(false);
    if (event.key === "Escape" && tool) start(null);
    if (event.key === "Enter" && tool && !(event.target instanceof HTMLButtonElement)) finish();
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
      event.preventDefault(); history(event.shiftKey ? "redo" : "undo");
    }
    if (event.key === "Delete") {
      const target = deleteTarget(lastSelected, pickedObject, selected?.id ?? null);
      if (target?.kind === "object") objectDelete(target.id);
      else if (target?.kind === "feature") deleteFeature();
    }
  };
  document.addEventListener("keydown", keys);
  return { node: spatialLayout("Design", "Draw terraces and walls, then set finished levels.",
    left, viewport.element, inspector, [options, editOption]), dispose: () => {
    document.removeEventListener("keydown", keys); viewport.dispose();
  } };
}
