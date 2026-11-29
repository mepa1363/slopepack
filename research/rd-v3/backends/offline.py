"""Use Blender's Python wheel. Arguments are export directory and evidence directory."""
import hashlib
import json
import math
import resource
import sys
import time
from pathlib import Path
import bpy
from mathutils import Vector

source,output=map(Path,sys.argv[-2:])
output.mkdir(parents=True,exist_ok=True)
rows=[]
for site in ("flat","moderate","steep"):
    folder=source/site
    data=json.loads((folder/"site.json").read_text())
    gltf=folder/"appearance.gltf"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(gltf))
    scene=bpy.context.scene
    scene.world=bpy.data.worlds.new("Neutral diffuse sky")
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value=(0.68,0.78,0.86,1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value=.75
    # Export includes one punctual directional lamp. Preserve its direction and intensity.
    lights=[o for o in scene.objects if o.type=="LIGHT"]
    assert len(lights)==1 and lights[0].data.type=="SUN"
    camera=bpy.data.cameras.new("Shared bookmarked camera")
    cam=bpy.data.objects.new("Study camera",camera)
    scene.collection.objects.link(cam)
    scene.camera=cam
    scene.render.resolution_x,scene.render.resolution_y=960,540
    scene.render.resolution_percentage=100
    scene.render.threads_mode="FIXED"
    scene.render.threads=4
    scene.render.image_settings.file_format="PNG"
    scene.view_settings.view_transform="AgX"
    scene.cycles.samples=16
    scene.cycles.seed=39
    scene.cycles.use_denoising=True
    for c in data["cameras"]:
        cam.location=c["eye"]
        direction=(Vector(c["target"])-cam.location).normalized()
        # Pose local -Z toward the target. Roll is fixed by the supplied ENU up.
        from mathutils import Matrix
        right=direction.cross(Vector(c["up"])).normalized()
        up=right.cross(direction).normalized()
        cam.rotation_euler=Matrix((right,up,-direction)).transposed().to_euler()
        camera.sensor_fit="VERTICAL"
        camera.sensor_height=24
        camera.lens=12/math.tan(math.radians(c["fovY"])/2)
        camera.clip_start,camera.clip_end=c["near"],c["far"]
        engines=["CYCLES"]
        if site=="moderate" and c["id"]=="eye-se": engines.append("CYCLES_EEVEE")
        for engine in engines:
            # Eevee identifier changed between Blender releases.
            scene.render.engine="CYCLES"
            if engine!="CYCLES":
                try: scene.render.engine="BLENDER_EEVEE"
                except TypeError: scene.render.engine="BLENDER_EEVEE_NEXT"
            repeats=3 if site=="moderate" and c["id"]=="eye-se" else 1
            path=output/f"{site}-{c['id']}-{scene.render.engine}.png"
            scene.render.filepath=str(path)
            for repeat in range(repeats):
                start=time.perf_counter()
                bpy.ops.render.render(write_still=True)
                rows.append(dict(site=site,engine=scene.render.engine,repeat=repeat+1,camera=c,viewport=[960,540],
                                 siteHash=data["siteHash"],revisionHash=data["revisionHash"],geometryHashAtExport=data["geometryHash"],
                                 gltfSha256=hashlib.sha256(gltf.read_bytes()).hexdigest(),seconds=time.perf_counter()-start,
                                 processPeakRssBytesMac=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                 image=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            (output/"offline.json").write_text(json.dumps(dict(blender=bpy.app.version_string,cyclesSamples=16,seed=39,
                lighting="exported punctual sun; constant world sky; AgX; normals and metallic/roughness via glTF",rows=rows),indent=2)+"\n")
