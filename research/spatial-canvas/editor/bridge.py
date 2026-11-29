"""Verify pointer-driven, cross-iframe import commits once, plus native wall fallbacks."""

import json

from journey import OUT, URL, click, drag, screen, snap, state, wait
from playwright.sync_api import sync_playwright

with sync_playwright() as runner:
    browser = runner.chromium.launch(args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1160, "height": 780})
    page.goto(URL)
    wait(page)
    # Visible south wall on house.
    drag(page, [screen(page, [-7.5, 3, 1.4]), screen(page, [-6, 3, 1.7])])
    assert page.locator("[data-convert=deck]").is_disabled()
    page.locator("#instruction").fill("Keep this facade")
    click(page, "[data-convert=note]")
    stroke = state(page)["strokes"][0]
    surfaces = {x["hit"]["surface"] for x in stroke["samples"]}
    assert surfaces == {"house"} and stroke["text"] == "Keep this facade"
    click(page, "#map")
    page.wait_for_function("document.querySelector('#atlas').contentWindow?.mapStudy?.ready")
    f = next(f for f in page.frames if "/context/" in f.url)
    f.wait_for_function("window.mapStudy?.ready")
    f.locator("#draw").click()
    page.wait_for_timeout(350)
    shift = page.locator("#atlas").bounding_box()
    pts = f.evaluate(
        """()=>{const s=window.mapStudy;const r=s.map.getCanvas().getBoundingClientRect();
        return [[0,-3],[4,-3],[4,0],[0,0],[0,-3]].map(p=>{
            const q=s.map.project(s.toGeo(p));return [q.x+r.x,q.y+r.y]})}"""
    )
    drag(page, [(p[0] + shift["x"], p[1] + shift["y"]) for p in pts], steps=10)
    f.locator("#attach").click()
    page.locator("#attach").wait_for(state="visible")
    assert not state(page)["objects"]
    click(page, "#attach")
    current = state(page)
    assert len(current["objects"]) == 1 and len(current["strokes"]) == 2
    assert all(x["hit"] is None for x in current["strokes"][1]["samples"])
    f.wait_for_function("mapStudy.objects.length===1")
    assert f.evaluate("mapStudy.objects[0].id") == current["objects"][0]["id"]
    snap(page, "attached-map")
    click(page, "#view3d")
    click(page, "#undo")
    assert not state(page)["objects"]
    click(page, "#redo")
    assert state(page) == current
    click(page, "#generate")
    page.wait_for_selector(".imagePair")
    click(page, "#objects button")
    click(page, "#east")
    page.reload()
    wait(page)
    assert "Stale" in page.locator("#renders").inner_text()
    page.locator("#appearance").select_option("splat")
    page.wait_for_function(
        "document.querySelector('#message').textContent.includes('splat appearance')"
    )
    with page.expect_download() as dl:
        click(page, "#export")
    bundle = json.loads(dl.value.path().read_text())
    assert bundle["gltf"]["asset"]["version"] == "2.0"
    assert len(bundle["gltf"]["meshes"]) >= 3
    assert not any("splat" in node.get("name", "").lower() for node in bundle["gltf"]["nodes"])
    result = {
        "wall_note_surface": list(surfaces),
        "wall_sample_count": len(stroke["samples"]),
        "map_pointer_samples": len(current["strokes"][1]["samples"]),
        "map_raw_samples_with_no_3d_anchor": True,
        "synced_object_id": current["objects"][0]["id"],
        "review_before_attach": True,
        "shared_undo_redo_exact": True,
        "stale_after_reload": True,
        "export_gltf_nodes": len(bundle["gltf"]["nodes"]),
        "export_baseline": bundle["site"]["id"],
    }
    (OUT / "bridge.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    browser.close()
