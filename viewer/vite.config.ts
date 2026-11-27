import { defineConfig, type Plugin } from "vite";

// Inline the built JS into index.html so the pack is one file that opens from file://.
function inlineBundle(): Plugin {
  return {
    name: "slopepack-inline-bundle",
    enforce: "post",
    generateBundle(_options, bundle) {
      const html = Object.values(bundle).find((f) => f.type === "asset" && f.fileName === "index.html");
      if (!html || html.type !== "asset") throw new Error("index.html not in the bundle");
      let text = String(html.source);
      for (const [name, file] of Object.entries(bundle)) {
        if (file.type !== "chunk") continue;
        const tag = new RegExp(`<script type="module"[^>]*src="[^"]*${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}"[^>]*></script>`);
        if (!tag.test(text)) throw new Error(`no script tag for ${name}`);
        const code = file.code.replace(/<\/script/gi, "<\\/script");
        text = text.replace(tag, () => "");
        // module code goes last, after the data slots it reads
        text = text.replace("</body>", () => `<script type="module">${code}</script>\n</body>`);
        delete bundle[name];
      }
      html.source = text;
    },
  };
}

export default defineConfig({
  plugins: [inlineBundle()],
  build: {
    target: "es2022",
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
    modulePreload: false,
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
