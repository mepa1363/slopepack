# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender add-on. Install on the imported synthetic site.glb, F3 → Spatial Canvas Ink."""

import hashlib
import json
from math import isfinite
from time import perf_counter

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector
from mathutils.geometry import intersect_line_line_2d, intersect_point_tri_2d, tessellate_polygon

bl_info = {
    "name": "Spatial Canvas Ink (R&D)",
    "blender": (4, 5, 0),
    "category": "3D View",
    "version": (0, 1, 0),
}


def source_geometry(context):
    graph = context.evaluated_depsgraph_get()
    meshes = []
    snapshot = []
    for name in ("terrain:base", "house:base"):
        original = context.scene.objects.get(name)
        if original is None or original.type != "MESH":
            raise ValueError("Required source mesh is missing: " + name)
        obj = original.evaluated_get(graph)
        vertices = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
        faces = [list(face.vertices) for face in obj.data.polygons]
        if not faces:
            raise ValueError("Required source mesh is empty: " + name)
        meshes.append((vertices, faces))
        snapshot.append((name, [list(v) for v in vertices], faces))
    return meshes, hashlib.sha256(json.dumps(snapshot).encode()).hexdigest()


def checked_ground(context, samples):
    if not samples or any(not s["hit"] or s["hit"]["surface"] != "terrain:base" for s in samples):
        raise ValueError("A continuous terrain stroke is required. Raw ink retained.")
    ((ground, faces), (house, _)), version = source_geometry(context)
    a, b, c = (ground[i] for i in faces[0][:3])
    normal = (b - a).cross(c - a).normalized()
    if abs(normal.z) < 1e-6 or any(abs(normal.dot(v - a)) > 0.002 for v in ground):
        raise ValueError("This experiment requires a planar terrain fixture.")
    se, sn = -normal.x / normal.z, -normal.y / normal.z
    z0 = a.z - se * a.x - sn * a.y
    # Confirm the historical fallback also lies in a currently supported triangle.
    for s in samples:
        hit = s["hit"]
        point = Vector(hit["world"])
        face = hit["face"]
        if hit.get("baseline", version) != version or not 0 <= face < len(faces):
            raise ValueError("Source geometry changed. Reattach the raw ink.")
        polygon = [ground[i].xy for i in faces[face]]
        supported = any(
            intersect_point_tri_2d(point.xy, polygon[0], polygon[i], polygon[i + 1])
            for i in range(1, len(polygon) - 1)
        )
        if not supported or abs(point.z - (se * point.x + sn * point.y + z0)) > 0.002:
            raise ValueError("Raw ink disagrees with the current ground.")
    return ground, house, (se, sn, z0)


def sample(context, origin, direction):
    result = context.scene.ray_cast(context.evaluated_depsgraph_get(), origin, direction)
    hit, point, normal, face, obj, _ = result
    if not hit or obj.name not in {"terrain:base", "house:base"}:
        return None
    try:
        _, version = source_geometry(context)
    except ValueError:
        return None
    return dict(
        world=list(point), normal=list(normal), face=face, surface=obj.name, baseline=version
    )


