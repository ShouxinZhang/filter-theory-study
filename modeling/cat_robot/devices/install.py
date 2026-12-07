"""Rebuild the two desk devices in an open garden studio and save to a new .blend."""

import sys
from math import atan2
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import display
import keyboard

scene = bpy.context.scene
collection_name = "Desktop • keyboard and display"
if collection_name in bpy.data.collections:
    old = bpy.data.collections[collection_name]
    for obj in list(old.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(old)
for obj in list(scene.objects):
    if obj.name in {"Keyboard", "Monitor stand assembly"} or obj.name.startswith(
        ("Keyboard •", "Display •")
    ):
        bpy.data.objects.remove(obj, do_unlink=True)
bpy.ops.outliner.orphans_purge(do_recursive=True)

devices = bpy.data.collections.new(collection_name)
scene.collection.children.link(devices)
workspace = bpy.data.objects.new("StudioDesktop", None)
devices.objects.link(workspace)
workspace["gallery_desktop"] = True
seat = scene.objects["Chair • upholstered seat"].matrix_world.translation
desk = scene.objects["Desk • continuous freeform maple slab"]
evaluated = desk.evaluated_get(bpy.context.evaluated_depsgraph_get())
inverse = evaluated.matrix_world.inverted()
for builder, xy in ((keyboard, (-0.13, -0.11)), (display, (0.49, -0.40))):
    root = builder.build()
    for obj in [root, *root.children_recursive]:
        for collection in list(obj.users_collection):
            collection.objects.unlink(obj)
        devices.objects.link(obj)
        obj["gallery_desktop"] = True
    root.parent = workspace
    hit, point, _, _ = evaluated.ray_cast(
        inverse @ Vector((*xy, 2)), inverse.to_3x3() @ Vector((0, 0, -1))
    )
    if not hit:
        raise ValueError(f"{root.name} missed the desk surface")
    root.location = (*xy, (evaluated.matrix_world @ point).z)
    root.rotation_euler.z = atan2(seat.x - xy[0], xy[1] - seat.y)
camera = scene.objects.get("Camera • desktop equipment")
if camera is None:
    camera = bpy.data.objects.new(
        "Camera • desktop equipment", bpy.data.cameras.new("Desktop close-up")
    )
    scene.collection.objects.link(camera)
camera.location = (-0.82, 0.99, 1.59)
camera.rotation_euler = (
    (Vector((0.23, -0.26, 1.15)) - camera.location).to_track_quat("-Z", "Y").to_euler()
)
camera.data.lens = 40.07
camera.data.shift_x = 0.0153
camera.data.shift_y = -0.0468
bpy.context.view_layer.update()
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(
    filepath=str(Path(sys.argv[sys.argv.index("--") + 1]).resolve()), compress=True
)
