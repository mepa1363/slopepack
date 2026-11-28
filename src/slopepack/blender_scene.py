"""Internal renderer executed solely inside Blender's bundled Python."""

import json
import math
import sys
from pathlib import Path
from time import perf_counter
from typing import Any

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

PALETTE = {
    "terrain": 0x82966B,
    "terrace": 0xBAA88B,
    "wall": 0x79695D,
    "deck": 0xA7774F,
    "planting": 0x507247,
    "play": 0xC1A45F,
    "route": 0x3D5744,
    "building": 0x8B5847,
    "keep": 0x306245,
    "parcel": 0x666861,
}


def new_camera(scene: Any, pose: dict[str, Any]) -> Any:
    data = bpy.data.cameras.new("Portable camera")
    obj = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(obj)
    target = Vector(pose["target"])
    eye = Vector(pose["eye"])
    forward = (target - eye).normalized()
    right = forward.cross(Vector(pose["up"])).normalized()
    up = right.cross(forward)
    obj.matrix_world = Matrix([right, up, -forward]).transposed().to_4x4()
    obj.location = eye
    data.sensor_fit = "VERTICAL"
    data.clip_start, data.clip_end = pose["near_m"], pose["far_m"]
    spec = pose["projection"]
    if spec["type"] == "perspective":
        data.type = "PERSP"
        data.lens = data.sensor_height / (2 * math.tan(math.radians(spec["vertical_fov_deg"]) / 2))
    else:
        data.type = "ORTHO"
        data.ortho_scale = spec["vertical_span_m"]
    scene.camera = obj
    return obj


def material(name: str, colour: int) -> Any:
    data = bpy.data.materials.new(name)
    data.use_nodes = True
    raw = [(colour >> shift & 255) / 255 for shift in (16, 8, 0)]
    linear = tuple(v / 12.92 if v < 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in raw)
    shader = data.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*linear, 1)
    shader.inputs["Roughness"].default_value = 0.86
    return data


def mesh(scene: Any, label: str, points: list, faces: list, colour: Any) -> Any:
    data = bpy.data.meshes.new(label)
    data.from_pydata(points, [], faces)
    data.update()
    obj = bpy.data.objects.new(label, data)
    data.materials.append(colour)
    scene.collection.objects.link(obj)
    return obj


def closer(view: Any, camera: Any, metres: float) -> Any:
    """Apply render-only visibility precedence along the same projected ray."""
    depth = -view.z
    shift = min(metres, max(0.0, depth - camera.data.clip_start))
    if camera.data.type == "ORTHO":
        return view + Vector((0, 0, shift))
    return view * (1 - shift / depth) if shift else view


def strips(points: list, indices: list[int], camera: Any, grid: int) -> tuple[list, list]:
    """Build one-pixel strips about the original projected line centers."""
    coords, faces = [], []
    to_view = camera.matrix_world.inverted()
    to_world = camera.matrix_world
    orthographic = camera.data.type == "ORTHO"
    near, far = camera.data.clip_start, camera.data.clip_end
    span = camera.data.ortho_scale if orthographic else camera.data.sensor_height / camera.data.lens
    for i in range(0, len(indices), 2):
        a, b = (to_view @ Vector(points[index]) for index in indices[i : i + 2])
        if a.z > b.z:
            a, b = b, a
        if b.z <= -far or a.z >= -near:
            continue
        delta = b - a
        if a.z < -far:
            a += delta * ((-far - a.z) / delta.z)
        if b.z > -near:
            b -= delta * ((b.z + near) / delta.z)
        sa, sb = (span, span) if orthographic else (-a.z * span, -b.z * span)
        dx, dy = b.x / sb - a.x / sa, b.y / sb - a.y / sa
        magnitude = math.hypot(dx, dy)
        if magnitude < 1e-12:
            continue
        perpendicular = Vector((-dy, dx, 0)) / (2 * grid * magnitude)
        a, b = (closer(point, camera, 0.0001) for point in (a, b))
        sa, sb = (span, span) if orthographic else (-a.z * span, -b.z * span)
        pa, pb = perpendicular * sa, perpendicular * sb
        o = len(coords)
        coords.extend(to_world @ point for point in (a - pa, b - pb, b + pb, a + pa))
        faces.extend([(o, o + 1, o + 2), (o, o + 2, o + 3)])
    return coords, faces


def controls(camera: Any, scene: Any, tree: Any, face_ids: list[int]) -> tuple[bytes, bytes]:
    width, height = scene.render.resolution_x, scene.render.resolution_y
    corners = camera.data.view_frame(scene=scene)
    xmin, xmax = min(p.x for p in corners), max(p.x for p in corners)
    ymin, ymax = min(p.y for p in corners), max(p.y for p in corners)
    z = corners[0].z
    transform = camera.matrix_world
    rotate = transform.to_quaternion()
    plane = camera.data.type == "ORTHO"
    eye = transform.translation
    forward = rotate @ Vector((0, 0, -1))
    near, far = camera.data.clip_start, camera.data.clip_end
    ids = np.zeros((height, width), dtype="<u4")
    depth = np.full((height, width), np.nan, dtype="<f4")
    for row in range(height):
        y = ymax - (row + 0.5) * (ymax - ymin) / height
        for col in range(width):
            x = xmin + (col + 0.5) * (xmax - xmin) / width
            if plane:
                ray, origin = forward, transform @ Vector((x, y, -near))
            else:
                ray = (rotate @ Vector((x, y, z))).normalized()
                origin = eye + ray * (near / ray.dot(forward))
            point, _, index, _ = tree.ray_cast(origin, ray, far / ray.dot(forward))
            if point is not None:
                axial = (point - eye).dot(forward)
                if near <= axial <= far:
                    ids[row, col] = face_ids[index]
                    depth[row, col] = axial
    return ids.tobytes(), depth.tobytes()


