import { access, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { build } from "vite";
const [workspace, outputDir] = process.argv.slice(2);
if (!workspace || !outputDir)
  throw new Error(
    "Usage: node build_offline.mjs <workspace.slopepack> <comparison-directory>",
  );
const dir = path.resolve(outputDir);
const editor = path.dirname(fileURLToPath(import.meta.url));
const result = await build({
  root: editor,
  configFile: false,
  logLevel: "warn",
  resolve: { dedupe: ["three"] },
  build: {
    target: "es2022",
    write: false,
    lib: {
      entry: path.join(editor, "property.js"),
      formats: ["iife"],
      name: "SlopePackFieldView",
    },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
const bundle = result[0].output.find((f) => f.type === "chunk").code;
const archive = await readFile(workspace);
const css = await readFile(path.join(editor, "property.css"), "utf8");
const diagnostic = JSON.parse(
  await readFile(path.join(dir, "terrain-comparison.json"), "utf8"),
);
if (
  createHash("sha256").update(archive).digest("hex") !==
  diagnostic.workspace_sha256
)
  throw new Error(
    "Rerun the terrain comparison against this workspace before building",
  );
const federal = diagnostic.shared_support_federal;
const municipal = diagnostic.shared_support_municipal;
function offset(value) {
  if (!Number.isFinite(value))
    throw new Error("Expected a finite terrain difference");
  return Math.abs(value).toFixed(2) + (value < 0 ? " m below" : " m above");
}
const evidence =
  federal.count > 0
    ? "Across " +
      Number(federal.count).toLocaleString("en-US") +
      " shared scan points, the median point is " +
      offset(federal.median_scan_minus_terrain_m) +
      " federal terrain and " +
      offset(municipal.median_scan_minus_terrain_m) +
      " municipal terrain. Field accuracy awaits independent measurements."
    : "No scan points overlap measured ground in both models.";
const fieldLink = await access(path.join(dir, "field-review.html")).then(
  () => '<a href="field-review.html">Field verification</a>',
  () => '<a href="terrain-comparison.json">Terrain comparison</a>',
);
const openArchive = `const b=Uint8Array.from(atob(document.querySelector("#archive").textContent),c=>c.charCodeAt(0));const transfer=new DataTransfer();transfer.items.add(new File([b],"yard.slopepack"));const file=document.querySelector("#file");file.files=transfer.files;file.dispatchEvent(new Event("change"));`;
const html = (await readFile(path.join(editor, "property.html"), "utf8"))
  .replace(
    '<link rel="stylesheet" href="./property.css" />',
    () => "<style>" + css + "</style>",
  )
  .replace('<a href="./">← Design canvas</a>', fieldLink)
  .replace('<label class="file"', '<label hidden class="file"')
  .replace(
    '<section id="layers">',
    () => "<p>" + evidence + '</p><section id="layers">',
  )
  .replace(
    '<script type="module" src="./property.js"></script>',
    () =>
      '<script type="application/octet-stream" id="archive">' +
      archive.toString("base64") +
      "</script><script>" +
      bundle.replace(/<\/script/gi, "<\\/script") +
      "<\/script><script>" +
      openArchive +
      "<\/script>",
  );
if (!html.includes(evidence) || !html.includes(openArchive))
  throw new Error("Viewer template mismatch");
await writeFile(path.join(dir, "open-yard.html"), html, {
  mode: 0o600,
  flag: "wx",
});
