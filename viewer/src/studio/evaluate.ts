import type { ChecksDoc, Quantity } from "../pack";
import { quantityText } from "../probe";
import type { Workspace, WorkspaceContext } from "./context";
import { latestDelivery } from "./flow";
import { optionCards } from "./option-cards.ts";
import type { Delivery, Slot } from "./types";
import { action, chip, el, engineChip, field, formAction, input, request, select, showError, statusChip, toggle } from "./ui";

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
    el("div", "page-heading", el("div", "", el("h1", "", "Compare options"),
      el("p", "muted", "Estimated earthworks, walls and screening. Not a permit or engineering approval."))));
  if (!data) {
    node.append(el("p", "empty", "Run checks on a valid design to compare current quantities."));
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
  node.append(optionCards(ctx, data));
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
        action("Edit in Design", () => { ctx.option(slot); ctx.open("Design"); }, "quiet"));
    })));
  const body = el("tbody");
  function row(label: string, cells: (Node | string | null)[]) {
    const title = el("th", "", label); title.scope = "row";
    body.append(el("tr", "", title, ...cells.map(content => el("td", "", content))));
  }
  row("Cut: soil removed (bank volume)", opts.map(o => quantity(o.cut_m3, data!)));
  row("Fill: soil added (bank volume)", opts.map(o => quantity(o.fill_m3, data!)));
  row("Usable terrace area", opts.map(o => el("div", "cell-stack", ...o.terraces.map(t =>
    el("div", "", el("span", "", `${t.id} · ${t.surface} `), quantity(t.area_m2, data!))))));
  row("Estimated ground in work area (not measured)", opts.map(o => quantity(o.inferred_area_m2, data!)));
  row("Retaining walls", opts.map(o => o.walls.length ? el("div", "cell-stack", ...o.walls.map(w =>
    el("article", "finding", el("strong", "", w.id),
      el("div", "", "Length ", quantity(w.length_m, data!)),
      el("div", "", "Maximum retained height ", quantity(w.max_height_m, data!)),
      w.combined_with.length ? el("div", "", `Combined with ${w.combined_with.join(", ")} `,
        quantity(w.combined_height_m, data!)) : null,
      el("p", "muted", w.permit === null ? statusChip("unknown", w.reason ?? "no reason recorded")
        : w.permit ? statusChip("review") : "Below screening threshold", w.permit === null ? null : ` · ${w.reason ?? "Preliminary rule screen"}`),
      action("Inspect " + w.id, () => openFinding(o.option as Slot, w.id), "quiet")))) : "No proposed walls"));
  row("Foundation drainage", opts.map(o => el("div", "finding",
    engineChip(o.drainage.status, o.drainage.reason ?? "no reason recorded"),
    o.drainage.status === "unknown" ? null : el("p", "muted", o.drainage.reason ?? "Preliminary transect screen"),
    o.drainage.min_fall_pct ? el("div", "", "Sample minimum fall ", quantity(o.drainage.min_fall_pct, data!)) : null,
    el("p", "muted small", "Individual transect locations are unavailable in the checks document."))));
  row("Drawing conflicts", opts.map(o => o.conflicts.length ? el("div", "cell-stack", ...o.conflicts.map(f =>
    el("div", "finding", engineChip(f.status), ` ${f.kind.replaceAll("_", " ")} `,
      quantity(f.overlap_m2, data!), action("Inspect " + f.a, () => openFinding(o.option as Slot, f.a), "quiet"))))
    : "No conflicts reported by this check"));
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
  // Long evidence is collapsed. Each summary says what is inside, so nothing is hidden without a count.
  const takeoff = el("details", "compare-more", el("summary", "", `Material takeoff · ${opts.length} option${opts.length === 1 ? "" : "s"}`),
    el("div", "comparison-wrap", el("table", "comparison", el("thead", "", el("tr", "", el("th", "", "Quantity"),
      ...opts.map(o => el("th", "", name(o.option as Slot))))),
      el("tbody", "", ...([["Block courses", (o: typeof opts[number]) => o.takeoff.block_courses],
        ["Base gravel", (o: typeof opts[number]) => o.takeoff.base_gravel_m3],
        ["Backfill", (o: typeof opts[number]) => o.takeoff.backfill_m3]] as const).map(([label, pick]) => {
        const title = el("th", "", label); title.scope = "row";
        return el("tr", "", title, ...opts.map(o => el("td", "", quantity(pick(o), data!))));
      })))),
    el("p", "muted", "Takeoff uses the listed rule defaults. Cut and fill ranges are in-place bank volumes."));
  const entries = Object.entries(data.rules);
  const unconfirmed = entries.filter(([, rule]) => rule.status !== "confirmed").length;
  const rules = el("details", "compare-more", el("summary", "",
    `${unconfirmed} of ${entries.length} rules are defaults or placeholders`),
    el("div", "rules-grid", ...entries.map(([key, rule]) =>
      el("div", "evidence", el("strong", "", key.split(".").at(-1)!.replaceAll("_", " ")),
        el("p", "", `${rule.value} · ${rule.status}`), el("p", "muted", rule.source)))));
  const outside = el("details", "compare-more", el("summary", "",
    `${data.not_checked.length} item${data.not_checked.length === 1 ? "" : "s"} not checked`),
    el("ul", "muted", ...data.not_checked.map(item => el("li", "", item))));
  node.append(takeoff, rules, outside);
  return { node };
}

