import type { Workspace, WorkspaceContext } from "./context";
import type { Qa, Surfaces } from "./types";
import type { Prov } from "../pack";
import { metadataEditor } from "./scan-metadata";
import { action, el, field, input, json, remember, replace, request, select, showError, store, toggle } from "./ui";

export function captureWorkspace(ctx: WorkspaceContext): Workspace {
  const root = `/projects/${ctx.project.id}`;
  const idStore = `sp-upload-ids-${ctx.project.id}`;
  const ids = store<Record<string, string>>(idStore, {});
  let disposed = false;
  let previewUrl: string | undefined;
  const panel = el("div", "capture-results");
  const surfaceView = el("div", "fused-mask");
  const showMask = async () => {
    try {
      const data = await json<{ width: number; height: number; values: number[]; cell_m: number;
        stride: number; classes: { name: string; code: number; cells: number; evidence: Prov }[] }>(root + "/surfaces/mask");
      if (disposed) return;
      const canvas = el("canvas");
      canvas.width = data.width; canvas.height = data.height;
      canvas.setAttribute("aria-label", "North-up source mask for the fitted fused terrain");
      const painter = canvas.getContext("2d")!;
      const image = painter.createImageData(data.width, data.height);
      const palette = [[0, 0, 0, 0], [144, 177, 122, 255], [163, 172, 161, 255],
        [43, 112, 128, 255], [191, 135, 66, 255]];
      data.values.forEach((code, index) => image.data.set(palette[code] ?? palette[0], 4 * index));
      painter.putImageData(image, 0, 0);
      const names = ["Outside", "Standard terrain measured", "Standard terrain estimated (not measured)", "Scan measured", "Feathered blend"];
      surfaceView.replaceChildren(canvas, el("p", "muted small",
        `Source grid ${data.cell_m} m · display samples every ${data.stride} cell(s)`),
        ...data.classes.map(c => el("details", "mask-class", el("summary", "", `${names[c.code]} · ${c.cells} cells`),
          el("p", "", `${c.evidence.source} · ${c.evidence.acquired}`),
          el("p", "muted", `${c.evidence.method} · σ ${Number(c.evidence.sigma_v_m?.toPrecision(1))} m`))));
    } catch (e) { ctx.report(showError(e)); }
  };
  const preview = el("div", "client-preview alignment-preview");
  const uploadFile = async (role: string, file: File): Promise<void> => {
    const response = await request(root + "/uploads", "POST", undefined, file, role);
    const data = await response.json() as { id: string };
    ids[role] = data.id;
    remember(idStore, ids);
  };
  const uploadInput = (role: string, label: string, accepts?: string) => {
    const control = input("", "file");
    if (accepts) control.accept = accepts;
    const status = el("output", "muted", ids[role] ? "Stored locally" : "");
    status.dataset.upload = role;
    control.addEventListener("change", async () => {
      const file = control.files?.[0];
      if (!file) return;
      status.textContent = "Uploading…";
      try {
        await uploadFile(role, file);
        status.textContent = "Stored locally";
      } catch (e) { status.textContent = "Upload failed"; ctx.report(showError(e)); }
    });
    return el("div", "file-field", field(label, control), status);
  };

  const gps = input("", "text", "Optional latitude,longitude");
  const datum = input("", "text", "Required for a reference GeoTIFF");
  const surface = select([["base", "Standard terrain"], ["fused", "Scan-refined candidate"]], "base");
  const role = select([["checkpoints", "Checkpoint or relative tape CSV"], ["reference", "Reference GeoTIFF"]], "checkpoints");
  const measured = toggle("Record measured-ground sigma from this independent evidence", false);
  const inferred = toggle("Record inferred-ground sigma from this independent evidence", false);
  const formats = ".ply,.pcd,.xyz,.xyzn,.xyzrgb,.stl";
  const demDatum = input("", "text", "From City delivery notes");
  const demConfirmed = toggle("I confirmed the City grid uses EPSG:3776 and the declared vertical datum.", false);

  const startFit = (kind: "align" | "fuse") => {
    if (!ids.scan || !ids.metadata) {
      ctx.report("Upload a metric scan and its completed metadata first."); return;
    }
    void ctx.run("/jobs", { kind, scan: ids.scan, metadata: ids.metadata, initial: ids.initial ?? null,
      ground: ids.ground ?? null, checkpoints: ids.checkpoints ?? null, gps: gps.value.trim() || null });
  };

  const showAlignment = async () => {
    try {
      const response = await request(root + "/alignment");
      const blob = await response.blob();
      if (disposed) return;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(blob);
      const frame = el("iframe");
      frame.title = "Private scan alignment";
      frame.setAttribute("sandbox", "allow-scripts allow-downloads");
      frame.src = previewUrl;
      frame.addEventListener("load", () => undefined, { once: true });
      preview.replaceChildren(frame);
    } catch (e) { ctx.report(showError(e)); }
  };

  const scan = el("div", "capture-body",
    el("p", "muted", "Use a metric, gravity-aligned scan. Scan fitting solves translation and heading."),
    uploadInput("scan", "Local scan", formats), uploadInput("metadata", "Scan metadata and confirmed controls", ".json"),
    metadataEditor(ctx, async file => {
      try {
        await uploadFile("metadata", file);
        scan.querySelector<HTMLOutputElement>('[data-upload="metadata"]')!.textContent = "Metadata saved locally";
        ctx.report("");
      } catch (e) { ctx.report(showError(e)); }
    }),
    uploadInput("ground", "Classified bare ground (required for a mixed scan)", formats),
    field("Rough WGS 84 position", gps),
    el("div", "button-row", action("Prepare manual pairs", () => startFit("align")),
      action("Open private alignment", () => { void showAlignment(); })),
    el("p", "muted small", "In the preview, choose Alignment and pick three or more spread-out pairs. Save the initial fit and upload it below."),
    uploadInput("initial", "Manual alignment seed", ".json"),
    action("Fit scan", () => startFit("fuse"), "primary"), preview);
  const qa = el("div", "capture-body",
    field("QA target", surface), field("Reference type", role),
    uploadInput("checkpoints", "Checkpoints CSV", ".csv"),
    uploadInput("anchors", "Surveyed anchor JSON for relative tapes", ".json"),
    uploadInput("reference", "Reference GeoTIFF", ".tif,.tiff"), field("Reference vertical datum", datum),
    el("details", "", el("summary", "", "Explicit uncertainty calibration"), measured, inferred),
    action("Run QA", () => {
      const reference = ids[role.value];
      if (!reference) { ctx.report("Upload the selected kind of reference first."); return; }
      const calibrate = [measured.querySelector("input")!.checked ? "measured" : "",
        inferred.querySelector("input")!.checked ? "inferred" : ""].filter(Boolean);
      void ctx.run("/jobs", { kind: "qa", reference, role: role.value, surface: surface.value,
        vertical_datum: role.value === "reference" ? datum.value.trim() || null : null,
        anchors: role.value === "checkpoints" ? ids.anchors ?? null : null, calibrate });
    }, "primary"));
  const dem = el("div", "capture-body",
    uploadInput("dem", "Purchased City 20 cm ASCII grid", ".asc"),
    uploadInput("projection", "Matching City projection file", ".prj"), field("Declared vertical datum", demDatum),
    demConfirmed, action("Rebuild standard terrain", () => {
      if (!ids.dem || !ids.projection || !demDatum.value.trim() || !demConfirmed.querySelector("input")!.checked) {
        ctx.report("Upload the City grid and confirm its CRS and vertical datum."); return;
      }
      void ctx.run("/jobs", { kind: "build", dem_upload: ids.dem, projection_upload: ids.projection, vertical_datum: demDatum.value.trim() });
    }));
  const summary = (title: string, report: Qa | null) => el("section", "qa-summary", el("h3", "", title),
    report ? el("div", "", el("p", "muted", report.method), ...Object.entries(report.classes).map(([name, result]) =>
      el("article", "evidence", el("strong", "", `${name.replaceAll("_", " ")} · ${result.status}`),
        el("p", "", `n = ${result.n} · bias ${measure(result.mean_bias_m ?? result.bias_m)} · RMS ${measure(result.rmse_m ?? result.rms_m)} · p95 ${measure(result.p95_abs_m)}`),
        result.reason ? el("p", "muted", result.reason) : null))) : el("p", "muted", "No independent QA evidence."));
  const measure = (value?: number) => value == null ? "unknown" : `${value.toFixed(3)} m`;

  void json<Surfaces>(root + "/surfaces").then(data => {
    if (disposed) return;
    const fit = data.candidate_fit;
    replace(panel, el("h2", "", "Terrain in use"),
      el("p", "badge healthy", ctx.project.surface === "fused" ? "Using scan-refined terrain" : "Using standard terrain"),
      fit ? el("section", "evidence", el("strong", "", `Registration · ${fit.status}`),
        el("p", "", `RMS ${fit.registration_rms_m == null ? "unknown" : fit.registration_rms_m.toFixed(3) + " m"} · ${fit.inliers} inliers`),
        el("p", "muted", fit.reason ?? "Supported scan ground can be reviewed before adoption."),
        el("p", "", `Independent field accuracy · ${fit.independent_accuracy_status}`))
        : el("p", "muted", "No fitted candidate is available."),
      el("div", "button-row",
        action("Use scan-refined terrain", () => { void ctx.run("/active-surface", { surface: "fused" }, "PUT"); },
          "primary", fit?.status !== "pass" || ctx.project.surface === "fused"),
        action("Use standard terrain", () => { void ctx.run("/active-surface", { surface: "base" }, "PUT"); }, "", ctx.project.surface === "base")),
      fit?.status === "pass" ? action("Inspect fused source mask", () => { void showMask(); }) : null,
      surfaceView, summary("Standard terrain QA", data.qa_base), summary("Scan-refined QA", data.qa_fused ?? fit?.qa ?? null));
  }).catch(e => { if (!disposed) ctx.report(showError(e)); });
  // A section opens by itself when it already holds an upload, so a re-render never hides work in progress.
  const section = (title: string, body: HTMLElement, roles: string[]) => {
    const details = el("details", "capture-section", el("summary", "", title), body);
    details.open = roles.some(role => Boolean(ids[role]));
    return details;
  };
  return { node: el("div", "review-page", el("div", "page-heading", el("div", "",
    el("h1", "", "Improve terrain (optional)"),
    el("p", "muted", "For operators with a metric scan, survey checkpoints or a purchased City DEM. Skip this for a normal project."))),
    panel,
    section("Add a phone scan", scan, ["scan", "metadata", "ground", "initial"]),
    section("Check accuracy with survey points", qa, ["checkpoints", "anchors", "reference"]),
    section("Replace with a purchased City DEM", dem, ["dem", "projection"])),
    dispose: () => { disposed = true; if (previewUrl) URL.revokeObjectURL(previewUrl); } };
}
