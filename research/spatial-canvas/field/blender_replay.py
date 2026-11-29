"""Headless E3 operator-core and GLB round-trip replay with actual bpy."""

import hashlib
import json
import math
import sys
from pathlib import Path
from time import perf_counter

import blender_ink
import bpy
from mathutils import Vector

RD = Path(__file__).resolve().parents[1]
folder = Path(sys.argv[-1]).resolve()
fixture = json.loads((RD / "fixtures.json").read_bytes())
source = json.loads((folder / "site.json").read_bytes())
bpy.ops.wm.read_factory_settings(use_empty=True)
blender_ink.register()


def import_scene(path):
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()


def vertices(obj):
    return [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]


def hash_existing():
    raw = {
        o["id"]: vertices(bpy.data.objects[o["id"]])
        for o in source["objects"]
        if o["role"] == "existing"
    }
    return hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()


def replay(points):
    samples = []
    for i, (x, y) in enumerate(points):
        hit = blender_ink.sample(bpy.context, Vector((x, y, 12)), Vector((0, 0, -1)))
        samples.append(dict(screen=None, time=i / 60, pressure=1, hit=hit, raw_hit=hit))
    return blender_ink.ink(bpy.context, samples)


import_scene(folder / "site.glb")


# Compare both directions because glTF importers may split or merge equal positions.
def deviation(a, b):
    return max(min(math.dist(p, q) for q in b) for p in a)


def error():
    delta = []
    for o in source["objects"]:
        positions = vertices(bpy.data.objects[o["id"]])
        delta.append(max(deviation(positions, o["vertices"]), deviation(o["vertices"], positions)))
    return max(delta)


first_error = error()
export = folder / "blender-export.glb"
bpy.ops.export_scene.gltf(filepath=str(export), export_format="GLB", export_extras=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
import_scene(export)
roundtrip_error = error()
before = hash_existing()
# Hide proposal overlays for active baseline-only authoring in Blender.
for o in source["objects"]:
    if o["role"] == "proposed":
        bpy.data.objects[o["id"]].hide_set(True)
bpy.context.view_layer.update()
start = perf_counter()
footprint = fixture["deck"]["footprint"]
stroke = replay(footprint + [footprint[0]])
deck = blender_ink.make_deck(bpy.context, stroke, fixture["deck"]["top_local_m"])
authored = vertices(deck)
blender_ms = 1000 * (perf_counter() - start)
# The path starts at the deck edge. Record occlusion, then isolate baseline surfaces.
occluded = blender_ink.sample(bpy.context, Vector((3, -2, 12)), Vector((0, 0, -1)))
for overlay in (deck, stroke):
    overlay.hide_set(True)
bpy.context.view_layer.update()
path = replay(fixture["path"]["centreline"])
path.hide_set(True)
bpy.context.view_layer.update()
path_hits = json.loads(path["samples"])
ribbon = blender_ink.make_path(bpy.context, path, fixture["path"]["width_m"])
bpy.context.view_layer.update()
evaluated = ribbon.evaluated_get(bpy.context.evaluated_depsgraph_get())
ribbon_mesh = evaluated.to_mesh()
ribbon_vertices = [tuple(v.co) for v in ribbon_mesh.vertices]
assert len(ribbon_vertices) >= 6
ribbon_faces = len(ribbon_mesh.polygons)
ribbon_grade_error = max(abs(z - 0.12 * x - 0.015) for x, y, z in ribbon_vertices)
start_pair = [v for v in ribbon_vertices if abs(v[0] - 4) < 0.001]
ribbon_width = abs(start_pair[0][1] - start_pair[1][1])
assert abs(ribbon_width - 0.8) < 0.001 and ribbon_grade_error < 0.001
evaluated.to_mesh_clear()
ribbon.hide_set(True)
bpy.context.view_layer.update()
invalid = fixture["invalid_bowtie"]
try:
    blender_ink.make_deck(bpy.context, replay(invalid + [invalid[0]]), 0.9)
    raise AssertionError("Crossed footprint accepted")
except ValueError as e:
    rejected = str(e)
forbidden = {}
surround = [(-11, 2), (-3, 2), (-3, 9.5), (-11, 9.5), (-11, 2)]
for reason, candidate, level in [
    ("negative clearance", stroke, -1),
    ("enclosed house", replay(surround), 2),
]:
    try:
        blender_ink.make_deck(bpy.context, candidate, level)
    except ValueError as e:
        forbidden[reason] = str(e)
    else:
        raise AssertionError(reason + " accepted")
terrain = bpy.data.objects["terrain:base"]
terrain.location.z += 2
bpy.context.view_layer.update()
try:
    blender_ink.make_deck(bpy.context, stroke, 0.9)
except ValueError as e:
    forbidden["stale ground"] = str(e)
else:
    raise AssertionError("Stale source accepted")
terrain.location.z -= 2
terrain.name = "unavailable-source"
bpy.context.view_layer.update()
try:
    blender_ink.make_path(bpy.context, path, 0.8)
except ValueError as e:
    forbidden["missing ground for path"] = str(e)
else:
    raise AssertionError("Missing source accepted")
terrain.name = "terrain:base"
bpy.context.view_layer.update()
miss = blender_ink.sample(bpy.context, Vector((50, 50, 12)), Vector((0, 0, -1)))
wall = blender_ink.sample(bpy.context, Vector((-7, 0, 2)), Vector((0, 1, 0)))
after = hash_existing()
result = dict(
    version=bpy.app.version_string,
    import_m=first_error,
    reimport_m=roundtrip_error,
    ids=[o["id"] for o in source["objects"]],
    dimensions_m=list(deck.dimensions),
    top_levels_m=sorted({p[2] for p in authored}),
    deck_build_ms=blender_ms,
    path_height_error_m=max(
        abs(s["hit"]["world"][2] - 0.12 * s["hit"]["world"][0]) for s in path_hits
    ),
    occluded_points_withheld=occluded is None,
    offsite_hit=miss,
    wall_hit=wall["surface"] if wall else None,
    baseline_before=before,
    baseline_after=after,
    invalid_rejection=rejected,
    rejected_decks=forbidden,
    geometry_nodes_path=dict(
        width_m=ribbon_width, faces=ribbon_faces, grade_error_m=ribbon_grade_error
    ),
)
bpy.context.view_layer.update()
result["dimensions_m"] = list(deck.dimensions)
assert (
    first_error < 0.01
    and roundtrip_error < 0.01
    and before == after
    and miss is None
    and wall
    and result["path_height_error_m"] < 0.01
)
assert max(abs(a - b) for a, b in zip(deck.dimensions, [4, 3, 0], strict=True)) < 0.01
(RD / "evidence/blender.json").write_text(json.dumps(result, indent=2) + "\n")
