"""Export the house and its immediate garden as a batched, millimetre-precision GLB.

Run with blender -b garden-studio.blend -P export_scene.py -- output.glb.
The editable source and the full-resolution Cycles previews stay untouched.
"""
from collections import defaultdict
from pathlib import Path
import json
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

SITE = ((-16.5, 16.7), (-9.0, 20.5))
VERTEX = np.dtype([('position', '<i2', 4), ('normal', 'i1', 4), ('color', 'u1', 4)])
BASIS = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)


def field(sequence, prop, width, dtype):
    result = np.empty(len(sequence) * width, dtype=dtype)
    sequence.foreach_get(prop, result)
    return result.reshape(-1, width)


def site_mesh(obj, graph):
    evaluated = obj.evaluated_get(graph)
    corners = np.array([tuple(evaluated.matrix_world @ Vector(v)) for v in evaluated.bound_box])
    if any(corners[:, axis].max() < lo or corners[:, axis].min() > hi
           for axis, (lo, hi) in enumerate(SITE)):
        return None
    data = bpy.data.meshes.new_from_object(evaluated, depsgraph=graph)
    data.transform(evaluated.matrix_world)
    if any(corners[:, axis].min() < lo or corners[:, axis].max() > hi
           for axis, (lo, hi) in enumerate(SITE)):
        bm = bmesh.new()
        bm.from_mesh(data)
        for axis, bounds in enumerate(SITE):
            for bound, sign in zip(bounds, (1, -1)):
                point, normal = Vector((0, 0, 0)), Vector((0, 0, 0))
                point[axis], normal[axis] = bound, sign
                bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces],
                                       plane_co=point, plane_no=normal, dist=0.00001, clear_inner=True)
        bm.to_mesh(data)
        bm.free()
    return data


def collect():
    groups = defaultdict(lambda: defaultdict(list))
    graph = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.context.scene.objects:
        if obj.type not in ('MESH', 'CURVE') or obj.hide_render or not obj.visible_camera:
            continue
        group = obj.users_collection[0].name
        if group in ('Garden • distant woodland patches', 'Garden • rolling distant woodland margin'):
            continue
        if obj.name.startswith(('Outer orchard •', 'Surrounding meadow •', 'Lawn • individual fescue blades',
                                'Site • deep soil formation')):
            continue
        mesh = site_mesh(obj, graph)
        if mesh is None:
            continue
        try:
            mesh.calc_loop_triangles()
            if not mesh.loop_triangles:
                continue
            coords = field(mesh.vertices, 'co', 3, np.float32) @ BASIS
            normals = field(mesh.corner_normals, 'vector', 3, np.float32) @ BASIS
            vertex_ids = field(mesh.loops, 'vertex_index', 1, np.int32).ravel()
            loops = field(mesh.loop_triangles, 'loops', 3, np.int32)
            mats = field(mesh.loop_triangles, 'material_index', 1, np.int32).ravel()
            corners = np.zeros(len(vertex_ids), dtype=VERTEX)
            corners['position'][:, :3] = np.rint(coords[vertex_ids] * 1000)
            corners['normal'][:, :3] = np.rint(np.clip(normals, -1, 1) * 127)
            for index in np.unique(mats):
                material = mesh.materials[index] if index < len(mesh.materials) else None
                rgba = material.diffuse_color[:] if material else (0.7, 0.65, 0.55, 1)
                kind = 'Glass' if material and 'low iron' in material.name else 'Matte'
                if kind != 'Glass' and material and material.node_tree:
                    bs = material.node_tree.nodes.get('Principled BSDF')
                    if bs and bs.inputs['Metallic'].default_value > .45:
                        kind = 'Metal'
                selected = loops[mats == index].reshape(-1)
                batch = corners[selected]
                batch['color'] = np.clip(np.rint(np.array(rgba) * 255), 0, 255)
                if material and 'gingham' in material.name.lower() and mesh.uv_layers.active:
                    uv = field(mesh.uv_layers.active.data, 'uv', 2, np.float32)[selected]
                    checks = (np.sin(uv * (2 * np.pi) * (4.5, 8.8)) > 0).sum(axis=1)
                    batch['color'][:, :3] = np.array([[224,184,145],[184,128,135],[125,66,94]])[checks]
                groups[group][kind].append(batch)
        finally:
            bpy.data.meshes.remove(mesh)
    return groups


