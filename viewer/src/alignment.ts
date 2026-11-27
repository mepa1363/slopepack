import type { AlignmentScan, Pack, Point, Terrain } from "./pack";
import { readingAt } from "./probe";

export type XYZ = [number, number, number];
export type AlignmentPane = "scan" | "map";

interface Pair {
  index: number;
  source: XYZ;
  target: XYZ; // Pack-local easting, northing and height.
}

interface Pose {
  translation: XYZ;
  yaw: number;
}

interface Solution {
  pose: Pose;
  residuals: number[];
  rmse: number;
}

export function transformPoint(p: XYZ, pose: Pose): XYZ {
  const c = Math.cos(pose.yaw), s = Math.sin(pose.yaw);
  return [
    c * p[0] - s * p[1] + pose.translation[0],
    s * p[0] + c * p[1] + pose.translation[1],
    p[2] + pose.translation[2],
  ];
}

function centroid(points: XYZ[]): XYZ {
  const sums: XYZ = [0, 0, 0];
  for (const p of points) {
    sums[0] += p[0];
    sums[1] += p[1];
    sums[2] += p[2];
  }
  return [sums[0] / points.length, sums[1] / points.length, sums[2] / points.length];
}

function solve(pairs: Pair[], minimumBaseline: number): Solution | null {
  if (pairs.length < 3) return null;
  const a = centroid(pairs.map(p => p.source));
  const b = centroid(pairs.map(p => p.target));
  let cross = 0, dot = 0, sxx = 0, txx = 0;
  for (const { source, target } of pairs) {
    const x = source[0] - a[0], y = source[1] - a[1];
    const u = target[0] - b[0], v = target[1] - b[1];
    cross += x * v - y * u;
    dot += x * u + y * v;
    sxx += x * x + y * y;
    txx += u * u + v * v;
  }
  const spread = Math.min(sxx, txx) / pairs.length;
  if (spread < minimumBaseline ** 2 || Math.hypot(cross, dot) <= 1e-6 * Math.sqrt(sxx * txx))
    return null;
  const yaw = Math.atan2(cross, dot);
  const rotated = transformPoint(a, { yaw, translation: [0, 0, 0] });
  const pose: Pose = {
    yaw,
    translation: [b[0] - rotated[0], b[1] - rotated[1], b[2] - rotated[2]],
  };
  const residuals = pairs.map(({ source, target }) => {
    const p = transformPoint(source, pose);
    return Math.hypot(p[0] - target[0], p[1] - target[1], p[2] - target[2]);
  });
  return { pose, residuals, rmse: Math.sqrt(residuals.reduce((sum, r) => sum + r * r, 0) / pairs.length) };
}

class Viewport {
  private center: Point = [0, 0];
  private scale = 1;
  private zoom = 1;

  constructor(readonly canvas: HTMLCanvasElement) {}

  frame(points: Point[]): void {
    let left = Infinity, right = -Infinity, bottom = Infinity, top = -Infinity;
    for (const [x, y] of points) {
      left = Math.min(left, x);
      right = Math.max(right, x);
      bottom = Math.min(bottom, y);
      top = Math.max(top, y);
    }
    this.center = [(left + right) / 2, (bottom + top) / 2];
    this.scale = Math.min((this.canvas.width - 50) / Math.max(0.1, right - left),
      (this.canvas.height - 50) / Math.max(0.1, top - bottom));
    this.zoom = 1;
  }

  project([x, y]: Point): Point {
    return [
      this.canvas.width / 2 + (x - this.center[0]) * this.scale * this.zoom,
      this.canvas.height / 2 - (y - this.center[1]) * this.scale * this.zoom,
    ];
  }

  inverse([x, y]: Point): Point {
    return [
      this.center[0] + (x - this.canvas.width / 2) / (this.scale * this.zoom),
      this.center[1] - (y - this.canvas.height / 2) / (this.scale * this.zoom),
    ];
  }

  screen(point: Point): { x: number; y: number } {
    const r = this.canvas.getBoundingClientRect();
    const [x, y] = this.project(point);
    return { x: r.left + x * r.width / this.canvas.width, y: r.top + y * r.height / this.canvas.height };
  }

