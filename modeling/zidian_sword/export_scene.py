"""Export the sword model and its editable lightning paths from Zidian-storm.blend.

blender -b Zidian-storm.blend --python-exit-code 1 -P export_scene.py -- output-dir
"""
import json
from pathlib import Path
import re
import sys

import bpy


def y_up(v):
    return [round(v[0], 6), round(v[2], 6), round(-v[1], 6)]


def flatten(rows):
    return [component for row in rows for component in row]


def export_sheet(obj, lane):
    mesh = obj.data
    mesh.calc_loop_triangles()
    uv_layer = mesh.uv_layers.active
    uv = [None] * len(mesh.vertices)
    for loop in mesh.loops:
        idx = loop.vertex_index
        pair = [round(n, 6) for n in uv_layer.data[loop.index].uv]
        if uv[idx] is not None and uv[idx] != pair:
            raise ValueError(f"Unexpected UV seam in current sheet {obj.name}")
        uv[idx] = pair
    return {
        "lane": lane,
        "positions": flatten(y_up(v.co) for v in mesh.vertices),
        "uv": flatten(uv),
        "indices": flatten(t.vertices[:] for t in mesh.loop_triangles),
    }


def visibility_frames(obj):
    anim = obj.animation_data
    bag = anim.action.layers[0].strips[0].channelbag(anim.action_slot)
    curve = next(f for f in bag.fcurves if f.data_path == "hide_render")
    start = next(int(k.co.x) for k in curve.keyframe_points if k.co.y < .5)
    end = next(int(k.co.x) for k in curve.keyframe_points if k.co.x > start and k.co.y > .5)
    return start, end


def export_fx(scene):
    sheet_objects = sorted(bpy.data.collections['01  •  Travelling current sheets'].objects,
                           key=lambda obj: obj.name)
    sheets = [export_sheet(obj, lane) for lane, obj in enumerate(sheet_objects)]
    groups = {}
    for obj in bpy.data.collections['02  •  Sequenced discharges'].objects:
        if obj.type != 'CURVE':
            continue
        match = re.fullmatch(r'Strike (\d+) \| (?:leader|fork (\d+))', obj.name)
        if not match:
            raise ValueError(f'Unrecognised discharge curve {obj.name}')
        strike_id = int(match[1])
        order = int(match[2] or 0)
        start, end = visibility_frames(obj)
        points = obj.data.splines[0].points
        arc = dict(start=start, end=end, positions=flatten(y_up(p.co) for p in points),
                   radii=[round(p.radius * obj.data.bevel_depth, 6) for p in points])
        groups.setdefault(strike_id, {})[order] = arc
    strikes = []
    for idx in sorted(groups):
        arcs = [groups[idx][order] for order in range(4)]
        # The four-second animation alternates between the outer and inner currents.
        strikes.append(dict(id=idx, start=arcs[0]['start'], lane=(idx-1) % 2, arcs=arcs))
    if len(sheets) != 2 or len(strikes) != 14:
        raise ValueError('Expected the two-current Zidian storm scene')
    return dict(frames=scene.frame_end-scene.frame_start+1,
                fps=scene.render.fps/scene.render.fps_base, sheets=sheets, strikes=strikes)


def bake_zoned_amethyst(objects):
    """Convert each stone's object-relative colour ramp to a portable glTF COLOR_0."""
    ramps = {m.name: n.color_ramp for m in bpy.data.materials if m.node_tree
             for n in m.node_tree.nodes if n.type == 'VALTORGB' and 'cut and zoned' in m.name}
    for obj in objects:
        mesh = obj.data
        if not any(mat and mat.name in ramps for mat in mesh.materials):
            continue
        colors = mesh.color_attributes.new(name='Facet tint', type='BYTE_COLOR', domain='CORNER')
        heights = [v.co.z for v in mesh.vertices]
        bottom = min(heights)
        span = max(heights) - bottom
        for poly in mesh.polygons:
            mat = mesh.materials[poly.material_index]
            for loop_id in poly.loop_indices:
                z = heights[mesh.loops[loop_id].vertex_index]
                color = ramps[mat.name].evaluate((z-bottom)/span)
                colors.data[loop_id].color = color
    for name in ramps:
        mat = bpy.data.materials[name]
        nt = mat.node_tree
        shader = nt.nodes.get('Principled BSDF')
        for prop in ('Base Color', 'Emission Color'):
            socket = shader.inputs[prop]
            nt.links.remove(socket.links[0])
        shader.inputs['Base Color'].default_value = (1, 1, 1, 1)
        shader.inputs['Emission Color'].default_value = mat.diffuse_color
        attr = nt.nodes.new('ShaderNodeVertexColor')
        attr.layer_name = 'Facet tint'
        nt.links.new(attr.outputs['Color'], shader.inputs['Base Color'])


def export(out):
    scene = bpy.context.scene
    scene.frame_set(1)
    groups = [c for c in scene.collection.children if c.name[:2] in ('01','02','03','04','05')]
    objects = [obj for c in groups for obj in c.objects if obj.type == 'MESH']
    if len(groups) != 5 or len(objects) != 190:
        raise ValueError('The Zidian source must contain five collections with 190 sword meshes')
    out.mkdir(parents=True, exist_ok=True)
    fx = export_fx(scene)
    (out/'fx.json').write_text(json.dumps(fx, separators=(',',':'), allow_nan=False)+'\n')
    bake_zoned_amethyst(objects)
    bpy.ops.object.select_all(action='DESELECT')
    root = bpy.data.objects.new("ZidianSword", None)
    scene.collection.objects.link(root)
    root.select_set(True)
    for obj in objects:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    result = bpy.ops.export_scene.gltf(filepath=str(out/'zidian_sword.glb'), export_format='GLB',
                                       use_selection=True, export_animations=False,
                                       export_cameras=False, export_lights=False,
                                       export_vertex_color='MATERIAL')
    if result != {'FINISHED'}:
        raise RuntimeError(f'GLB export failed: {result}')


if __name__ == '__main__':
    export(Path(sys.argv[sys.argv.index('--')+1]).resolve())
