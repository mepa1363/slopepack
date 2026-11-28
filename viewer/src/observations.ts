import type { Pack, Terrain } from "./pack";

/** Inspect signed source values on their common grid without changing grade or design probes. */
export function mountObservations(
  container: HTMLElement, pack: Pack, terrain: Terrain, { showHeading = true } = {},
): void {
  const receipt = pack.observations;
  const grids = terrain.observations;
  if (!receipt || !grids) return;
  const section = document.createElement("section");
  const heading = document.createElement("h2");
  heading.textContent = "Federal surface observations";
  const details = document.createElement("p");
  details.textContent = `${receipt.project} · ${receipt.acquisition} · EPSG:2955 · CGVD2013. ` +
    `${receipt.paired_cells} paired cells, ${receipt.missing_cells} missing and ${receipt.negative_cells} negative heights. Site-specific accuracy is unverified. ${receipt.attribution}`;
  const select = document.createElement("select");
  select.setAttribute("aria-label", "Observation layer");
  for (const [index, title] of ["Original terrain on the project grid", "Upper surface", "Height above source terrain"].entries()) {
    select.add(new Option(title, String(index)));
  }
  const canvas = document.createElement("canvas");
  canvas.width = terrain.width;
  canvas.height = terrain.height;
  canvas.style.cssText = "display:block;width:min(100%,460px);height:auto;image-rendering:pixelated;background:#ccc;margin:.75em 0";
  canvas.setAttribute("role", "img");
  const caption = document.createElement("p");
  const draw = () => {
    const values = grids[Number(select.value)]!;
    let min = Infinity, max = -Infinity;
    for (const v of values) if (Number.isFinite(v)) { min = Math.min(min, v); max = Math.max(max, v); }
    const ctx = canvas.getContext("2d")!;
    const img = ctx.createImageData(canvas.width, canvas.height);
    for (let i = 0; i < values.length; i++) {
      const v = values[i]!;
      if (!Number.isFinite(v)) continue;
      const shade = (v - min) / (max - min || 1);
      img.data.set([27 + 213 * shade, 67 + 163 * shade, 94 + 89 * shade, 255], i * 4);
    }
    ctx.putImageData(img, 0, 0);
    caption.textContent = Number.isFinite(min) ?
      `North up. Dark ${min.toFixed(2)} m to light ${max.toFixed(2)} m. Grey cells have no data.` :
      "No valid source cells on this grid.";
    canvas.setAttribute("aria-label", select.selectedOptions[0]!.text + ". " + caption.textContent);
  };
  select.addEventListener("change", draw);
  if (showHeading) section.append(heading);
  section.append(details, select, canvas, caption);
  container.prepend(section);
  draw();
}