  private pixel(event: MouseEvent): Point {
    const r = this.canvas.getBoundingClientRect();
    return [
      (event.clientX - r.left) * this.canvas.width / r.width,
      (event.clientY - r.top) * this.canvas.height / r.height,
    ];
  }

  handle(pick: (pixel: Point) => void, redraw: () => void): void {
    let drag: { pointer: number; start: Point; center: Point; moved: boolean } | null = null;
    this.canvas.addEventListener("pointerdown", event => {
      if (event.button !== 0 || !event.isPrimary) return;
      drag = { pointer: event.pointerId, start: this.pixel(event), center: this.center, moved: false };
      this.canvas.setPointerCapture(event.pointerId);
    });
    this.canvas.addEventListener("pointermove", event => {
      if (!drag || drag.pointer !== event.pointerId) return;
      const [x, y] = this.pixel(event);
      const dx = x - drag.start[0], dy = y - drag.start[1];
      if (Math.hypot(dx, dy) > 5) drag.moved = true;
      if (drag.moved) {
        this.center = [drag.center[0] - dx / (this.scale * this.zoom),
          drag.center[1] + dy / (this.scale * this.zoom)];
        redraw();
      }
    });
    this.canvas.addEventListener("pointerup", event => {
      if (!drag || drag.pointer !== event.pointerId) return;
      const select = !drag.moved;
      drag = null;
      if (select) pick(this.pixel(event));
    });
    this.canvas.addEventListener("pointercancel", () => { drag = null; });
    this.canvas.addEventListener("wheel", event => {
      event.preventDefault();
      const pixel = this.pixel(event), before = this.inverse(pixel);
      this.zoom = Math.min(20, Math.max(1, this.zoom * (event.deltaY < 0 ? 1.25 : 0.8)));
      const after = this.inverse(pixel);
      this.center = [this.center[0] + before[0] - after[0], this.center[1] + before[1] - after[1]];
      redraw();
    }, { passive: false });
  }
}

function closest(points: Point[], pixel: Point, view: Viewport, radius: number): number | null {
  let best = radius ** 2;
  let result: number | null = null;
  for (let i = 0; i < points.length; i++) {
    const [x, y] = view.project(points[i]);
    const distance = (x - pixel[0]) ** 2 + (y - pixel[1]) ** 2;
    if (distance < best) {
      best = distance;
      result = i;
    }
  }
  return result;
}

function line(c: CanvasRenderingContext2D, view: Viewport, items: Point[]): void {
  if (!items.length) return;
  c.beginPath();
  c.moveTo(...view.project(items[0]));
  for (const item of items.slice(1)) c.lineTo(...view.project(item));
  c.stroke();
}

function marker(c: CanvasRenderingContext2D, [x, y]: Point, name: string): void {
  c.beginPath();
  c.fillStyle = "#a53215";
  c.arc(x, y, 10, 0, 2 * Math.PI);
  c.fill();
  c.font = "bold 12px system-ui";
  c.fillStyle = "white";
  c.textAlign = "center";
  c.fillText(name, x, y + 4);
}

