import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import { createHash } from 'node:crypto';
import { chromium } from 'playwright';

const root = new URL('./', import.meta.url);
const out = new URL('evidence/', root);
const endpoint = process.env.MAP_URL ?? 'http://127.0.0.1:4178/context/';
const browser = await chromium.launch({
  channel: process.env.CHROME_CHANNEL ?? 'chrome',
  headless: true,
});
const remoteRequests = [],
  errors = [];
const context = await browser.newContext({
  viewport: { width: 1200, height: 760 },
  deviceScaleFactor: 1,
});
const page = await context.newPage();
page.on('pageerror', (e) => errors.push(String(e)));
page.on('request', (r) => {
  if (r.url().startsWith('http') && new URL(r.url()).origin !== new URL(endpoint).origin)
    remoteRequests.push(r.url());
});
const wait = () => page.waitForFunction(() => window.mapStudy?.ready, null, { timeout: 20000 });
async function coords(path) {
  return page.evaluate((points) => {
    const s = window.mapStudy,
      rect = s.map.getCanvas().getBoundingClientRect();
    return points.map((p) => {
      const q = s.map.project(s.toGeo(p));
      return [rect.x + q.x, rect.y + q.y];
    });
  }, path);
}
async function freehand(ps) {
  await page.click('#draw');
  await page.waitForTimeout(180);
  const screen = await coords(ps);
  await page.mouse.move(...screen[0]);
  await page.mouse.down();
  for (const q of screen.slice(1)) await page.mouse.move(...q, { steps: 7 });
  await page.mouse.up();
  await page.waitForTimeout(150);
}
const snap = async (name) => page.screenshot({ path: new URL(name, out).pathname });
const status = () => page.locator('#status').innerText();
const objects = () => page.evaluate(() => window.mapStudy.objects);
async function pathDraw() {
  await page.selectOption('#kind', 'path');
  await page.click('#draw');
  await page.waitForTimeout(180);
  const path = await coords([
    [-8, -6],
    [-4, -6],
    [0, -8],
    [4, -6],
  ]);
  for (const q of path.slice(0, -1)) await page.mouse.click(...q);
  await page.mouse.dblclick(...path.at(-1));
  await page.waitForTimeout(200);
}
async function fps() {
  return page.evaluate(async () => {
    const { map } = window.mapStudy;
    let times = [],
      last,
      begin = performance.now(),
      bearing = map.getBearing();
    // Each sampled event completed a MapLibre render, including its custom layer.
    return await new Promise((resolve) => {
      function onFrame() {
        const now = performance.now();
        if (last) times.push(now - last);
        last = now;
        if (times.length === 90) {
          map.off('render', onFrame);
          map.setBearing(bearing);
          const sorted = [...times].sort((a, b) => a - b);
          resolve({
            frames: times.length,
            elapsedMs: now - begin,
            fps: (1000 * times.length) / times.reduce((a, b) => a + b, 0),
            p95FrameMs: sorted[Math.ceil(0.95 * times.length) - 1],
          });
        } else map.setBearing(bearing + 0.06 * (1 + times.length));
      }
      map.on('render', onFrame);
      map.triggerRepaint();
    });
  });
}
try {
  await page.goto(endpoint);
  await wait();
  const results = {
    observedAt: new Date().toISOString(),
    browser: browser.version(),
    os: os.version(),
    cpu: os.cpus()[0]?.model,
    ramBytes: os.totalmem(),
    viewport: [1200, 760],
    network: 'loopback local assets, warm dev optimizer',
    hardwareGraphics: null,
  };
  results.firstUsableMs = await page.evaluate(() => performance.now());
  results.hardwareGraphics = await page.evaluate(() => {
    const gl = window.mapStudy.map.getCanvas().getContext('webgl2');
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : null;
  });
  await page.click('#district');
  await page.waitForTimeout(220);
  await snap('districts.png');
  await page.click('#site');
  await page.waitForTimeout(120);
  results.coordinateGrid = await page.evaluate(() => {
    const { toWorld, toGeo } = window.mapStudy;
    let max = 0,
      count = 0;
    for (let x = -12; x <= 12; x += 0.5)
      for (let y = -10; y <= 10; y += 0.5) {
        const q = toWorld(toGeo([x, y]));
        max = Math.max(max, Math.hypot(q[0] - x, q[1] - y));
        count++;
      }
    const points = [
      [-3, -2],
      [3, -2],
      [3, 2],
      [-3, 2],
    ].map((p) => toWorld(toGeo(p)));
    const length = Math.hypot(points[1][0] - points[0][0], points[1][1] - points[0][1]);
    return { samples: count, maximumRoundTripM: max, knownLengthM: 6, recoveredLengthM: length };
  });
  assert(results.coordinateGrid.maximumRoundTripM < 0.01);
  // Four cameras, pixel difference of independently projected horizontal ground controls.
  results.customLayerProjection = [];
  for (const [pitch, bearing] of [
    [0, 0],
    [35, 0],
    [50, 25],
    [50, -130],
  ]) {
    await page.evaluate(
      ([pitch, bearing]) => window.mapStudy.map.jumpTo({ pitch, bearing }),
      [pitch, bearing],
    );
    await page.waitForTimeout(150);
    results.customLayerProjection.push(
      await page.evaluate(() => {
        const { map, layer, toGeo } = window.mapStudy,
          m = layer.lastMatrix;
        const r = map.getCanvas().getBoundingClientRect();
        const errors = [
          [-12, -10],
          [12, -10],
          [12, 10],
          [-12, 10],
          [0, 0],
        ].map(([e, n]) => {
          const v = [e, 0, -n, 1],
            clip = [0, 1, 2, 3].map((i) => v.reduce((sum, a, j) => sum + a * m[4 * j + i], 0));
          const projected = [
            ((1 + clip[0] / clip[3]) * r.width) / 2,
            ((1 - clip[1] / clip[3]) * r.height) / 2,
          ];
          const q = map.project(toGeo([e, n]));
          return Math.hypot(q.x - projected[0], q.y - projected[1]);
        });
        return {
          pitch: map.getPitch(),
          bearing: map.getBearing(),
          landmarks: errors.length,
          maxErrorPx: Math.max(...errors),
        };
      }),
    );
  }
  const corners = [
    [-2, -3],
    [4, -3],
    [4, 1],
    [-2, 1],
    [-2, -3],
  ];
  await page.click('#site');
  await freehand(corners);
  assert.equal(await page.locator('#attach').isEnabled(), true, await status());
  results.unanchoredBeforeCommit = (await objects()).length === 0;
  await snap('draft.png');
  await page.click('#rotate');
  await page.waitForTimeout(200);
  const before = await page.evaluate(() => window.mapStudy.points);
  const edges = (ps) =>
    ps.map((a, i) => Math.hypot(ps[(i + 1) % ps.length][0] - a[0], ps[(i + 1) % ps.length][1] - a[1]));
  results.freehandInput = { edgeLengthsM: edges(before) };
  const limits = [0.03, 0.02, 0.03, 0.02],
    targets = [6, 4, 6, 4];
  results.freehandInput.dimensionGate = edges(before).every(
    (v, i) => Math.abs(v - targets[i]) <= limits[i],
  );
  await page.fill('#length', '6');
  await page.fill('#width', '4');
  await page.click('#size');
  await page.waitForTimeout(180);
  const corrected = await page.evaluate(() => window.mapStudy.points);
  results.numericCorrection = {
    targetM: targets,
    edgeLengthsM: edges(corrected),
    dimensionGate: edges(corrected).every((v, i) => Math.abs(v - targets[i]) <= limits[i]),
  };
  assert(results.numericCorrection.dimensionGate);
  await page.click('#attach');
  await page.waitForTimeout(150);
  const deck = (await objects()).at(-1);
  assert.equal(deck.kind, 'deck');
  results.freehandDeck = {
    vertices: deck.points.length,
    levelM: deck.level,
    edgeLengthsM: deck.points.map((a, i) => {
      const b = deck.points[(i + 1) % deck.points.length];
      return Math.hypot(a[0] - b[0], a[1] - b[1]);
    }),
  };
  await pathDraw();
  assert.equal(await page.locator('#attach').isEnabled(), true, await status());
  await page.click('#attach');
  await page.waitForTimeout(120);
  await page.selectOption('#kind', 'area');
  await freehand([
    [5, 3],
    [9, 3],
    [9, 6],
    [5, 6],
    [5, 3],
  ]);
  assert.equal(await page.locator('#attach').isEnabled(), true, await status());
  await page.click('#attach');
  await page.waitForTimeout(100);
  const accepted = await objects();
  assert.deepEqual(
    accepted.map((o) => o.kind),
    ['deck', 'path', 'area'],
  );
  const deckCenter = accepted[0].points.reduce(([x, y], p) => [x + p[0] / 4, y + p[1] / 4], [0, 0]);
  const [screenCenter] = await coords([deckCenter]);
  await page.mouse.click(...screenCenter);
  await page.waitForTimeout(120);
  results.proposalSelection = await page.evaluate(() => window.mapStudy.selectedId);
  assert.equal(results.proposalSelection, accepted[0].id);
  const snapTarget = accepted[0].points[2];
  await freehand([
    [snapTarget[0] + 0.045, snapTarget[1] + 0.015],
    [8, 0],
    [8, 2],
    [snapTarget[0] + 0.045, snapTarget[1] + 0.015],
  ]);
  results.canonicalSnap = await page.evaluate(() => ({
    count: window.mapStudy.snapCount,
    points: window.mapStudy.points,
  }));
  assert(results.canonicalSnap.count >= 1);
  assert(results.canonicalSnap.points.some((p) => p[0] === snapTarget[0] && p[1] === snapTarget[1]));
  await page.click('#clear');
  results.rawSamples = await page.evaluate(() =>
    window.mapStudy.history.state.strokes.map((s) => ({
      samples: s.samples.length,
      allUnanchored: s.samples.every((p) => p.hit === null),
    })),
  );
  await page.click('#undo');
  assert.equal((await objects()).length, 2);
  await page.click('#redo');
  assert.deepEqual(await objects(), accepted);
  await page.reload();
  await wait();
  assert.deepEqual(await objects(), accepted);
  results.persistence = {
    equalAfterUndoRedo: true,
    equalAfterReload: true,
    objects: accepted.length,
    sha256: createHash('sha256').update(JSON.stringify(accepted)).digest('hex'),
  };
  await freehand([
    [0, -7],
    [4, -3],
    [0, -3],
    [4, -7],
    [0, -7],
  ]);
  results.crossedFootprint = {
    status: await status(),
    disabled: await page.locator('#attach').isDisabled(),
    count: (await objects()).length,
  };
  assert(results.crossedFootprint.disabled);
  await snap('invalid.png');
  await page.click('#clear');
  await page.click('#pitch');
  await page.selectOption('#kind', 'deck');
  await freehand([
    [-2, 4],
    [1, 4],
    [1, 7],
    [-2, 7],
    [-2, 4],
  ]);
  const rawPlan = await page.evaluate(() => window.mapStudy.points);
  assert(await page.locator('#attach').isDisabled());
  await page.click('#mesh');
  await page.waitForTimeout(180);
  const actualGround = await page.evaluate(() => window.mapStudy.points);
  results.pitchGesture = {
    pitch: 50,
    heldUntilResolved: true,
    attachedToVisibleTerrain: await page.locator('#attach').isEnabled(),
    objectCount: (await objects()).length,
    maxHorizontalCorrectionM: Math.max(
      ...rawPlan.map((p, i) => Math.hypot(p[0] - actualGround[i][0], p[1] - actualGround[i][1])),
    ),
  };
  assert(results.pitchGesture.attachedToVisibleTerrain, await status());
  results.inputToRender = await page.evaluate(() => {
    const sorted = [...window.mapStudy.inputToFrame].sort((a, b) => a - b);
    return {
      samples: sorted.length,
      p95Ms: sorted[Math.ceil(sorted.length * 0.95) - 1],
      metric: 'last sampled pointer timestamp to next completed map render; coalesced',
    };
  });
  await page.click('#clear');
  results.rayVsMap = await page.evaluate(() => {
    const s = window.mapStudy,
      { map, layer } = s,
      b = map.getCanvas().getBoundingClientRect();
    // Project known points on the real mesh through its last rendered matrix.
    const m = layer.lastMatrix;
    return [
      [9, 1, 1.08],
      [-7, 6, 4],
    ].map(([e, n, up]) => {
      const v = [e, up, -n, 1],
        q = [0, 1, 3].map((i) => v.reduce((sum, a, j) => sum + a * m[4 * j + i], 0));
      const screen = { x: ((1 + q[0] / q[2]) * b.width) / 2, y: ((1 - q[1] / q[2]) * b.height) / 2 };
      const hit = layer.pick(screen, b.width, b.height),
        flat = s.toWorld(map.unproject([screen.x, screen.y]).toArray());
      return {
        target: [e, n, up],
        surface: hit?.surface,
        meshErrorM: hit ? Math.hypot(hit.enu[0] - e, hit.enu[1] - n, hit.enu[2] - up) : null,
        flatUnprojectErrorM: Math.hypot(flat[0] - e, flat[1] - n),
      };
    });
  });
  assert(results.rayVsMap.every((r) => r.meshErrorM !== null && r.meshErrorM < 0.01));
  await freehand([
    [-8, 4],
    [-5, 4],
    [-5, 7],
    [-8, 7],
    [-8, 4],
  ]);
  if (await page.locator('#mesh').isVisible()) await page.click('#mesh');
  results.occludedGesture = {
    status: await status(),
    attachmentBlocked: await page.locator('#attach').isDisabled(),
  };
  assert(results.occludedGesture.attachmentBlocked);
  await page.click('#clear');
  await page.waitForTimeout(120);
  await snap('integrated.png');
  results.integrated = await fps();
  await page.click('#mode');
  await page.waitForTimeout(150);
  await snap('coordinated.png');
  results.coordinated = await fps();
  results.upstreamHistoryDisabled = await page.evaluate(
    () => window.mapStudy.editor.getHistoryState() === null,
  );
  results.snapHelper = await page.evaluate(() => {
    const e = window.mapStudy.editor;
    e.setSnapping(false);
    const off = e.isSnappingEnabled();
    e.setSnapping(true);
    return { off, on: e.isSnappingEnabled(), observer: e.isSnapTrackingAvailable() };
  });
  const failed = await context.newPage();
  await failed.route('**/districts.geojson', (r) => r.fulfill({ status: 503, body: 'unavailable' }));
  await failed.goto(endpoint);
  await failed.waitForFunction(() => window.mapStudy?.ready);
  results.contextOutage = await failed.locator('#status').innerText();
  await failed.close();
  const mobile = await browser.newContext({
    viewport: { width: 390, height: 740 },
    deviceScaleFactor: 1,
    hasTouch: true,
    isMobile: true,
  });
  const phone = await mobile.newPage();
  await phone.goto(endpoint);
  await phone.waitForFunction(() => window.mapStudy?.ready);
  await phone.locator('#draw').tap();
  await phone.waitForTimeout(150);
  const m = await phone.evaluate(() => {
    const s = window.mapStudy,
      b = s.map.getCanvas().getBoundingClientRect();
    return [
      [-1, -2],
      [2, -2],
      [2, 1],
      [-1, 1],
      [-1, -2],
    ].map((p) => {
      const q = s.map.project(s.toGeo(p));
      return { x: b.left + q.x, y: b.top + q.y };
    });
  });
  const cdp = await mobile.newCDPSession(phone);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [m[0]] });
  for (const p of m.slice(1))
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [p] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await phone.waitForTimeout(250);
  results.emulatedTouch = {
    dragCreated: await phone.locator('#attach').isEnabled(),
    status: await phone.locator('#status').innerText(),
    device: 'Chrome CDP touch, 390×740',
  };
  await phone.locator('#tap').tap();
  await phone.waitForTimeout(180);
  for (const target of m) {
    await phone.touchscreen.tap(target.x, target.y);
    await phone.waitForTimeout(190);
  }
  await phone.waitForTimeout(180);
  results.emulatedTouch.tapVerticesCreated = await phone.locator('#attach').isEnabled();
  assert(results.emulatedTouch.tapVerticesCreated);
  results.emulatedTouch.tapStatus = await phone.locator('#status').innerText();
  await phone.screenshot({ path: new URL('touch.png', out).pathname });
  await mobile.close();
  results.fixtureSHA256 = Object.fromEntries(
    await Promise.all(
      [
        'public/styles/muted.json',
        'public/districts.geojson',
        'frame.js',
        '../editor/engine.js',
        '../editor/revision.schema.json',
        '../fixtures.json',
      ].map(async (f) => [
        f,
        createHash('sha256')
          .update(await fs.readFile(new URL(f, root)))
          .digest('hex'),
      ]),
    ),
  );
  results.remoteRequests = remoteRequests;
  results.pageErrors = errors;
  assert.equal(remoteRequests.length, 0);
  assert.equal(errors.length, 0);
  await fs.writeFile(new URL('results.json', out), JSON.stringify(results, null, 2) + '\n');
  console.log(JSON.stringify(results, null, 2));
} catch (e) {
  await page.screenshot({ path: '/tmp/spatial-map-failure.png' });
  console.error(
    'Observed:',
    await status(),
    (await objects()).map((o) => o.kind),
    errors,
  );
  throw e;
} finally {
  await browser.close();
}
