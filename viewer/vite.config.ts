import { defineConfig, type Plugin } from "vite";
import solid from "@solidjs/vite-plugin";

// Inline the built JS into index.html so the pack is one file that opens from file://.
function inlineBundle(): Plugin {
  return {
    name: "slopepack-inline-bundle",
    enforce: "post",
    async generateBundle(_options, bundle) {
      const html = Object.values(bundle).find((f) => f.type === "asset" && f.fileName === "index.html");
      if (!html || html.type !== "asset") throw new Error("index.html not in the bundle");
      let text = String(html.source);
      for (const [name, file] of Object.entries(bundle)) {
        if (file.type !== "chunk") continue;
        const tag = new RegExp(`<script type="module"[^>]*src="[^"]*${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"[^>]*></script>`);
        if (!tag.test(text)) throw new Error(`no script tag for ${name}`);
        const stream = new Blob([file.code]).stream().pipeThrough(new CompressionStream("gzip"));
        const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
        const code = btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(""));
        text = text.replace(tag, () => "");
        // Load the compressed module from memory so the pack still works from file://.
        text = text.replace("</body>", () => `<script type="module">
const bytes = Uint8Array.from(atob("${code}"), char => char.charCodeAt(0));
const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
const module = URL.createObjectURL(new Blob([await new Response(stream).arrayBuffer()], { type: "text/javascript" }));
try {
  await import(module);
} finally {
  URL.revokeObjectURL(module);
}
</script>\n</body>`);
        delete bundle[name];
      }
      html.source = text;
      const left = Object.keys(bundle).filter((k) => k !== "index.html");
      if (left.length) throw new Error(`not inlined (would break on file://): ${left.join(", ")}`);
    },
  };
}

export default defineConfig({
  plugins: [solid(), inlineBundle()],
  optimizeDeps: { exclude: ["@ui-sdk/core"] },
  base: "./",
  build: {
    target: "es2022",
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
    modulePreload: false,
    rolldownOptions: { output: { codeSplitting: false } },
  },
});