export function mountAlignment(
  host: HTMLElement,
  pack: Pack,
  terrain: Terrain,
  scan: AlignmentScan,
  applied: (points: XYZ[] | null) => void,
): { redraw: () => void; screen: (pane: AlignmentPane, p: XYZ) => { x: number; y: number } } {
  host.innerHTML =
    '<p>Pick a feature on the scan, then pick its match on the site map. Drag to pan and scroll to zoom.</p>' +
    '<div class="alignment-panes"><figure><figcaption>Scan <select aria-label="Scan view">' +
    '<option value="top">Plan</option><option value="east">X / height</option>' +
    '<option value="north">Y / height</option></select></figcaption>' +
    '<canvas id="alignment-scan" aria-label="Pick on scan" width="650" height="420"></canvas></figure>' +
    '<figure><figcaption>Site map · grid north up</figcaption>' +
    '<canvas id="alignment-map" aria-label="Pick on site map" width="650" height="420"></canvas></figure></div>' +
    '<p id="alignment-status" role="status"></p>' +
    '<div class="alignment-actions"><button id="alignment-apply">Apply alignment</button>' +
    '<button id="alignment-download">Download seed</button><button id="alignment-undo">Undo last pair</button>' +
    '<button id="alignment-clear">Clear pairs</button></div>' +
    '<table id="alignment-pairs"><thead><tr><th>Pair</th><th>Residual</th></tr></thead><tbody></tbody></table>' +
    '<p class="muted" id="alignment-provenance"></p>';

  const scanPane = new Viewport(host.querySelector<HTMLCanvasElement>("#alignment-scan")!);
  const mapPane = new Viewport(host.querySelector<HTMLCanvasElement>("#alignment-map")!);
  const viewSelect = host.querySelector<HTMLSelectElement>("select")!;
  const status = host.querySelector<HTMLElement>("#alignment-status")!;
  const apply = host.querySelector<HTMLButtonElement>("#alignment-apply")!;
  const download = host.querySelector<HTMLButtonElement>("#alignment-download")!;
  const undo = host.querySelector<HTMLButtonElement>("#alignment-undo")!;
  const clear = host.querySelector<HTMLButtonElement>("#alignment-clear")!;
  const rows = host.querySelector<HTMLTableSectionElement>("tbody")!;
  host.querySelector("#alignment-provenance")!.textContent =
    `${scan.source} · acquired ${scan.acquired} · ${pack.origin.crs} · heights ${pack.origin.vdatum}`;

  const parcel = pack.layers.parcel.polygons.flat();
  const bounds: Point[] = parcel.flat();
  mapPane.frame(bounds);
  const scanXY = (p: XYZ): Point =>
    viewSelect.value === "top" ? [p[0], p[1]] : [viewSelect.value === "east" ? p[0] : p[1], p[2]];
  let scanPoints = scan.points.map(scanXY);
  scanPane.frame(scanPoints);
  const spots = pack.layers.spots.filter(spot => spot.status === "measured");
  const mapPoints: Point[] = spots.map(spot => [spot.x, spot.y]);

  const pairs: Pair[] = [];
  let pending: number | null = null;
  let solution: Solution | null = null;
  let accepted: Pose | null = null;
  let overlay: XYZ[] | null = null;

  const draw = (): void => {
    const sc = scanPane.canvas.getContext("2d")!, mc = mapPane.canvas.getContext("2d")!;
    sc.clearRect(0, 0, scanPane.canvas.width, scanPane.canvas.height);
    mc.clearRect(0, 0, mapPane.canvas.width, mapPane.canvas.height);
    sc.fillStyle = "#3c7466";
    for (const p of scanPoints) {
      const [x, y] = scanPane.project(p);
      sc.fillRect(x - 2, y - 2, 4, 4);
    }
    mc.lineWidth = 1.4;
    mc.strokeStyle = "#998261";
    for (const contour of pack.layers.contours) line(mc, mapPane, contour.line);
    mc.strokeStyle = "#636e75";
    for (const f of pack.layers.footprints)
      for (const polygon of f.polygons) for (const ring of polygon) line(mc, mapPane, ring);
    mc.strokeStyle = "#3c7466";
    mc.lineWidth = 2.5;
    for (const ring of parcel) line(mc, mapPane, ring);
    mc.fillStyle = "#376b71";
    for (const p of mapPoints) {
      const [x, y] = mapPane.project(p);
      mc.fillRect(x - 3, y - 3, 6, 6);
    }
    if (overlay) {
      mc.fillStyle = "#8b431b";
      for (const [x, y] of overlay) {
        const [u, v] = mapPane.project([x, y]);
        mc.fillRect(u - 1, v - 1, 2, 2);
      }
    }
    pairs.forEach((pair, index) => {
      const label = String(index + 1);
      marker(sc, scanPane.project(scanXY(pair.source)), label);
      marker(mc, mapPane.project([pair.target[0], pair.target[1]]), label);
    });
    if (pending !== null) marker(sc, scanPane.project(scanPoints[pending]), "?");
  };

  const refresh = (message?: string): void => {
    solution = solve(pairs, scan.rms_limit_m);
    const limit = scan.rms_limit_m.toFixed(2);
    const usable = solution !== null && solution.rmse <= scan.rms_limit_m;
    apply.disabled = !usable || pending !== null;
    download.disabled = accepted === null || !usable;
    undo.disabled = pending === null && pairs.length === 0;
    clear.disabled = undo.disabled;
    rows.replaceChildren(...pairs.map((_pair, i) => {
      const row = document.createElement("tr");
      row.insertCell().textContent = String(i + 1);
      row.insertCell().textContent = solution ? `${solution.residuals[i].toFixed(2)} m` : "—";
      return row;
    }));
    const rounded = solution?.rmse.toFixed(2);
    const shownRms = !usable && rounded === limit ? `> ${limit}` : rounded;
    const fitText = solution
      ? `RMSE ${shownRms} m · limit ${limit} m. ${usable ? "" : "Residual exceeds the limit."}`
      : pairs.length < 3 ? "Add at least three distinct pairs." : "Choose pairs with a clear horizontal baseline.";
    const action = accepted ? "Alignment preview applied." :
      pending === null ? "Pick a scan point." : "Pick the matching site point.";
    status.textContent = message ?? `${pairs.length} pairs · ${fitText} ${action}`;
    draw();
  };

  const invalidate = (): void => {
    if (accepted) applied(null);
    accepted = null;
    overlay = null;
  };

  scanPane.handle(pixel => {
    const index = closest(scanPoints, pixel, scanPane, 14);
    if (index === null) return refresh("Select a visible scan point.");
    if (pairs.some(pair => pair.index === index)) return refresh("That scan point already has a match.");
    invalidate();
    pending = index;
    refresh();
  }, draw);
  mapPane.handle(pixel => {
    if (pending === null) return refresh("Pick a scan point first.");
    const index = closest(mapPoints, pixel, mapPane, 11);
    const [x, y] = index === null ? mapPane.inverse(pixel) : mapPoints[index];
    const picked = index === null ? readingAt(pack, terrain, x, y) : spots[index];
    if (picked?.status !== "measured") return refresh("Pick a point on measured terrain.");
    const target: XYZ = [x, y, picked.h - pack.origin.h];
    if (pairs.some(pair => Math.hypot(pair.target[0] - x, pair.target[1] - y) < 1e-3))
      return refresh("That site point already has a match.");
    pairs.push({ index: pending, source: scan.points[pending], target });
    pending = null;
    refresh();
  }, draw);

  viewSelect.addEventListener("change", () => {
    scanPoints = scan.points.map(scanXY);
    scanPane.frame(scanPoints);
    draw();
  });
  undo.addEventListener("click", () => {
    invalidate();
    if (pending !== null) pending = null;
    else pairs.pop();
    refresh();
  });
  clear.addEventListener("click", () => {
    invalidate();
    pending = null;
    pairs.length = 0;
    refresh();
  });
  apply.addEventListener("click", () => {
    if (pending !== null || !solution || solution.rmse > scan.rms_limit_m) return;
    accepted = solution.pose;
    overlay = scan.points.map(p => transformPoint(p, accepted!));
    applied(overlay);
    refresh();
  });
  download.addEventListener("click", () => {
    if (!accepted || !solution || solution.rmse > scan.rms_limit_m) return;
    const [x, y, z] = accepted.translation;
    const seed = {
      version: 2, crs: pack.origin.crs, vertical_datum: pack.origin.vdatum, scan_sha256: scan.sha256,
      input_up_axis: scan.input_up_axis,
      parameters: {
        x: x + pack.origin.e, y: y + pack.origin.n, z: z + pack.origin.h,
        heading_deg: (accepted.yaw * 180 / Math.PI + 360) % 360,
      },
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(seed, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "scan-alignment.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  refresh();
  return { redraw: draw, screen: (pane, p) => pane === "scan" ?
    scanPane.screen(scanXY(p)) : mapPane.screen([p[0], p[1]]) };
}