def export(destination):
    blob = bytearray()
    materials = []
    for name, roughness, metal, alpha in [('Matte', .7, 0, 1), ('Metal', .35, .62, 1), ('Glass', .16, 0, .14)]:
        material = dict(name=name, doubleSided=True, pbrMetallicRoughness=dict(
            baseColorFactor=[1,1,1,alpha], roughnessFactor=roughness, metallicFactor=metal))
        if alpha < 1:
            material['alphaMode'] = 'BLEND'
        materials.append(material)
    doc = dict(asset={'version':'2.0','generator':'Garden Studio static gallery export'},
               extensionsUsed=['KHR_mesh_quantization'], extensionsRequired=['KHR_mesh_quantization'],
               scene=0, scenes=[{'nodes':[0]}], nodes=[{'name':'GardenStudio','children':[]}],
               materials=materials, meshes=[], bufferViews=[], accessors=[])

    def view(data, target, stride=None):
        blob.extend(bytes((-len(blob)) % 4))
        record = dict(buffer=0, byteOffset=len(blob), byteLength=data.nbytes, target=target)
        if stride:
            record['byteStride'] = stride
        doc['bufferViews'].append(record)
        blob.extend(data.tobytes())
        return len(doc['bufferViews'])-1

    def accessor(view_id, offset, component, count, shape, **extra):
        doc['accessors'].append(dict(bufferView=view_id, byteOffset=offset, componentType=component,
                                     count=count, type=shape, **extra))
        return len(doc['accessors'])-1

    for group, batches in collect().items():
        primitives = []
        for kind, arrays in batches.items():
            data = np.concatenate(arrays)
            unique, inverse = np.unique(data.view('V16'), return_inverse=True)
            vertices = unique.view(VERTEX)
            coords = vertices['position'][:, :3]
            vb = view(vertices, 34962, 16)
            count = len(vertices)
            attrs = dict(POSITION=accessor(vb,0,5122,count,'VEC3',min=coords.min(axis=0).tolist(),max=coords.max(axis=0).tolist()),
                         NORMAL=accessor(vb,8,5120,count,'VEC3',normalized=True),
                         COLOR_0=accessor(vb,12,5121,count,'VEC4',normalized=True))
            idx = inverse.astype('<u2' if count<=65535 else '<u4').ravel()
            ix = accessor(view(idx,34963),0,5123 if idx.itemsize==2 else 5125,len(idx),'SCALAR')
            primitives.append(dict(attributes=attrs, indices=ix, material=['Matte','Metal','Glass'].index(kind)))
        doc['nodes'][0]['children'].append(len(doc['nodes']))
        doc['nodes'].append(dict(name=group, mesh=len(doc['meshes']),scale=[.001]*3))
        doc['meshes'].append(dict(name=group, primitives=primitives))
    blob.extend(bytes((-len(blob))%4))
    doc['buffers'] = [{'byteLength':len(blob)}]
    header=json.dumps(doc,separators=(',',':'),ensure_ascii=False).encode()
    header+=b' '*((-len(header))%4)
    with destination.open('wb') as out:
        out.write(struct.pack('<4sII',b'glTF',2,28+len(header)+len(blob)))
        out.write(struct.pack('<I4s',len(header),b'JSON')); out.write(header)
        out.write(struct.pack('<I4s',len(blob),b'BIN\0')); out.write(blob)


export(Path(sys.argv[sys.argv.index('--')+1]))
