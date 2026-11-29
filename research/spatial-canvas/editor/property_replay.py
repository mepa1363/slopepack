"""Replay a prepared property in Chromium and save evidence next to the private workspace."""

import argparse
import gzip
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from playwright.sync_api import expect, sync_playwright


def replay(workspace, url, study=False):
    out = workspace.parent
    with ZipFile(workspace) as archive:
        meta = json.loads(archive.read("workspace.json"))
        pack = json.loads(archive.read("pack.json"))
        xyz = np.frombuffer(archive.read("positions.bin"), "<f4").reshape(-1, 3).astype(float)
        terrain = gzip.decompress(archive.read("terrain.bin.gz"))
        cad = archive.read("site.dxf")
    grid = pack["heightfield"]
    width, height = grid["width"], grid["height"]
    buffers = {
        b["name"]: np.frombuffer(
            terrain, b["dtype"], offset=b["offset"], count=b["length"]
        ).reshape(height, width)
        for b in grid["buffers"]
    }
    # Choose a measured 3-by-2-cell rectangle close to the scan focus. North-up projection
    # is independent of the JavaScript picker, and all 12 surrounding samples must be measured.
    center = (xyz.min(axis=0) + xyz.max(axis=0)) / 2
    radius = max(3, np.linalg.norm(xyz - center, axis=1).max())
    candidates = []
    for r in range(height - 3):
        for c in range(width - 4):
            if np.all(buffers["status"][r : r + 4, c : c + 5] == 1):
                east = grid["x0"] + (c + 0.5) * grid["cell_m"]
                north = grid["y0"] - (r + 0.5) * grid["cell_m"]
                candidates.append(
                    (
                        (east + 1.5 * grid["cell_m"] - center[0]) ** 2
                        + (north - grid["cell_m"] + center[2]) ** 2,
                        east,
                        north,
                    )
                )
    _, east, north = min(candidates)
    step = grid["cell_m"]
    corners = [
        (east, north),
        (east + 3 * step, north),
        (east + 3 * step, north - 2 * step),
        (east, north - 2 * step),
    ]
    with tempfile.TemporaryDirectory(dir=out) as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
        ctx = browser.new_context(
            viewport={"width": 1280, "height": 820},
            record_video_dir=temp,
            record_video_size={"width": 1280, "height": 820},
            device_scale_factor=1,
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def capture(name):
            page.screenshot(path=out / name)
            page.wait_for_timeout(1400)  # Hold the selected view in the demo recording.

        page.goto(url.rstrip("/") + "/property.html" + ("?study=v3" if study else ""))
        page.locator("#file").set_input_files(workspace)
        expect(page.locator("#tools")).to_be_visible(timeout=30000)
        expect(page.locator("#status")).to_contain_text(f"{meta['source_points']:,}")
        alignment = page.locator("#alignment").text_content()
        capture("canvas-yard.png")
        for name in ["dtm", "dsm", "ground"]:
            page.locator("#site").click()
            page.locator("#surface").select_option(name)
            page.locator("#scan").set_checked(name == "ground")
            capture(f"canvas-{name}.png")
        page.locator("#plan").click()
        page.locator("#draw").click()
        rect = page.locator("#world").bounding_box()
        scale = rect["height"] / (2 * radius * 1.15 / min(1, rect["width"] / rect["height"]))

        def screen(e, n):
            return (
                rect["x"] + rect["width"] / 2 + (e - center[0]) * scale,
                rect["y"] + rect["height"] / 2 - (n + center[2]) * scale,
            )

        x, y = screen(*corners[0])
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 35, y + 30, steps=6)
        page.mouse.up()
        expect(page.locator("[data-sketch-status]")).to_have_text("0 corners placed.")
        page.locator("#plan").click()
        for i, (e, n) in enumerate(corners):
            page.mouse.click(*screen(e, n))
            expect(page.locator("[data-sketch-status]")).to_contain_text(f"{i + 1} corner")
        page.locator("[data-sketch-close]").click()
        capture("canvas-footprint.png")
        with page.expect_download() as save:
            page.locator("[data-sketch-save]").click()
        draft = Path(temp) / "draft.json"
        save.value.save_as(draft)
        doc = json.loads(draft.read_text())
        local = np.asarray(doc["corners_en_m"]) - [pack["origin"]["e"], pack["origin"]["n"]]
        error = float(np.abs(local - np.array(corners)).max())
        assert error <= 2 / scale, error
        assert doc["vertical_datum"] == pack["origin"]["vdatum"]
        assert doc["crs"] == pack["origin"]["crs"]
        page.locator("[data-sketch-clear]").click()
        page.locator("[data-sketch-file]").set_input_files(draft)
        expect(page.locator("[data-sketch-status]")).to_contain_text("Approximate plan area")
        if study:
            page.locator("#conceptFile").set_input_files(draft)
            expect(page.locator("#conceptStatus")).to_contain_text("Concept deck")
            page.locator("#conceptHeight").fill("0.60")
            page.locator("#conceptHeight").press("Tab")
            page.locator("#conceptMaterial").select_option("stone")
            page.locator("#conceptSun").select_option("19")
            expect(page.locator("#conceptExport")).to_be_enabled()
            capture("canvas-real-deck.png")
            with page.expect_download() as image:
                page.locator("#conceptExport").click()
            bundle = out / "private-deck-view.zip"
            image.value.save_as(bundle)
            with ZipFile(bundle) as saved:
                receipt = json.loads(saved.read("receipt.json"))
                result = receipt["renderer"]
                assert (
                    result["passes"][0]["sha256"]
                    == hashlib.sha256(saved.read("view.png")).hexdigest()
                )
                assert receipt["site"]["origin"] == pack["origin"]
                assert receipt["site"]["sourceHashes"] == meta["files"]
                assert receipt["revision"]["objects"][0]["material"] == "stone"
                assert result["request"]["lighting"]["instant"].endswith("T19:00:00-06:00")
                assert np.allclose(receipt["revision"]["objects"][0]["points"], local)
                sources = (
                    Path(__file__).resolve().parents[2] / "rd-v3/rendering/assets/sources.json"
                )
                texture = next(
                    record
                    for record in json.loads(sources.read_text())
                    if record["id"] == "rectangular_paving/Diffuse"
                )
                assert receipt["material"]["contentHash"] == texture["contentHash"]
                assert receipt["material"]["mode"] == "verified texture"

            def save_view(name=None):
                expect(page.locator("#conceptExport")).to_be_enabled()
                with page.expect_download() as image:
                    page.locator("#conceptExport").click()
                if name:
                    image.value.save_as(out / name)
                with ZipFile(image.value.path()) as bundle:
                    saved = json.loads(bundle.read("receipt.json"))
                    assert (
                        saved["renderer"]["passes"][0]["sha256"]
                        == hashlib.sha256(bundle.read("view.png")).hexdigest()
                    )
                    return saved

            original = result["request"]
            page.locator("#conceptSun").select_option("08")
            morning = save_view("private-deck-morning.zip")["renderer"]
            assert morning["request"]["lighting"]["instant"].endswith("T08:00:00-06:00")
            assert morning["request"]["camera"] == original["camera"]
            assert morning["request"]["revisionHash"] == original["revisionHash"]
            assert morning["passes"][0]["sha256"] != result["passes"][0]["sha256"]
            capture("canvas-morning.png")
            page.locator("#conceptSun").select_option("19")
            page.locator("#surface").select_option("dsm")
            page.locator("#inspectGround").click()
            expect(page.locator("#surface")).to_have_value("ground")
            expect(page.locator("#inspectStatus")).to_contain_text("Eye level on ground")
            page.locator("#surface").select_option("none")
            expect(page.locator("#inspectionControls")).to_be_hidden()
            for side in ["ground", "deck"]:
                page.locator("#inspect" + side.title()).click()
                expect(page.locator("#inspectStatus")).to_contain_text("Eye level on " + side)
                before = save_view()["renderer"]["request"]["camera"]
                page.locator("#inspectForward").click()
                expect(page.locator("#inspectStatus")).to_contain_text("Eye level on " + side)
                after = save_view()["renderer"]["request"]["camera"]
                assert (
                    abs(np.linalg.norm(np.subtract(before["eye"][:2], after["eye"][:2])) - 0.24)
                    < 1e-7
                )
                page.locator("#inspectRight").click()
                turned = save_view()["renderer"]["request"]["camera"]
                assert turned["eye"] == after["eye"] and turned["target"] != after["target"]
                capture("canvas-walk-" + side + ".png")
            page.locator("#inspectEnd").click()
            assert save_view()["renderer"]["request"]["camera"] == original["camera"]

            page.locator("#propertyFork").click()
            page.wait_for_function(
                "document.querySelector('#propertyBranch').value.startsWith('alternative-')"
            )
            expect(page.locator("#propertyBranch")).to_be_enabled()
            alternative = page.locator("#propertyBranch").input_value()
            page.locator("#conceptHeight").fill("0.90")
            page.locator("#conceptHeight").press("Tab")
            page.locator("#conceptMaterial").select_option("cedar")
            page.locator("#conceptSun").select_option("08")
            page.locator("#inspectDeck").click()
            expect(page.locator("#inspectStatus")).to_contain_text("Eye level on deck")
            page.locator("#inspectRight").click()
            alt = save_view("private-deck-alternative.zip")
            alt_request = alt["renderer"]["request"]
            assert alt["revision"]["id"] == alternative
            assert alt["revision"]["parent"] == receipt["revision"]["id"] == "property-concept"
            assert alt["revision"]["objects"][0]["material"] == "cedar"
            assert np.isclose(
                alt["revision"]["objects"][0]["level"] - receipt["revision"]["objects"][0]["level"],
                0.30,
            )
            assert alt_request["camera"] != original["camera"]
            capture("canvas-alternative.png")
            page.locator("#propertyBranch").select_option("property-concept")
            expect(page.locator("#conceptHeight")).to_have_value("0.6")
            restored = save_view()
            assert restored["renderer"]["request"] == original
            assert restored["revision"] == receipt["revision"]
            assert restored["renderer"]["passes"] == result["passes"]
            page.locator("#propertyBranch").select_option(alternative)
            expect(page.locator("#conceptHeight")).to_have_value("0.9")
            restored_alternative = save_view()
            assert restored_alternative["renderer"]["request"] == alt_request
            assert restored_alternative["renderer"]["passes"] == alt["renderer"]["passes"]
            with page.expect_download() as studies:
                page.locator("#saveStudies").click()
            study_file = out / "private-alternatives.json"
            studies.value.save_as(study_file)
            state = json.loads(study_file.read_text())
            assert state["active"] == alternative and len(state["branches"]) == 2
            assert state["siteHash"] == original["siteHash"]
            page.reload()
            page.locator("#file").set_input_files(workspace)
            expect(page.locator("#tools")).to_be_visible(timeout=30000)
            page.locator("#openStudies").set_input_files(study_file)
            expect(page.locator("#conceptStatus")).to_contain_text("Concept deck")
            restored_alternative = save_view()
            assert restored_alternative["renderer"]["request"] == alt_request
            assert restored_alternative["renderer"]["passes"] == alt["renderer"]["passes"]
            page.locator("#propertyBranch").select_option("property-concept")
            expect(page.locator("#conceptHeight")).to_have_value("0.6")
            restored = save_view()
            assert restored["renderer"]["request"] == original
            assert restored["revision"] == receipt["revision"]
            assert restored["renderer"]["passes"] == result["passes"]
            mismatched = Path(temp) / "wrong-property-alternatives.json"
            mismatched.write_text(json.dumps({**state, "siteHash": "different-property"}))
            page.locator("#openStudies").set_input_files(mismatched)
            expect(page.locator("#conceptStatus")).to_contain_text("saved for this property")
            assert save_view()["renderer"]["request"] == original
            page.locator("#scanCase").select_option("shift")
            expect(page.locator("#scanCheck")).to_contain_text("0.50 m")
            expect(page.locator("#scan")).to_be_disabled()
            expect(page.locator("#scan")).not_to_be_checked()
            expect(page.locator("#surface")).to_have_value("ground")
            failed = save_view("private-deck-fallback.zip")
            assert failed["renderer"]["request"] == original
            assert failed["appearance"] == {
                **receipt["appearance"],
                "layers": {**receipt["appearance"]["layers"], "scan": False},
                "scanRegistration": "mesh-only",
            }
            assert failed["appearance"]["schema"] == 1
            assert failed["displayRegistration"]["result"] == "mesh-only"
            assert np.isclose(failed["displayRegistration"]["rmseM"], 0.5)
            assert failed["displayRegistration"]["checks"] == 12 and not failed["layers"]["scan"]
            capture("canvas-registration-fallback.png")
            page.locator("#scanCase").select_option("normal")
            expect(page.locator("#scan")).to_be_checked()
            # Delayed/corrupt material data must never be reported as the intended asset.
            pending = []
            page.route("**/wood_floor_deck-Diffuse.webp*", lambda route: pending.append(route))
            page.locator("#conceptMaterial").select_option("cedar")
            expect(page.locator("#conceptExport")).to_be_disabled()
            for _ in range(50):
                if pending:
                    break
                page.wait_for_timeout(20)
            assert pending
            pending.pop().fulfill(
                status=200, body=b"wrong texture bytes", content_type="image/webp"
            )
            expect(page.locator("#conceptStatus")).to_contain_text("solid color shown")
            with page.expect_download() as fallback:
                page.locator("#conceptExport").click()
            with ZipFile(fallback.value.path()) as fallback_bundle:
                fallback_result = json.loads(fallback_bundle.read("receipt.json"))
                assert fallback_result["material"]["contentHash"] is None
                assert fallback_result["material"]["mode"] == "solid color fallback"
                assert any(
                    "solid color fallback" in m for m in fallback_result["renderer"]["warnings"]
                )
            # A footprint translated into the wrong site frame must never render.
            bad = {**doc, "origin": {**doc["origin"], "h": doc["origin"]["h"] + 1}}
            rejected = Path(temp) / "wrong-frame.json"
            rejected.write_text(json.dumps(bad))
            page.locator("#conceptFile").set_input_files(rejected)
            expect(page.locator("#conceptStatus")).to_contain_text("this property frame")
            expect(page.locator("#conceptEdits")).to_be_hidden()
        page.locator("#cad").click()
        page.wait_for_function("document.querySelector('#drawing').naturalWidth > 0")
        capture("canvas-cad.png")
        with page.expect_download() as export:
            page.locator("#dxf").click()
        export.value.save_as(Path(temp) / "export.dxf")
        assert (Path(temp) / "export.dxf").read_bytes() == cad
        page.locator("#yard").click()
        expect(page.locator("#drawing")).to_be_hidden()
        assert not errors, errors
        video = page.video
        ctx.close()
        video.save_as(out / "canvas-property-demo.webm")
        browser.close()
    evidence = dict(
        source_points=meta["source_points"],
        display_points=meta["display_points"],
        measured_ground_cells=int((buffers["status"] == 1).sum()),
        inferred_ground_cells=int((buffers["status"] == 2).sum()),
        paired_source_cells=pack["observations"]["paired_cells"],
        height_above_dtm_range_m=[
            float(np.nanmin(buffers["observed_height"])),
            float(np.nanmax(buffers["observed_height"])),
        ],
        cad_entities=meta["cad_entities"],
        cad_export_sha256=hashlib.sha256(cad).hexdigest(),
        max_plan_click_error_m=error,
        footprint_reopened=True,
        scan_ground_comparison=alignment,
        browser_errors=errors,
    )
    if study:
        evidence["real_deck_view"] = {
            "reopened_on_actual_ground": True,
            "height_material_adjusted": True,
            "private_render_receipt_checked": True,
            "verified_texture_and_corrupt_texture_fallback": True,
            "wrong_frame_withheld": True,
            "alternative_changed_height_and_material": True,
            "original_and_alternative_exact_revision_camera_round_trip": True,
            "reopened_both_branches_in_fresh_page": True,
            "both_reopened_views_byte_identical": True,
            "wrong_site_study_preserved_current_design": True,
            "bounded_ground_and_deck_movement_checked": True,
            "inspection_draws_accepted_ground_and_exits_on_layer_change": True,
            "eye_height_m": 1.65,
            "verified_horizontal_stride_m": 0.24,
            "morning_evening_same_camera_distinct_images": True,
            "display_offset_drill_rmse_m": 0.5,
            "display_offset_check_count": 12,
            "rejected_scan_withheld_mesh_and_design_preserved": True,
        }
    (out / "canvas-verification.json").write_text(json.dumps(evidence, indent=2) + "\n")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:4177")
    args = parser.parse_args()
    print(json.dumps(replay(args.workspace.resolve(), args.url), indent=2))