def configure_engine(scene: Any, engine: str, device: str) -> list[str]:
    if engine == "eevee":
        if device != "default":
            raise ValueError("Eevee manages its own graphics device")
        scene.render.engine = "BLENDER_EEVEE_NEXT"
        scene.eevee.taa_render_samples = 8
        return []
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.seed = 0
    scene.cycles.use_denoising = False
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    if device == "default" or device == "cpu":
        scene.cycles.device = "CPU"
        return ["CPU"]
    preferences = bpy.context.preferences.addons["cycles"].preferences
    preferences.compute_device_type = device
    preferences.refresh_devices()
    active = []
    for entry in preferences.devices:
        entry.use = entry.type == device
        if entry.use:
            active.append(entry.name)
    if not active:
        raise ValueError(f"Cycles has no {device} device")
    scene.cycles.device = "GPU"
    return active


def main() -> None:
    source, target, engine, device = sys.argv[sys.argv.index("--") + 1 :]
    spec = json.loads(Path(source).read_bytes())
    out = Path(target)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    pose = spec["camera"]
    scene.render.resolution_x, scene.render.resolution_y = pose["width_px"], pose["height_px"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    scene.world = bpy.data.worlds.new("Portable fill")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.55, 0.64, 0.74, 1)
    background.inputs["Strength"].default_value = 0.45
    sun = bpy.data.lights.new("Portable sun", "SUN")
    sun.energy = 2.3
    sun.angle = 0.025
    sun_object = bpy.data.objects.new(sun.name, sun)
    sun_object.rotation_euler = Vector((35, 25, -55)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(sun_object)
    camera = new_camera(scene, pose)
    bpy.context.view_layer.update()
    devices = configure_engine(scene, engine, device)
    vertices, faces, face_ids, display = [], [], [], []
    error = 0.0
    for item in spec["objects"]:
        points, indices = item["vertices"], item["indices"]
        if item["primitive"] == "triangles":
            topology = [indices[i : i + 3] for i in range(0, len(indices), 3)]
            if item["kind"] in ("planting", "play"):
                to_world = camera.matrix_world
                to_view = to_world.inverted()
                points = [
                    to_world @ closer(to_view @ Vector(point), camera, 0.00005) for point in points
                ]
        else:
            points, topology = strips(points, indices, camera, pose["height_px"])
        if not topology:
            continue
        rgb = material(item["id"], PALETTE.get(item["kind"], 0xA1A09A))
        obj = mesh(scene, item["id"], points, topology, rgb)
        coords = [v.co.copy() for v in obj.data.vertices]
        if item["primitive"] == "triangles":
            error = max(
                error,
                max(math.dist(a, b) for a, b in zip(item["vertices"], coords, strict=True)),
            )
        n = len(vertices)
        vertices.extend(coords)
        faces.extend(tuple(i + n for i in face) for face in topology)
        face_ids.extend([item["code"]] * len(topology))
        display.append(obj)
    tree = BVHTree.FromPolygons(vertices, faces, all_triangles=True)
    started = perf_counter()
    ids, depth = controls(camera, scene, tree, face_ids)
    (out / "ids.raw").write_bytes(ids)
    (out / "depth.raw").write_bytes(depth)
    control_seconds = perf_counter() - started
    durations = {}
    clay = material("Clay", 0xBAB5AD)
    for name in ("rgb", "clay"):
        if name == "clay":
            for obj in display:
                obj.data.materials[0] = clay
        scene.render.filepath = str(out / f"{name}.png")
        started = perf_counter()
        bpy.ops.render.render(write_still=True)
        durations[name] = perf_counter() - started
    fiducials = {}
    for name, point in spec.get("fiducials", {}).items():
        projected = world_to_camera_view(scene, camera, Vector(point))
        fiducials[name] = [
            projected.x * pose["width_px"],
            (1 - projected.y) * pose["height_px"],
            projected.z,
        ]
    (out / "blender-run.json").write_text(
        json.dumps(
            {
                "version": bpy.app.version_string,
                "engine": engine,
                "requested_device": device,
                "devices": devices,
                "settings": {
                    "samples": 8,
                    "seed": 0 if engine == "cycles" else None,
                    "colour_transform": scene.view_settings.view_transform,
                    "render_threads": 4 if engine == "cycles" else None,
                    "clay_roughness": 0.86,
                    "control_sampling": "Blender mesh BVH at pixel centers",
                },
                "geometry_error_m": error,
                "fiducials": fiducials,
                "control_seconds": control_seconds,
                "render_seconds": durations,
            },
            sort_keys=True,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
