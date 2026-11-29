import React from "react";
import { createRoot } from "react-dom/client";
import { Tldraw, createShapeId, toRichText } from "tldraw";
import "tldraw/tldraw.css";
import { getAssetUrlsByImport } from "@tldraw/assets/imports.vite";
export function mountBoard(node, cards, open, key) {
  const root = createRoot(node);
  root.render(
    React.createElement(Tldraw, {
      persistenceKey: key,
      assetUrls: getAssetUrlsByImport(),
      onMount: (editor) => {
        for (const [i, c] of cards.entries()) {
          const id = createShapeId(c.id);
          if (!editor.getShape(id))
            editor.createShape({
              id,
              type: "geo",
              x: 80 + i * 280,
              y: 80,
              props: {
                geo: "rectangle",
                w: 240,
                h: 145,
                richText: toRichText(c.label),
                fill: "semi",
                color: "green",
              },
              meta: { revision: c.id },
            });
        }
        editor.on("event", (info) => {
          if (info.name === "double_click" && info.shape?.meta?.revision)
            open(info.shape.meta.revision);
        });
      },
    }),
  );
  return () => root.unmount();
}
