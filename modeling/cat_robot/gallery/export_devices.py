"""Export separate, origin-centred device assemblies from the furnished house."""

from pathlib import Path
import sys

import bpy
from mathutils import Matrix

destination = Path(sys.argv[sys.argv.index("--") + 1])
destination.mkdir(parents=True, exist_ok=True)
for filename, name in (("keyboard", "StudioKeyboard"), ("monitor", "StudioMonitor")):
    root = bpy.context.scene.objects[name]
    # Standalones use the same geometry, axes and part names as the furnished house.
    parent, local = root.parent, root.matrix_basis.copy()
    try:
        root.parent = None
        root.matrix_world = Matrix.Identity(4)
        bpy.context.view_layer.update()
        bpy.ops.object.select_all(action="DESELECT")
        for obj in [root, *root.children_recursive]:
            obj.select_set(True)
        bpy.ops.export_scene.gltf(
            filepath=str(destination / (filename + ".glb")),
            use_selection=True,
            export_apply=True,
            export_animations=False,
            export_tangents=True,
            export_extras=True,
        )
    finally:
        root.parent = parent
        root.matrix_basis = local
        bpy.context.view_layer.update()
