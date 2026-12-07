"""Build the orbit viewer's surrounding meadow and instanced orchard from the .blend."""

from collections import defaultdict
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lightmaps import GROUND, SITE

source, output = map(Path, sys.argv[sys.argv.index("--") + 1 :])
scene = bpy.context.scene
meadow = scene.objects["Surrounding meadow • low rolling terrain"]
original = list(scene.objects)
groups = defaultdict(list)
for obj in original:
    if obj.name.startswith("Outer orchard •"):
        groups[tuple(value for row in obj.matrix_world for value in row)].append(obj)
    elif (
        obj.users_collection
        and obj.users_collection[0].name == "Garden • four specimen trees"
    ):
        groups[obj.name.partition(" | ")[0]].append(obj)

bpy.ops.import_scene.gltf(filepath=str(source))
templates = {
    part: scene.objects["Tree_LOD1_" + part].data for part in ("Foliage", "Trunk")
}
for obj in set(scene.objects) - set(original):
    bpy.data.objects.remove(obj, do_unlink=True)
orchard = bpy.data.objects.new("Surrounding orchard", None)
scene.collection.objects.link(orchard)
parts = []
for i, group in enumerate(groups.values()):
    trunk = next(o for o in group if " | Bark" in o.name)
    points = np.array(
        [list(trunk.matrix_world @ vertex.co) for vertex in trunk.data.vertices]
    )
    base = points[points[:, 2] < points[:, 2].min() + 0.08].mean(axis=0)
    crown = np.array(
        [list(o.matrix_world @ Vector(v)) for o in group for v in o.bound_box]
    )
    size = crown.max(axis=0) - crown.min(axis=0)
    for part, mesh in templates.items():
        obj = bpy.data.objects.new(f"Orchard {i + 1} {part}", mesh)
        scene.collection.objects.link(obj)
        obj.parent = orchard
        obj.location = base
        obj.rotation_euler.z = i * 2.4
        obj.scale = (
            size[0] / 7.23,
            size[1] / 7.18,
            (crown[:, 2].max() - base[2]) / 8.9,
        )
        obj.visible_camera = False
        parts.append(obj)
    for obj in group:
        obj.hide_render = True

for obj in original:
    if obj.type in {"CURVE", "MESH"}:
        obj.visible_camera = obj.name.startswith(GROUND) or obj == meadow
camera = scene.camera
camera.data.type = "ORTHO"
camera.data.dof.use_dof = False
camera.data.shift_x = camera.data.shift_y = 0
camera.data.ortho_scale = 368
camera.location = (2, 2, 100)
camera.rotation_euler = (0, 0, 0)
camera.data.clip_end = 500
scene.render.resolution_x = scene.render.resolution_y = 4096
scene.render.resolution_percentage = 100
scene.render.film_transparent = False
scene.cycles.samples = 16
scene.cycles.use_denoising = True
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 91
scene.render.filepath = str(output.with_suffix(".jpg").resolve())
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.refresh_devices()
for device in prefs.devices:
    device.use = device.type == "OPTIX"
assert any(device.use for device in prefs.devices), "No Cycles OptiX GPU"
scene.cycles.device = "GPU"
bpy.ops.render.render(write_still=True)

# Join the outer terrain to the cutaway using the heights of the original turf,
# pavers and approach. Keep the house-sized opening empty for inspection below.
dg = bpy.context.evaluated_depsgraph_get()
receivers = []
for obj in original:
    if obj == meadow or (
        obj.type == "MESH"
        and obj.name.startswith(GROUND)
        and not obj.name.startswith(("Lawn • individual", "Timber floor", "Parquet •"))
    ):
        ev = obj.evaluated_get(dg)
        corners = np.array([list(ev.matrix_world @ Vector(v)) for v in ev.bound_box])
        receivers.append(
            (ev, ev.matrix_world.inverted(), corners.min(0), corners.max(0))
        )


def elevation(x, y):
    heights = [-0.25]
    for ev, inv, lo, hi in receivers:
        if not (
            lo[0] - 0.001 <= x <= hi[0] + 0.001 and lo[1] - 0.001 <= y <= hi[1] + 0.001
        ):
            continue
        hit, pt, _, _ = ev.ray_cast(
            inv @ Vector((x, y, 20)), inv.to_3x3() @ Vector((0, 0, -1))
        )
        if hit:
            heights.append((ev.matrix_world @ pt).z)
    return max(heights)


(xs0, xs1), (ys0, ys1) = SITE


def ticks(lo, hi):
    return sorted(
        set(np.arange(-178, 184, 3.2)) | set(np.arange(lo - 1, hi + 1, 0.8)) | {lo, hi}
    )


xs, ys = ticks(xs0, xs1), ticks(ys0, ys1)
vertices = [(x, y, elevation(x, y)) for y in ys for x in xs]
faces = []
for j, (y0, y1) in enumerate(zip(ys, ys[1:])):
    for i, (x0, x1) in enumerate(zip(xs, xs[1:])):
        if xs0 < (x0 + x1) / 2 < xs1 and ys0 < (y0 + y1) / 2 < ys1:
            continue
        k = j * len(xs) + i
        faces.append((k, k + 1, k + len(xs) + 1, k + len(xs)))
mesh = bpy.data.meshes.new("Orchard meadow")
mesh.from_pydata(vertices, [], faces)
mesh.update()
terrain = bpy.data.objects.new("Orchard meadow", mesh)
scene.collection.objects.link(terrain)
uv = mesh.uv_layers.new(name="Orchard UV")
for loop in mesh.loops:
    x, y, _ = vertices[loop.vertex_index]
    uv.data[loop.index].uv = ((x - 2) / 368 + 0.5, (y - 2) / 368 + 0.5)
material = bpy.data.materials.new("Orchard meadow • baked daylight")
material.use_nodes = True
tex = material.node_tree.nodes.new("ShaderNodeTexImage")
tex.image = bpy.data.images.load(scene.render.filepath)
material.node_tree.links.new(
    tex.outputs["Color"],
    material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"],
)
mesh.materials.append(material)
bpy.ops.object.select_all(action="DESELECT")
for obj in [terrain, orchard, *parts]:
    obj.select_set(True)
    obj.visible_camera = True
bpy.ops.export_scene.gltf(
    filepath=str(output.resolve()),
    use_selection=True,
    export_animations=False,
    export_gpu_instances=True,
    export_image_format="AUTO",
    export_vertex_color="ACTIVE",
)
print("Orchard trees:", len(groups), "terrain triangles:", 2 * len(faces), flush=True)
