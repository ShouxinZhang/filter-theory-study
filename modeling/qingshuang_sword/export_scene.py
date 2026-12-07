"""Export the gallery blade and the frost data consumed by its Three.js actor.

blender -b Qingshuang.blend --python-exit-code 1 -P export_scene.py -- output-dir
"""
import json
from pathlib import Path
import sys

import bpy

# Blender passes an arbitrary working directory to scripts invoked with -P.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from frost import export_fx


def export(destination):
    scene = bpy.context.scene
    scene.frame_set(scene.frame_start)
    excluded = {obj for name in ('Studio', 'FrostFX')
                for obj in bpy.data.collections[name].all_objects}
    parts = sorted((obj for obj in scene.objects
                    if obj not in excluded and obj.type in {'MESH', 'CURVE', 'SURFACE'}),
                   key=lambda obj: obj.name)
    if not any(obj.name.startswith('FrostMark_') for obj in parts):
        raise ValueError('The source must contain the blade snowflowers')
    destination.mkdir(parents=True, exist_ok=True)
    # Extract the actor data before creating the export-only geometry.
    fx = export_fx(scene)
    (destination/'fx.json').write_text(json.dumps(fx, ensure_ascii=False, allow_nan=False,
                                                  separators=(',', ':'))+'\n')
    graph = bpy.context.evaluated_depsgraph_get()
    root = bpy.data.objects.new('QingshuangSword', None)
    scene.collection.objects.link(root)
    bpy.ops.object.select_all(action='DESELECT')
    root.select_set(True)
    for source in parts:
        evaluated = source.evaluated_get(graph)
        world = evaluated.matrix_world.copy()
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                               depsgraph=graph)
        if not mesh or not mesh.vertices or not mesh.polygons:
            raise ValueError(f'Expected a renderable piece: {source.name}')
        # Applying the entire world transform keeps every blade part and its
        # animated overlay in the same frame, even for instanced or rotated parts.
        mesh.transform(world)
        if world.to_3x3().determinant() < 0:
            mesh.flip_normals()
        label = source.name
        source.name = 'Authoring - ' + label
        part = bpy.data.objects.new(label, mesh)
        scene.collection.objects.link(part)
        part.parent = root
        part.select_set(True)
    bpy.context.view_layer.objects.active = root
    result = bpy.ops.export_scene.gltf(filepath=str(destination/'qingshuang_sword.glb'),
                                       export_format='GLB', use_selection=True,
                                       export_animations=False, export_lights=False,
                                       export_cameras=False, export_vertex_color='MATERIAL')
    if result != {'FINISHED'}:
        raise RuntimeError(f'glTF export failed: {result}')


if __name__ == '__main__':
    export(Path(sys.argv[sys.argv.index('--')+1]).resolve())
