"""Render per-camera L3 glTF. Pass the export and evidence directories."""

import hashlib
import json
import math
import resource
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def lights(scene, folder, evidence):
    (lamp,) = [o for o in scene.objects if o.type == "LIGHT"]
    assert lamp.data.type == "SUN"
    expected = -Vector(evidence["sunEnu"]).normalized()
    incoming = lamp.matrix_world.to_quaternion() @ Vector((0, 0, -1))
    error = math.degrees(incoming.angle(expected))
    # glTF punctual light intensity uses photometric units. Rebind the same ENU
    # ray/linear colour and declared intensity explicitly for this renderer study.
    lamp.rotation_euler = expected.to_track_quat("-Z", "Y").to_euler()
    lamp.data.energy = evidence["sunIntensity"]
    lamp.data.color = evidence["sunColor"]
    lamp.data.angle = math.radians(0.53)
    scene.world = bpy.data.worlds.new("Exported sky")
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    bg = tree.nodes["Background"]
    env = tree.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(folder / "sky.png"))
    tree.links.new(env.outputs["Color"], bg.inputs[0])
    bg.inputs[1].default_value = 1.0
    return error


def setup(frame, gltf, light):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(gltf))
    scene = bpy.context.scene
    angle = lights(scene, gltf.parent, light)
    camera = bpy.data.cameras.new("Shared bookmarked camera")
    cam = bpy.data.objects.new("Study camera", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.location = frame["eye"]
    direction = (Vector(frame["target"]) - cam.location).normalized()
    right = direction.cross(Vector(frame["up"])).normalized()
    up = right.cross(direction).normalized()
    cam.rotation_euler = Matrix((right, up, -direction)).transposed().to_euler()
    camera.sensor_fit = "VERTICAL"
    camera.sensor_height = 24
    camera.lens = 12 / math.tan(math.radians(frame["fovY"]) / 2)
    camera.clip_start, camera.clip_end = frame["near"], frame["far"]
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene.cycles.samples = 16
    scene.cycles.seed = 39
    scene.cycles.use_denoising = True
    return scene, angle


source, output = map(Path, sys.argv[-2:])
output.mkdir(parents=True, exist_ok=True)
rows = []
for site in ("flat", "moderate", "steep"):
    folder = source / site
    data = json.loads((folder / "site.json").read_text())
    for bookmark in data["cameras"]:
        gltf = folder / (bookmark["id"] + ".gltf")
        scene, angle = setup(bookmark, gltf, data["light"])
        timed = site == "moderate" and bookmark["id"] == "eye-se"
        for label in ["CYCLES", "EEVEE"] if timed else ["CYCLES"]:
            if label == "CYCLES":
                scene.render.engine = label
            else:
                try:
                    scene.render.engine = "BLENDER_EEVEE"
                except TypeError:
                    scene.render.engine = "BLENDER_EEVEE_NEXT"
            for repeat in range(3 if timed else 1):
                suffix = f"-r{repeat + 1}" if repeat else ""
                path = output / f"{site}-{bookmark['id']}-{scene.render.engine}{suffix}.png"
                scene.render.filepath = str(path)
                start = time.perf_counter()
                bpy.ops.render.render(write_still=True)
                rows.append(
                    dict(
                        site=site,
                        engine=scene.render.engine,
                        repeat=repeat + 1,
                        camera=bookmark,
                        viewport=[960, 540],
                        siteHash=data["siteHash"],
                        revisionHash=data["revisionHash"],
                        geometryHashAtExport=data["geometryHash"],
                        restoredSunEnu=data["light"]["sunEnu"],
                        importedSunDirectionErrorDeg=angle,
                        gltfSha256=hashlib.sha256(gltf.read_bytes()).hexdigest(),
                        seconds=time.perf_counter() - start,
                        processPeakRssBytesMac=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                        image=path.name,
                        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                    )
                )
            (output / "offline.json").write_text(
                json.dumps(
                    dict(
                        blender=bpy.app.version_string,
                        cyclesSamples=16,
                        seed=39,
                        lighting=(
                            "Shared ENU sun and sky texture. Blender world/AgX differs from "
                            "raster hemisphere/ACES."
                        ),
                        rows=rows,
                    ),
                    indent=2,
                )
                + "\n"
            )
