async () => {
  const edits = [];
  const tick = () => new Promise((r) => requestAnimationFrame(r));
  await tick();
  canvasLab.resetMetrics();
  for (let i = 0; i < 100; i++) {
    await tick();
    if (i % 4 === 0) {
      const t0 = performance.now();
      document.querySelector("#material").click();
      await tick();
      edits.push(performance.now() - t0);
      await tick();
    }
  }
  const frameMs = canvasLab.metrics().intervals.slice(1);
  const scene = canvasLab.metrics().render;
  document.querySelector("#walk").click();
  if (!canvasLab.study.walking) throw Error("Walk entry failed");
  await tick();
  const walkToSubmittedFrameMs = [];
  for (let i = 0; i < 24; i++) {
    const before = canvasLab.metrics().render.frame;
    const start = performance.now();
    document
      .querySelector(i % 2 ? '[data-walk="back"]' : '[data-walk="forward"]')
      .click();
    do {
      await tick();
    } while (canvasLab.metrics().render.frame <= before);
    walkToSubmittedFrameMs.push(performance.now() - start);
  }
  const c = document.querySelector("#world"),
    g = c.getContext("webgl2"),
    ext = g.getExtension("WEBGL_debug_renderer_info");
  const perf = performance.getEntriesByType("resource");
  return {
    frameMs,
    walkToSubmittedFrameMs,
    editToNextRafMs: edits,
    gpu: ext
      ? g.getParameter(ext.UNMASKED_RENDERER_WEBGL)
      : g.getParameter(g.RENDERER),
    viewport: [innerWidth, innerHeight],
    drawingBuffer: [c.width, c.height],
    readyAfterTwoFramesMs: canvasLab.readyMs,
    scene,
    transferredBytes: perf.reduce((s, r) => s + r.transferSize, 0),
  };
};