def ink(context, samples):
    curve = bpy.data.curves.new("Spatial stroke", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.025
    obj = bpy.data.objects.new("ink:proposal", curve)
    obj["samples"] = json.dumps(samples)
    context.collection.objects.link(obj)
    segment = None
    last = None
    for s in samples:
        hit = s["hit"]
        if hit is None:
            segment = None
            continue
        if segment is None or last != hit["surface"]:
            segment = curve.splines.new("POLY")
        else:
            segment.points.add(1)
        segment.points[-1].co = (*hit["world"], 1.0)
        last = hit["surface"]
    context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def make_deck(context, stroke, elevation):
    samples = json.loads(stroke["samples"])
    _, bounds, _ = checked_ground(context, samples)
    points = [Vector((*s["hit"]["world"][:2], elevation)) for s in samples]
    if len(points) < 4 or (points[-1] - points[0]).length > 0.35:
        raise ValueError("Close the footprint before converting.")
    clean = []
    for p in points:
        if not clean or (p - clean[-1]).length > 0.005:
            clean.append(p)
    if len(clean) > 1 and (clean[-1] - clean[0]).length <= 0.35:
        clean.pop()
    n = len(clean)
    if n < 3:
        raise ValueError("Need three distinct corners.")
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if intersect_line_line_2d(
                clean[i].xy, clean[(i + 1) % n].xy, clean[j].xy, clean[(j + 1) % n].xy
            ):
                raise ValueError("Crossed footprint. Raw ink retained.")
    area = 0.5 * abs(
        sum(p.x * clean[(i + 1) % n].y - clean[(i + 1) % n].x * p.y for i, p in enumerate(clean))
    )
    if area < 0.01:
        raise ValueError("Degenerate footprint.")
    triangles = tessellate_polygon([clean])
    if not isfinite(elevation) or any(s["hit"]["world"][2] > elevation + 1e-6 for s in samples):
        raise ValueError("Proposed level falls below the sampled terrain. Raw ink retained.")
    # The fixture house is axis-aligned in ENU. Include enclosure and edge crossings.
    left, right = min(v.x for v in bounds), max(v.x for v in bounds)
    low, high = min(v.y for v in bounds), max(v.y for v in bounds)
    corners = [Vector(p) for p in [(left, low), (right, low), (right, high), (left, high)]]
    overlap = any(left <= p.x <= right and low <= p.y <= high for p in clean)
    for i, p in enumerate(clean):
        for j, corner in enumerate(corners):
            if intersect_line_line_2d(p.xy, clean[(i + 1) % n].xy, corner, corners[(j + 1) % 4]):
                overlap = True
    for indices in triangles:
        a, b, c = (clean[i].xy for i in indices)
        if any(intersect_point_tri_2d(corner, a, b, c) for corner in corners):
            overlap = True
    if overlap:
        raise ValueError("Proposed footprint overlaps the locked house. Raw ink retained.")
    mesh = bpy.data.meshes.new("Level deck")
    mesh.from_pydata(clean, [], triangles)
    mesh.update()
    obj = bpy.data.objects.new("deck:ink-proposal", mesh)
    context.collection.objects.link(obj)
    obj["role"] = "proposed"
    obj["source_stroke"] = stroke.name
    obj["local_level_m"] = elevation
    return obj


def make_path(context, stroke, width):
    """Build a Geometry Nodes ribbon on the imported planar research terrain."""
    samples = json.loads(stroke["samples"])
    if not isfinite(width) or not 0.05 <= width <= 5:
        raise ValueError("Path width must be between 0.05 and 5 metres.")
    ground, bounds, (se, sn, z0) = checked_ground(context, samples)
    points = []
    for sample_record in samples:
        xy = Vector(sample_record["hit"]["world"][:2])
        if not points or (xy - points[-1]).length > 0.005:
            points.append(xy)
    if len(points) < 2:
        raise ValueError("Path needs two distinct terrain hits.")
    pad = width / 2
    x1, x2 = min(p.x for p in bounds) - pad, max(p.x for p in bounds) + pad
    y1, y2 = min(p.y for p in bounds) - pad, max(p.y for p in bounds) + pad
    corners = [Vector(p) for p in [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]]
    for i, p in enumerate(points):
        if not (
            min(v.x for v in ground) + pad <= p.x <= max(v.x for v in ground) - pad
            and min(v.y for v in ground) + pad <= p.y <= max(v.y for v in ground) - pad
        ):
            raise ValueError("Path width extends beyond the fixture.")
        if x1 <= p.x <= x2 and y1 <= p.y <= y2:
            raise ValueError("Path overlaps the locked house.")
        if i and any(
            intersect_line_line_2d(points[i - 1], p, corner, corners[(j + 1) % 4])
            for j, corner in enumerate(corners)
        ):
            raise ValueError("Path crosses the locked house.")
    path_curve = bpy.data.curves.new("Reviewed path centreline", "CURVE")
    path_curve.dimensions = "3D"
    spline = path_curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for vertex, xy in zip(spline.points, points, strict=True):
        vertex.co = (*xy, 0, 1)
    obj = bpy.data.objects.new("path:ink-proposal", path_curve)
    context.collection.objects.link(obj)
    graph = bpy.data.node_groups.new("Ground path ribbon", "GeometryNodeTree")
    for direction in ["INPUT", "OUTPUT"]:
        graph.interface.new_socket(
            name="Geometry", in_out=direction, socket_type="NodeSocketGeometry"
        )
    new = graph.nodes.new
    connect = graph.links.new
    entry, finish = new("NodeGroupInput"), new("NodeGroupOutput")
    profile, ribbon = new("GeometryNodeCurvePrimitiveLine"), new("GeometryNodeCurveToMesh")
    profile.inputs["Start"].default_value = (-pad, 0, 0)
    profile.inputs["End"].default_value = (pad, 0, 0)
    connect(entry.outputs["Geometry"], ribbon.inputs["Curve"])
    connect(profile.outputs["Curve"], ribbon.inputs["Profile Curve"])
    position, slope = new("GeometryNodeInputPosition"), new("ShaderNodeVectorMath")
    slope.operation = "DOT_PRODUCT"
    slope.inputs[1].default_value = (se, sn, 0)
    connect(position.outputs["Position"], slope.inputs[0])
    datum = new("ShaderNodeMath")
    datum.operation = "ADD"
    datum.inputs[1].default_value = z0 + 0.015
    connect(slope.outputs["Value"], datum.inputs[0])
    offset, project = new("ShaderNodeCombineXYZ"), new("GeometryNodeSetPosition")
    connect(datum.outputs[0], offset.inputs["Z"])
    connect(offset.outputs["Vector"], project.inputs["Offset"])
    connect(ribbon.outputs["Mesh"], project.inputs["Geometry"])
    connect(project.outputs["Geometry"], finish.inputs["Geometry"])
    obj.modifiers.new("Project ribbon to planar fixture", "NODES").node_group = graph
    obj["source_stroke"] = stroke.name
    obj["role"] = "proposed"
    obj["approved_width_m"] = width
    return obj


class SPATIAL_OT_path(bpy.types.Operator):
    bl_idname = "object.spatial_canvas_path"
    bl_label = "Spatial Canvas Ground Path"
    bl_options = {"REGISTER", "UNDO"}
    width: bpy.props.FloatProperty(name="Path width (m)", default=0.8, min=0.05, max=5)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        try:
            if context.object is None or "samples" not in context.object:
                raise ValueError("Select a terrain ink curve first.")
            make_path(context, context.object, self.width)
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class SPATIAL_OT_ink(bpy.types.Operator):
    bl_idname = "view3d.spatial_canvas_ink"
    bl_label = "Spatial Canvas Ink"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        if context.area.type != "VIEW_3D" or context.region.type != "WINDOW":
            return {"CANCELLED"}
        self.samples = []
        self.drawing = False
        context.area.header_text_set(
            "Drag to sketch · Shift for 0.25 m terrain grid · Esc to discard"
        )
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE", "WINDOW_DEACTIVATE"}:
            context.area.header_text_set(None)
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "PRESS":
            self.drawing = True
        if self.drawing and event.type in {"LEFTMOUSE", "MOUSEMOVE"}:
            xy = (event.mouse_region_x, event.mouse_region_y)
            region = context.region
            view = context.space_data.region_3d
            origin = view3d_utils.region_2d_to_origin_3d(region, view, xy)
            direction = view3d_utils.region_2d_to_vector_3d(region, view, xy)
            hit = sample(context, origin, direction)
            raw = hit
            if hit and event.shift and hit["surface"] == "terrain:base":
                x, y, z = hit["world"]
                snapped = sample(
                    context,
                    Vector((round(x * 4) / 4, round(y * 4) / 4, z + 20)),
                    Vector((0, 0, -1)),
                )
                if snapped and snapped["surface"] == hit["surface"]:
                    hit = snapped
            self.samples.append(
                dict(screen=xy, hit=hit, raw_hit=raw, time=perf_counter(), pressure=event.pressure)
            )
            context.area.header_text_set(hit["surface"] if hit else "No surface · retains gap")
        if self.drawing and event.type == "LEFTMOUSE" and event.value == "RELEASE":
            ink(context, self.samples)
            context.area.header_text_set(None)
            return {"FINISHED"}
        return {"RUNNING_MODAL"} if self.drawing else {"PASS_THROUGH"}


class SPATIAL_OT_deck(bpy.types.Operator):
    bl_idname = "object.spatial_canvas_level_deck"
    bl_label = "Spatial Canvas Level Deck"
    bl_options = {"REGISTER", "UNDO"}
    elevation: bpy.props.FloatProperty(name="Top above site zero (m)", default=0.9)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        try:
            if context.object is None or "samples" not in context.object:
                raise ValueError("Select a terrain ink curve first.")
            make_deck(context, context.object, self.elevation)
        except ValueError as e:
            self.report({"WARNING"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


def register():
    for cls in (SPATIAL_OT_ink, SPATIAL_OT_deck, SPATIAL_OT_path):
        bpy.utils.register_class(cls)


def unregister():
    for cls in (SPATIAL_OT_deck, SPATIAL_OT_ink):
        bpy.utils.unregister_class(cls)
