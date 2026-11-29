// Record the geographic adapter attached to the actual revision owner.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { chromium } from 'playwright';
const evidence = new URL('./evidence/', import.meta.url);
const tmp = await fs.mkdtemp(join(tmpdir(), 'slopepack-map-recording-'));
const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL ?? 'chrome' });
const context = await browser.newContext({
  viewport: { width: 1280, height: 820 },
  deviceScaleFactor: 1,
  recordVideo: { dir: tmp, size: { width: 1000, height: 640 } },
});
const page = await context.newPage(),
  video = page.video(),
  errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
const pause = (ms) => page.waitForTimeout(ms);
try {
  await page.goto(process.env.EDITOR_URL ?? 'http://127.0.0.1:4177/');
  await page.waitForFunction(() => window.canvasLab);
  await page.click('#map');
  const frame = await page.locator('#atlas').contentFrame();
  await frame.locator('#draw').waitFor();
  const atlas = page.frames().find((f) => f.url().includes('/context/'));
  await atlas.waitForFunction(() => window.mapStudy?.ready);
  await frame.locator('#district').click();
  await pause(800);
  await frame.locator('#site').click();
  await pause(450);
  await frame.locator('#draw').click();
  await pause(180);
  const box = await page.locator('#atlas').boundingBox();
  const stroke = await atlas.evaluate(() => {
    const s = window.mapStudy,
      r = s.map.getCanvas().getBoundingClientRect();
    return [
      [-2, -3],
      [3, -3],
      [3, 1],
      [-2, 1],
      [-2, -3],
    ].map((p) => {
      const q = s.map.project(s.toGeo(p));
      return [r.x + q.x, r.y + q.y];
    });
  });
  await page.mouse.move(box.x + stroke[0][0], box.y + stroke[0][1]);
  await page.mouse.down();
  for (const [x, y] of stroke.slice(1)) await page.mouse.move(box.x + x, box.y + y, { steps: 8 });
  await page.mouse.up();
  await pause(500);
  assert.equal(await page.evaluate(() => window.canvasLab.state().objects.length), 0);
  await frame.locator('#attach').click();
  await pause(450);
  const stillPending = await page.evaluate(() => window.canvasLab.state().objects.length === 0);
  assert(stillPending);
  await page.locator('#attach').click();
  await pause(450);
  const accepted = await page.evaluate(() => window.canvasLab.state().objects);
  assert.equal(accepted.length, 1);
  assert.equal(accepted[0].kind, 'deck');
  assert.deepEqual(await atlas.evaluate(() => window.mapStudy.objects.map((o) => o.id)), [
    accepted[0].id,
  ]);
  await page.click('#view3d');
  await pause(600);
  await page.screenshot({ path: new URL('map-to-native.png', evidence).pathname });
  await page.click('#undo');
  await pause(450);
  assert.equal(await page.evaluate(() => window.canvasLab.state().objects.length), 0);
  await page.click('#redo');
  await pause(450);
  assert.deepEqual(await page.evaluate(() => window.canvasLab.state().objects), accepted);
  await page.reload();
  await page.waitForFunction(() => window.canvasLab);
  await pause(400);
  assert.deepEqual(await page.evaluate(() => window.canvasLab.state().objects), accepted);
  const raw = await page.evaluate(() =>
    window.canvasLab
      .state()
      .strokes.map((s) => ({ count: s.samples.length, anchored: s.samples.some((p) => p.hit) })),
  );
  assert.deepEqual(errors, []);
  await fs.writeFile(
    new URL('bridge.json', evidence),
    JSON.stringify(
      {
        unanchoredUntilConfirmed: stillPending,
        raw,
        deck: accepted[0],
        mapAndNativeShareId: true,
        undoRedoReloadExact: true,
        errors,
      },
      null,
      2,
    ) + '\n',
  );
  await context.close();
  await video.saveAs(new URL('map-to-native.webm', evidence).pathname);
} finally {
  await browser.close();
  await fs.rm(tmp, { recursive: true, force: true });
}
