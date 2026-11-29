import type { Point } from "../pack";
import type { WorkspaceContext } from "./context";
import { defaultLayers, projectedPoint, renderPlan } from "./spatial";
import { action, el, field, input, select, toggle } from "./ui";

function projected(value: string): Point[] {
  const text = value.trim();
  if (!text) return [];
  const points = text.split(/\n+/).map(row => row.trim().split(/[ ,]+/).map(Number));
  if (points.some(p => p.length !== 2 || !Number.isFinite(p[0]) || !Number.isFinite(p[1])
      || p[0] < 100_000 || p[0] > 1_000_000 || p[1] < 0 || p[1] > 10_000_000)) {
    throw new Error("Use one projected easting and northing per line.");
  }
  return points as Point[];
}

export function metadataEditor(ctx: WorkspaceContext, save: (file: File) => Promise<void>): HTMLElement {
  const source = input("", "text", "Device, capture or survey source");
  const acquired = input("", "date");
  const up = select([["Z", "Z-up"], ["Y", "Y-up"]], "Z");
  const sigmaV = input("", "number");
  const sigmaH = input("", "number");
  sigmaV.step = sigmaH.step = "any";
  const gravity = toggle("I confirm the scan uses metre units and is gravity aligned.", false);
  const ground = toggle("This scan contains only classified bare ground.", false);
  const hardGround = el("textarea");
  hardGround.rows = 4;
  hardGround.placeholder = "Easting Northing, one point per line";
  const controlSource = input("", "text", "Survey or operator confirmation");
  const controlDate = input("", "date");
  const confirm = toggle("These ground controls are independently confirmed.", false);
  const plot = el("div", "capture-plan");
  const wallPoints = el("textarea");
  wallPoints.rows = 2;
  wallPoints.placeholder = "Two projected endpoints";
  const bottom = input("", "number");
  const top = input("", "number");
  const wallSigma = input("", "number");
  bottom.step = top.step = wallSigma.step = "any";
  const wallSource = input("", "text", "Measured wall source");
  const wallDate = input("", "date");
  const wallConfirm = toggle("I confirm this physical plane and its measured dimensions.", false);
  const planes: object[] = [];
  const planeCount = el("output", "muted", "No confirmed wall planes");
  const checked = (label: HTMLElement) => label.querySelector("input")!.checked;
  let sketch: Point[] = [];
  const plan = () => {
    const map = renderPlan({
      site: ctx.site, visibility: defaultLayers, features: [], points: sketch, zoom: 1,
      onPick: p => {
        sketch = [...sketch, p];
        hardGround.value = sketch.map(point => projectedPoint(point, ctx.site.pack.origin).join(" ")).join("\n");
        map.overlay(sketch);
      },
    });
    plot.replaceChildren(map.map);
  };
  return el("details", "metadata-editor", el("summary", "", "Enter metadata and confirmed controls"),
    field("Capture source", source), field("Acquired date", acquired), field("Input up axis", up),
    field("Vertical uncertainty (m, 1σ)", sigmaV), field("Horizontal uncertainty (m, 1σ)", sigmaH),
    gravity, ground,
    el("details", "", el("summary", "", "Confirmed hard ground"),
      field("Ground evidence source", controlSource), field("Ground evidence date", controlDate),
      action("Draw ground control", () => { sketch = []; hardGround.value = ""; plan(); }),
      plot, field("Hard-ground vertices (EPSG:2955)", hardGround), confirm),
    el("details", "", el("summary", "", "Confirmed physical wall planes"),
      field("Wall plane endpoints (EPSG:2955)", wallPoints), field("Bottom elevation (CGVD2013 m)", bottom),
      field("Top elevation (CGVD2013 m)", top), field("Wall horizontal uncertainty (m, 1σ)", wallSigma),
      field("Wall evidence source", wallSource), field("Wall evidence date", wallDate), wallConfirm,
      action("Add confirmed wall plane", () => {
        try {
          const points = projected(wallPoints.value);
          if (points.length !== 2 || !(top.valueAsNumber > bottom.valueAsNumber)
            || !(wallSigma.valueAsNumber > 0) || !wallSource.value.trim() || !wallDate.value || !checked(wallConfirm)) {
            throw new Error("Confirm the wall plane and enter endpoints, levels, uncertainty, source and date.");
          }
          planes.push({ crs: "EPSG:2955", vertical_datum: "CGVD2013", start: points[0], end: points[1],
            bottom_m: bottom.valueAsNumber, top_m: top.valueAsNumber, sigma_h_m: wallSigma.valueAsNumber,
            source: wallSource.value.trim(), acquired: wallDate.value, status: "user-confirmed" });
          wallPoints.value = "";
          wallConfirm.querySelector("input")!.checked = false;
          planeCount.textContent = `${planes.length} confirmed wall plane(s)`;
        } catch (e) { ctx.report((e as Error).message); }
      }),
      action("Clear wall planes", () => { planes.length = 0; planeCount.textContent = "No confirmed wall planes"; }),
      planeCount),
    action("Save scan metadata", () => {
      try {
        if (!source.value.trim() || !acquired.value || !(sigmaH.valueAsNumber > 0)
          || !(sigmaV.valueAsNumber > 0) || !checked(gravity)) {
          throw new Error("Enter the scan source, acquisition date and both uncertainties. Confirm metre units and gravity alignment.");
        }
        const points = projected(hardGround.value);
        let hard_ground: object | null = null;
        if (points.length) {
          if (points.length < 3 || !controlSource.value.trim() || !controlDate.value || !checked(confirm)) {
            throw new Error("Confirm hard-ground evidence with at least three vertices, a source and a date.");
          }
          hard_ground = { crs: "EPSG:2955", source: controlSource.value.trim(), acquired: controlDate.value,
            status: "user-confirmed", polygons: [{ type: "Polygon", coordinates: [[...points, points[0]]] }] };
        }
        const body = JSON.stringify({ units: "m", gravity_aligned: true, up_axis: up.value,
          source: source.value.trim(), acquired: acquired.value, sigma_v_m: sigmaV.valueAsNumber,
          sigma_h_m: sigmaH.valueAsNumber, ground_only: checked(ground), hard_ground, wall_planes: planes });
        void save(new File([body], "scan-metadata.json", { type: "application/json" }));
      } catch (e) { ctx.report((e as Error).message); }
    }, "primary"));
}
