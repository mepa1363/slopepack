import type { ChecksDoc, Quantity } from "../pack";
import { quantityText } from "../probe";
import type { Workspace, WorkspaceContext } from "./context";
import type { Delivery, Slot } from "./types";
import { action, el, engineChip, field, formAction, input, json, request, select, showError, statusChip, toggle } from "./ui";

function quantity(q: Quantity, document: ChecksDoc): HTMLElement {
  return el("details", "quantity", el("summary", "", quantityText(q)), el("div", "quantity-info",
    el("p", "", `${q.status} · ${q.method}`), q.reason ? el("p", "", q.reason) : null,
    ...q.prov.map(key => {
      const evidence = document.provenance[key];
      const rule = key.startsWith("rules.") ? document.rules[key.slice(6)] : undefined;
      return el("p", "muted", evidence ? `${evidence.source} · ${evidence.acquired} · ${evidence.method}`
        : rule ? `${rule.status} · ${rule.source}` : key);
    })));
}

export function compareWorkspace(ctx: WorkspaceContext): Workspace {
  const comparison = ctx.checks;
  const data = comparison.document;
  const node = el("div", "review-page",
    el("div", "page-heading", el("div", "", el("h1", "", "Compare alternatives"),
      el("p", "muted", "Feasibility screening and bank-volume estimates"))));
  if (!data) {
    node.append(el("p", "empty", "Recalculate a valid design to compare current quantities."));
    return { node };
  }
  const name = (slot: Slot) => comparison.names?.[slot] ?? `Option ${slot}`;
  const openFinding = (slot: Slot, id: string) => {
    const feature = comparison.feature_map?.[id];
    if (!feature || !ctx.draft.draft.features.some(f => f.id === feature)) {
      ctx.report("The checked geometry is unavailable in this draft."); return;
    }
    ctx.option(slot);
    ctx.open("Design", feature);
  };
  node.append(el("div", comparison.status === "current" ? "info-callout" : "warning",
    comparison.status === "current" ? statusChip("current", comparison.revision)
      : statusChip("stale", comparison.revision),
    comparison.status === "current" ? null : " Showing the previous results. Run checks for current results."));
  const opts = data.options;
  const table = el("table", "comparison");
  const head = el("thead", "", el("tr", "", el("th", "", "Metric"),
    ...opts.map(o => {
      const slot = o.option as Slot;
      return el("th", "", el("div", "", name(slot)),
        action("Open design", () => { ctx.option(slot); ctx.open("Design"); }, "quiet"));
    })));
  const body = el("tbody");
  function row(label: string, cells: (Node | string | null)[]) {
    const title = el("th", "", label); title.scope = "row";
    body.append(el("tr", "", title, ...cells.map(content => el("td", "", content))));
  }
  row("Cut (bank)", opts.map(o => quantity(o.cut_m3, data!)));
  row("Fill (bank)", opts.map(o => quantity(o.fill_m3, data!)));
  row("Usable terraces", opts.map(o => el("div", "cell-stack", ...o.terraces.map(t =>
    el("div", "", el("span", "", `${t.id} · ${t.surface} `), quantity(t.area_m2, data!))))));
  row("Inferred ground in work area", opts.map(o => quantity(o.inferred_area_m2, data!)));
  row("Retaining walls", opts.map(o => o.walls.length ? el("div", "cell-stack", ...o.walls.map(w =>
    el("article", "finding", el("strong", "", w.id),
      el("div", "", "Length ", quantity(w.length_m, data!)),
      el("div", "", "Maximum retained height ", quantity(w.max_height_m, data!)),
      w.combined_with.length ? el("div", "", `Combined with ${w.combined_with.join(", ")} `,
        quantity(w.combined_height_m, data!)) : null,
      el("p", "muted", w.permit === null ? statusChip("unknown", w.reason ?? "Preliminary rule screen")
        : w.permit ? statusChip("review") : "Below screening threshold", w.permit === null ? null : ` · ${w.reason ?? "Preliminary rule screen"}`),
      action("Inspect " + w.id, () => openFinding(o.option as Slot, w.id), "quiet")))) : "No proposed walls"));
  row("Foundation drainage", opts.map(o => el("div", "finding",
    engineChip(o.drainage.status, o.drainage.reason ?? "Preliminary transect screen"),
    o.drainage.status === "unknown" ? null : el("p", "muted", o.drainage.reason ?? "Preliminary transect screen"),
    o.drainage.min_fall_pct ? el("div", "", "Sample minimum fall ", quantity(o.drainage.min_fall_pct, data!)) : null,
    el("p", "muted small", "Individual transect locations are unavailable in the checks document."))));
  row("Geometry conflicts", opts.map(o => o.conflicts.length ? el("div", "cell-stack", ...o.conflicts.map(f =>
    el("div", "finding", engineChip(f.status), ` ${f.kind.replaceAll("_", " ")} `,
      quantity(f.overlap_m2, data!), action("Inspect " + f.a, () => openFinding(o.option as Slot, f.a), "quiet"))))
    : "No conflicts reported by this check"));
  row("Material takeoff", opts.map(o => el("div", "cell-stack",
    el("div", "", "Block courses ", quantity(o.takeoff.block_courses, data!)),
    el("div", "", "Base gravel ", quantity(o.takeoff.base_gravel_m3, data!)),
    el("div", "", "Backfill ", quantity(o.takeoff.backfill_m3, data!)))));
  table.append(head, body);
  node.append(el("div", "comparison-wrap", table));
  if (comparison.status === "current" && opts.length === 2) {
    const [a, b] = opts;
    if (a.cut_m3.low != null && a.cut_m3.high != null && b.cut_m3.low != null && b.cut_m3.high != null
        && a.cut_m3.value != null && b.cut_m3.value != null) {
      const lower = a.cut_m3.value < b.cut_m3.value ? a : b;
      const overlap = a.cut_m3.low <= b.cut_m3.high && b.cut_m3.low <= a.cut_m3.high;
      node.append(el("p", "info-callout", a.cut_m3.value === b.cut_m3.value
        ? "The cut estimates are equal. Review the ranges and supporting evidence."
        : `${name(lower.option as Slot)} has the lower cut estimate. ${overlap ? "The uncertainty ranges overlap." : "The stated uncertainty ranges are separate."}`));
    }
  }
  const rules = el("div", "rules-grid", ...Object.entries(data.rules).map(([key, rule]) =>
    el("div", "evidence", el("strong", "", key.split(".").at(-1)!.replaceAll("_", " ")),
      el("p", "", `${rule.value} · ${rule.status}`), el("p", "muted", rule.source))));
  node.append(el("h2", "", "Rule evidence"), rules,
    el("h2", "", "Outside this screen"), el("ul", "muted", ...data.not_checked.map(item => el("li", "", item))),
    el("p", "muted", "Takeoff uses the listed rule defaults. Cut and fill ranges are in-place bank volumes."));
  return { node };
}

