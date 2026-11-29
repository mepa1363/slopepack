import aerial from "./public/aerial-source.json";
const masks = import.meta.glob("./evidence/mask-*.png", {
  query: "?url",
  import: "default",
  eager: true,
});
const imageUrl = new URL("./public/aerial.png", import.meta.url).href;

async function pixels(url) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const ctx = c.getContext("2d");
  ctx.drawImage(image, 0, 0);
  return ctx.getImageData(0, 0, 256, 256);
}
export async function review() {
  const src = await pixels(imageUrl),
    host = document.querySelector("#view");
  host.style.cssText = "height:auto;min-height:0;padding:16px";
  host.innerHTML =
    '<label>Candidate <select id="candidate"><option>canopy</option><option>building</option><option>lawn</option><option>path</option></select></label> <label>Stroke <select id="brush"><option value="add">Add / join</option><option value="cut">Erase / split</option></select></label> <button id="revert">Undo review</button> <button id="approve">Keep interpretation</button> <button id="reject">Reject</button><p><canvas width="256" height="256" id="maskReview" aria-label="Edit candidate mask on NAIP photograph"></canvas></p>';
  const c = document.querySelector("#maskReview"),
    ctx = c.getContext("2d");
  c.style.cssText =
    "width:min(68vh,94vw);height:auto;touch-action:none;image-rendering:pixelated";
  const status = document.querySelector("#status"),
    selector = document.querySelector("#candidate");
  const store = {},
    history = [];
  const paint = () => {
    const { mask, review } = store[selector.value];
    const frame = new ImageData(new Uint8ClampedArray(src.data), 256, 256);
    let area = 0;
    for (let i = 0; i < mask.length; i++)
      if (mask[i]) {
        area++;
        if (review !== "rejected") {
          frame.data[4 * i] = 0.45 * frame.data[4 * i];
          frame.data[4 * i + 1] = 0.55 * frame.data[4 * i + 1] + 110;
          frame.data[4 * i + 2] = 0.4 * frame.data[4 * i + 2] + 95;
        }
      }
    ctx.putImageData(frame, 0, 0);
    status.textContent =
      selector.value +
      " · " +
      review +
      " · " +
      (area * 0.36).toFixed(1) +
      " m² interpreted footprint · elevation unknown";
  };
  for (const name of ["canopy", "building", "lawn", "path"]) {
    const data = await pixels(masks["./evidence/mask-" + name + ".png"]);
    const mask = new Uint8Array(256 * 256);
    for (let i = 0; i < mask.length; i++)
      mask[i] = data.data[i * 4] > 0 ? 1 : 0;
    store[name] = { review: "unreviewed", mask };
  }
  let gesture = null;
  function backup() {
    const n = selector.value;
    history.push([n, structuredClone(store[n])]);
  }
  function edit(event) {
    if (!gesture) return;
    const { mask } = store[selector.value],
      rect = c.getBoundingClientRect();
    const x = ((event.clientX - rect.left) * 256) / rect.width,
      y = ((event.clientY - rect.top) * 256) / rect.height;
    const last = gesture.prev ?? [x, y],
      steps = Math.max(1, Math.ceil(Math.hypot(x - last[0], y - last[1])));
    for (let step = 1; step <= steps; step++) {
      const cx = Math.floor(last[0] + (step / steps) * (x - last[0])),
        cy = Math.floor(last[1] + (step / steps) * (y - last[1]));
      for (let j = Math.max(0, cy - 2); j <= Math.min(255, cy + 2); j++)
        for (let i = Math.max(0, cx - 2); i <= Math.min(255, cx + 2); i++)
          if ((i - cx) ** 2 + (j - cy) ** 2 <= 4)
            mask[j * 256 + i] = Number(
              document.querySelector("#brush").value === "add",
            );
    }
    gesture.prev = [x, y];
    store[selector.value].review = "corrected, awaiting acceptance";
    paint();
  }
  c.onpointerdown = (e) => {
    if (gesture) return;
    backup();
    gesture = { id: e.pointerId };
    c.setPointerCapture(e.pointerId);
    edit(e);
  };
  c.onpointermove = (e) => {
    if (gesture?.id === e.pointerId) edit(e);
  };
  c.onpointerup = (e) => {
    if (gesture?.id === e.pointerId) gesture = null;
  };
  c.onpointercancel = (e) => {
    if (gesture?.id === e.pointerId) {
      gesture = null;
      undo();
    }
  };
  function undo() {
    const entry = history.pop();
    if (entry) {
      selector.value = entry[0];
      store[entry[0]] = entry[1];
      paint();
    }
  }
  document.querySelector("#revert").onclick = undo;
  for (const [id, state] of [
    ["approve", "accepted interpretation"],
    ["reject", "rejected"],
  ])
    document.querySelector("#" + id).onclick = () => {
      backup();
      store[selector.value].review = state;
      paint();
    };
  selector.onchange = paint;
  paint();
  document.querySelector("#credit").textContent =
    "USDA NAIP · 29 May 2024 · 0.6 m sampling · image interpretation";
  window.semanticReview = () => ({
    name: selector.value,
    review: store[selector.value].review,
    source: aerial.item,
    locked: false,
    mask: Array.from(store[selector.value].mask),
  });
}
