"""Exercise corruption recovery and cross-view consistency with real browser storage and WebGL."""

import json

from journey import OUT, URL, click, state, wait
from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1160, "height": 780})
    page.goto(URL + "/?site=steep")
    wait(page)
    click(page, "[data-camera=eye]")
    click(page, "#generate")
    page.wait_for_selector(".imagePair")
    key = page.evaluate("'canvas-rd-v2:'+canvasLab.baseline.id")
    record = page.evaluate("k => JSON.parse(localStorage.getItem(k)).renders.original", key)
    ground = record["camera"]["eye"][0] * 0.35
    height = record["camera"]["eye"][2] - ground
    assert abs(height - 1.65) < 1e-6
    page.locator("#appearance").select_option("splat")
    page.wait_for_function(
        "document.querySelector('#message').textContent.includes('splat appearance')"
    )
    click(page, "#generate")
    page.wait_for_function(
        "k => JSON.parse(localStorage.getItem(k)).renders.original.appearance==='splat'", arg=key
    )
    after = page.evaluate("k => JSON.parse(localStorage.getItem(k)).renders.original", key)
    assert after["meshOnly"] and after["rgb"] == record["rgb"]
    page.evaluate("k => localStorage.setItem(k,'broken historical save')", key)
    page.reload()
    wait(page)
    click(page, "#correct")
    recovered = state(page)
    for _ in range(2):
        page.reload()
        wait(page)
        assert state(page) == recovered
    assert recovered["review"]["status"] == "reviewed inference"
    assert page.evaluate("k => localStorage.getItem(k)", key) == "broken historical save"
    click(page, "#map")
    page.wait_for_function("document.querySelector('#atlas').contentWindow?.mapStudy?.ready")
    frame = next(f for f in page.frames if "/context/" in f.url)
    heights = frame.evaluate("""async () => {
      const {spatialScene} = await import('./scene.js');
      const view = spatialScene();
      view.update({slope:0, bounds:[-12,-10,12,10]}, [{
        id:'graded', kind:'area', points:[[0,0],[2,0],[2,2]], gradeLevel:2
      }], null);
      let heights;
      view.scene.traverse(m => {
        if (m.userData.canonicalId === 'graded') {
          const p = m.geometry.attributes.position;
          heights = Array.from({length:p.count}, (_,i) => p.getY(i));
        }
      });
      return heights;
    }""")
    assert heights == [2, 2, 2]
    (OUT / "review-replay.json").write_text(
        json.dumps(
            dict(
                recovery_survives_two_reloads=True,
                original_corrupt_bytes_preserved=True,
                steep_eye_above_terrain_m=height,
                saved_mesh_identical_from_splat_and_mesh_mode=True,
                map_graded_area_vertices_m=heights,
            ),
            indent=2,
        )
        + "\n"
    )
