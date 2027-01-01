"""Blender (headless): each downloaded model -> one mesh .glb with its materials; records its size."""
import bpy, json, pathlib, sys
from mathutils import Vector

here = pathlib.Path(__file__).parent
out = here / "out/mesh"
out.mkdir(parents=True, exist_ok=True)
sizes = {}
for folder in sorted((here / "assets/models").iterdir()):
    name = folder.name
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / (name + ".gltf")))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.animation_data_clear()
    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
    sizes[name] = [[min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]]
    bpy.ops.export_scene.gltf(filepath=str(out / ("PH_%s.glb" % name)), use_selection=True, export_format="GLB", export_animations=False)
json.dump(sizes, open(out / "sizes.json", "w"), indent=1)
print("SIZES", json.dumps({k: [round(b - a, 2) for a, b in zip(*v)] for k, v in sizes.items()}))
