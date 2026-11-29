import React from "react";
import { createRoot } from "react-dom/client";
import "@excalidraw/excalidraw/index.css";
import {
  Excalidraw,
  convertToExcalidrawElements,
} from "@excalidraw/excalidraw";
export function mountBoard(node, cards, open, key) {
  const root = createRoot(node);
  const files = {};
  const elements = [];
  let cache;
  try {
    cache = JSON.parse(localStorage.getItem(key));
  } catch {}
  const cached = cache?.elements ?? [];
  for (const [i, card] of cards.entries()) {
    const fileId = card.id.replaceAll("-", "") + "preview";
    files[fileId] = {
      id: fileId,
      mimeType: "image/jpeg",
      dataURL: card.thumb,
      created: 0,
    };
    const old = cached.find((e) => e.id === card.id);
    const x = old?.x ?? 80 + i * 290,
      y = old?.y ?? 100;
    const height = 260 * (card.aspect ? 1 / card.aspect : 9 / 16);
    elements.push(
      {
        type: "image",
        id: card.id,
        fileId,
        x,
        y,
        width: 260,
        height,
        link: "#revision=" + card.id,
        customData: { revision: card.id },
      },
      {
        type: "text",
        id: card.id + "-label",
        x,
        y: y + height + 12,
        text: card.label,
        fontSize: 18,
        fontFamily: 2,
      },
    );
  }
  const ids = new Set(elements.map((e) => e.id));
  const restored = [
    ...convertToExcalidrawElements(elements, { regenerateIds: false }),
    ...cached.filter((e) => !ids.has(e.id)),
  ];
  root.render(
    React.createElement(Excalidraw, {
      initialData: {
        elements: restored,
        files,
        appState: { viewBackgroundColor: "#f5f3ea", ...cache?.view },
      },
      UIOptions: {
        canvasActions: {
          export: false,
          loadScene: false,
          saveToActiveFile: false,
        },
      },
      onLinkOpen: (el, event) => {
        if (el.customData?.revision) {
          event.preventDefault();
          open(el.customData.revision);
        }
      },
      onChange: (els, state) => {
        localStorage.setItem(
          key,
          JSON.stringify({
            elements: els,
            view: {
              scrollX: state.scrollX,
              scrollY: state.scrollY,
              zoom: state.zoom,
            },
          }),
        );
      },
    }),
  );
  return () => root.unmount();
}