export function deliverWorkspace(ctx: WorkspaceContext): Workspace {
  const path = `/projects/${ctx.project.id}`;
  const available = (ctx.checks.document?.options ?? []).map(o => o.option as Slot);
  const current = ctx.checks.status === "current";
  const selections = new Map(available.map(slot => {
    const box = toggle(ctx.checks.names?.[slot] ?? `Option ${slot}`, current);
    const control = box.querySelector("input")!;
    control.disabled = !current;
    return [slot, { box, control }];
  }));
  const formats = ["viewer", "pdf", "dxf", "gis"];
  const formatLabels = ["Interactive viewer", "Letter landscape PDF", "Projected DXF", "GIS and CSV"];
  const formatInputs = formats.map((format, i) => ({ format, box: toggle(formatLabels[i], true) }));
  const starting = select<Slot | "">([["", "First included alternative"]]);
  const contractor = input("", "text", "Optional name");
  const note = el("textarea");
  note.maxLength = 1600;
  note.rows = 3;
  const evidenceNote = ctx.site.pack.observations
    ? el("p", "muted small", "Paired federal surface evidence is available in Site and stays local.")
    : null;
  const acknowledgement = toggle("I acknowledge unresolved checks and the preliminary limitations.", false);
  const preview = el("div", "client-preview", el("p", "muted", "Open a preview of the accepted site or a generated delivery."));
  const list = el("div", "delivery-list");
  const objectUrls = new Set<string>();
  let disposed = false;
  const chosen = () => [...selections].filter(([, item]) => item.control.checked).map(([slot]) => slot);
  const setStarting = () => {
    const previous = starting.value;
    starting.replaceChildren(...chosen().map(value => {
      const option = el("option", "", ctx.checks.names?.[value] ?? `Option ${value}`);
      option.value = value; return option;
    }));
    const base = el("option", "", "First included alternative"); base.value = ""; starting.prepend(base);
    starting.value = chosen().includes(previous as Slot) ? previous : "";
  };
  for (const { control } of selections.values()) control.addEventListener("change", setStarting);
  setStarting();
  const open = async (file: string, download: boolean) => {
    try {
      const response = await request(path + file);
      const url = URL.createObjectURL(await response.blob());
      if (disposed) { URL.revokeObjectURL(url); return; }
      objectUrls.add(url);
      if (download) {
        const link = el("a"); link.href = url; link.download = "slopepack-delivery.zip"; link.click();
      } else {
        const frame = el("iframe");
        frame.title = "Client delivery preview";
        frame.setAttribute("sandbox", "allow-scripts");
        frame.src = url;
        preview.replaceChildren(frame);
      }
    } catch (e) { ctx.report(showError(e)); }
  };
  void json<Delivery[]>(path + "/deliveries").then(items => {
    if (disposed) return;
    list.replaceChildren(...items.map(delivery => el("article", "delivery-row",
      el("div", "", el("strong", "", `Revision ${delivery.revision} · ${delivery.options.join(" / ") || "Existing conditions"}`),
        el("p", "muted", `${new Date(delivery.generated).toLocaleString()} · ${(delivery.bytes / 1e6).toFixed(2)} MB${delivery.over_budget ? " · over size budget" : ""}`)),
      delivery.formats.includes("viewer") ? action("Preview delivery", () => { void open(`/deliveries/${delivery.id}/index.html`, false); }) : null,
      action("Download ZIP", () => { void open(`/deliveries/${delivery.id}/pack.zip`, true); }, "primary"))));
    if (!items.length) list.append(el("p", "muted", "No deliveries generated."));
  }).catch(e => { if (!disposed) ctx.report(showError(e)); });
  const panel = el("aside", "delivery-settings", el("h2", "", "Export settings"),
    current ? el("p", "", statusChip("current", ctx.checks.revision)) :
      el("p", "warning", "Existing conditions only. Recalculate to include alternatives."),
    ctx.project.surface === "fused" ? el("p", "warning", "Activate base terrain before sharing. Scan-derived deliveries are disabled.") : null,
    ...[...selections.values()].map(({ box }) => box),
    field("Starting alternative", starting), field("Contractor", contractor), field("Client note", note),
    el("fieldset", "format-list", el("legend", "", "Formats"), ...formatInputs.map(({ box }) => box)),
    evidenceNote, acknowledgement,
    formAction(action("Generate pack", () => {
      void ctx.run("/deliveries", { options: chosen(), starting_option: starting.value || null,
        formats: formatInputs.filter(i => i.box.querySelector("input")!.checked).map(i => i.format),
        contractor: contractor.value, note: note.value, acknowledged: acknowledgement.querySelector("input")!.checked });
    }, "primary", ctx.project.surface === "fused"), "pack"));
  return { node: el("div", "review-page",
    el("div", "page-heading", el("div", "", el("h1", "", "Deliver"),
      el("p", "muted", "Prepare a local client pack from an accepted revision"))),
    el("div", "delivery-grid", el("section", "preview-panel",
      el("div", "row-heading", el("h2", "", "Presentation preview"),
        action("Preview accepted site", () => { void open("/artifacts/index.html", false); })),
      preview), panel), el("h2", "", "Delivery history"), list),
    dispose: () => { disposed = true; for (const url of objectUrls) URL.revokeObjectURL(url); } };
}
