"""Drive and close a separate Blender viewport using --enable-event-simulate."""

import json
import sys
from pathlib import Path
from time import perf_counter

import bpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Quaternion, Vector

RD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RD / "field"))
import blender_ink  # noqa: E402 -- sibling add-on in Blender's embedded Python

folder = Path(sys.argv[-1]).resolve()
site = json.loads((RD / "fixtures.json").read_bytes())
events = []
report = {}
window = bpy.context.window_manager.windows[0]
start = perf_counter()


def setup():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    bpy.ops.import_scene.gltf(filepath=str(folder / "site.glb"))
    blender_ink.register()
    for name in ("deck:proposal", "path:proposal"):
        bpy.data.objects[name].hide_set(True)
    area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    space = area.spaces.active
    space.region_3d.view_rotation = Quaternion((1, 0, 0, 0))
    space.region_3d.view_distance = 23
    space.region_3d.view_location = (0, 0, 0)
    space.region_3d.view_perspective = "ORTHO"
    area.tag_redraw()

    def begin():
        with bpy.context.temp_override(window=window, area=area, region=region):
            response = bpy.ops.view3d.spatial_canvas_ink("INVOKE_DEFAULT")
            assert response == {"RUNNING_MODAL"}
            polygon = site["deck"]["footprint"]
            coords = []
            for x, y in polygon + [polygon[0]]:
                xy = location_3d_to_region_2d(region, space.region_3d, Vector((x, y, x * 0.12)))
                coords.append((round(xy.x) + region.x, round(xy.y) + region.y))
            # Shift snaps the real ray hits onto a 0.25 m metric grid.
            events.extend(
                [
                    ("LEFTMOUSE", "PRESS", coords[0]),
                    *[("MOUSEMOVE", "NOTHING", xy) for xy in coords[1:]],
                    ("LEFTMOUSE", "RELEASE", coords[-1]),
                ]
            )
        bpy.app.timers.register(tick, first_interval=0.2)

    def tick():
        if events:
            typ, val, (x, y) = events.pop(0)
            window.event_simulate(type=typ, value=val, x=x, y=y, shift=True)
            return 0.15
        with bpy.context.temp_override(window=window, area=area, region=region):
            stroke = bpy.context.view_layer.objects.active
            report["samples"] = len(json.loads(stroke["samples"]))
            print(
                "viewport samples",
                [
                    (p["screen"], p["hit"]["world"] if p["hit"] else None)
                    for p in json.loads(stroke["samples"])
                ],
                flush=True,
            )
            result = bpy.ops.object.spatial_canvas_level_deck(elevation=0.9)
            assert result == {"FINISHED"}
            bpy.context.view_layer.update()
            deck = bpy.data.objects["deck:ink-proposal"]
            report.update(
                dimensions_m=list(deck.dimensions),
                top_m=deck["local_level_m"],
                version=bpy.app.version_string,
                elapsed_script_s=perf_counter() - start,
            )
            assert max(abs(a - b) for a, b in zip(deck.dimensions, [4, 3, 0], strict=True)) < 0.01
            bpy.ops.object.select_all(action="DESELECT")
            deck.select_set(True)
            bpy.context.view_layer.objects.active = deck
            space.region_3d.view_rotation = Vector((-17, 21, -18)).to_track_quat("-Z", "Y")
            area.tag_redraw()
        bpy.app.timers.register(finish, first_interval=0.65)
        return None

    def finish():
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.screen.screenshot_area(filepath=str(RD / "evidence/blender-viewport.png"))
        (RD / "evidence/blender-viewport.json").write_text(json.dumps(report, indent=2) + "\n")
        bpy.ops.wm.quit_blender()

    bpy.app.timers.register(begin, first_interval=0.8)


def watchdog():
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(watchdog, first_interval=25)
bpy.app.timers.register(setup, first_interval=1.5)