export function deliverWorkspace(ctx: WorkspaceContext): Workspace {
  const path = `/projects/${ctx.project.id}`;
  const available = (ctx.checks.document?.options ?? []).map(o => o.option as Slot);
  const current = ctx.checks.status === "current";
  const fused = ctx.project.surface === "fused";
  const selections = new Map(available.map(slot => {
    const box = toggle(ctx.checks.names?.[slot] ?? `Option ${slot}`, current);
    const control = box.querySelector("input")!;
    control.disabled = !current;
    return [slot, { box, control }];
  }));
  const formats = ["viewer", "pdf", "dxf", "gis"];
  const formatLabels = ["Interactive viewer", "Letter landscape PDF", "Projected DXF", "GIS and CSV"];
  const formatInputs = formats.map((format, i) => ({ format, box: toggle(formatLabels[i], true) }));
  const formatSummary = el("summary", "", "File formats (all selected)");
  const showFormatCount = () => {
    const count = formatInputs.filter(item => item.box.querySelector("input")!.checked).length;
    formatSummary.textContent = `File formats (${count === formats.length ? "all selected" : `${count} of ${formats.length} selected`})`;
  };
  for (const { box } of formatInputs) box.querySelector("input")!.addEventListener("change", showFormatCount);
  const starting = select<Slot | "">([["", "First included option"]]);
  const contractor = input("", "text", "Optional name");
  const note = el("textarea");
  note.maxLength = 1600;
  note.rows = 3;
  const evidenceNote = ctx.site.pack.observations
    ? el("p", "muted small", "Paired federal surface evidence is available in Site and stays local.")
    : null;
  const acknowledgement = toggle("I understand this is a preliminary concept with unresolved checks and stated limitations.", false);
  const preview = el("div", "client-preview", el("p", "muted", "Open a preview of the existing site or a created pack."));
  const objectUrls = new Set<string>();
  let disposed = false;
  const chosen = () => [...selections].filter(([, item]) => item.control.checked).map(([slot]) => slot);
  const setStarting = () => {
    const previous = starting.value;
    starting.replaceChildren(...chosen().map(value => {
      const option = el("option", "", ctx.checks.names?.[value] ?? `Option ${value}`);
      option.value = value; return option;
    }));
    const base = el("option", "", "First included option"); base.value = ""; starting.prepend(base);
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
  const row = (delivery: Delivery, lead: boolean) => {
    const download = action("Download ZIP", () => { void open(`/deliveries/${delivery.id}/pack.zip`, true); },
      lead && delivery.current ? "primary" : "");
    // The newest pack for this revision is the next step, so the header does not repeat it on this screen.
    if (lead && delivery.current) formAction(download, "download");
    return el("article", `delivery-row${lead ? " delivery-latest" : ""}`,
      el("div", "", el("strong", "", `Revision ${delivery.revision} · ${delivery.options.join(" / ") || "Existing conditions"}`),
        el("p", "muted", `${new Date(delivery.generated).toLocaleString()} · ${(delivery.bytes / 1e6).toFixed(2)} MB${delivery.over_budget ? " · over size budget" : ""}`),
        lead ? el("p", "", delivery.current ? statusChip("current", delivery.revision) : chip("warn", "! Pack out of date")) : null),
      delivery.formats.includes("viewer") ? action("Preview delivery", () => { void open(`/deliveries/${delivery.id}/index.html`, false); }) : null,
      download);
  };
  const packs = el("section", "delivery-list");
  const items = ctx.deliveries;
  const hasPack = Boolean(items && latestDelivery(items));
  if (items === null) {
    packs.append(el("p", "warning", "Pack status unknown. Studio could not read the list of packs."));
  } else if (!items.length) {
    packs.append(el("p", "muted", "No packs created yet."));
  } else {
    const newest = [...items].sort((a, b) => Date.parse(b.generated) - Date.parse(a.generated));
    const lead = latestDelivery(items) ?? newest[0];
    const earlier = newest.filter(delivery => delivery !== lead);
    packs.append(row(lead, true));
    if (earlier.length) {
      packs.append(el("details", "compare-more", el("summary", "", `Earlier packs · ${earlier.length}`),
        ...earlier.map(delivery => row(delivery, false))));
    }
  }
  const panel = el("aside", "delivery-settings", el("h2", "", "Pack contents"),
    current ? el("p", "", statusChip("current", ctx.checks.revision)) :
      el("p", "warning", ctx.checks.status === "stale"
        ? "Results are out of date, so this pack shows existing conditions only. Run checks to include your options."
        : "Not checked yet, so this pack shows existing conditions only."),
    fused ? el("div", "warning", el("p", "", "Scan-refined terrain can't be shared yet."),
      formAction(action("Use standard terrain", () => { void ctx.run("/active-surface", { surface: "base" }, "PUT"); }, "primary"),
        "standard")) : null,
    ...[...selections.values()].map(({ box }) => box),
    el("details", "pack-option", el("summary", "", "Show first"), field("Show first", starting)),
    field("Contractor", contractor), field("Client note", note),
    el("details", "pack-option format-list", formatSummary, ...formatInputs.map(({ box }) => box)),
    evidenceNote, acknowledgement,
    formAction(action("Create client pack", () => {
      void ctx.run("/deliveries", { options: chosen(), starting_option: starting.value || null,
        formats: formatInputs.filter(i => i.box.querySelector("input")!.checked).map(i => i.format),
        contractor: contractor.value, note: note.value, acknowledged: acknowledgement.querySelector("input")!.checked });
    }, hasPack ? "" : "primary", fused), "pack"));
  const created = [el("h2", "", "Packs created"), packs];
  const grid = el("div", "delivery-grid", el("section", "preview-panel",
    el("div", "row-heading", el("h2", "", "Presentation preview"),
      action("Preview existing site", () => { void open("/artifacts/index.html", false); })),
    preview), panel);
  return { node: el("div", "review-page",
    el("div", "page-heading", el("div", "", el("h1", "", "Deliver"),
      el("p", "muted", "Create a pack for your client: 3D viewer, PDF, CAD and GIS files."))),
    // Once a pack exists for this revision it leads, and making another is a quiet, secondary action.
    ...(hasPack ? [...created, grid] : [grid, ...created])),
    dispose: () => { disposed = true; for (const url of objectUrls) URL.revokeObjectURL(url); } };
}
