"""Rebuild the analytic Blender material and the corresponding gallery release.

Run Blender with the original display mesh as the open file and pass a release
directory after --. The input master is never saved in place.
"""

import json
from pathlib import Path
import shutil
import sys

import bpy
import numpy as np
from mathutils import Matrix

HERE = Path(__file__).resolve().parent
# Blender runs -P entries outside the Python module search path.
sys.path.insert(0, str(HERE))
from field import Field, PALETTES, linear  # noqa: E402
from backends import BlenderNodes, GLSL, Samples, evaluate  # noqa: E402


def growth_material(field, role):
    group = bpy.data.node_groups.new("Growth field • " + role, "ShaderNodeTree")
    group.interface.new_socket(
        name="Position", in_out="INPUT", socket_type="NodeSocketVector"
    )
    group.interface.new_socket(
        name="Color", in_out="OUTPUT", socket_type="NodeSocketColor"
    )
    result = evaluate(field, BlenderNodes(group, role))
    end = group.nodes.new("NodeGroupOutput")
    end.location = (11000, 0)
    group.links.new(result, end.inputs["Color"])
    mat = bpy.data.materials.new("Crystal growth | " + role)
    mat.use_nodes = True
    mat["crystalRole"] = role
    mat.diffuse_color = (*linear(PALETTES[role][3]), 1)
    tree = mat.node_tree
    bs = tree.nodes.get("Principled BSDF")
    for key, value in {
        "Metallic": 0.13,
        "Roughness": 0.21,
        "Transmission Weight": 0.21,
        "Coat Weight": 0.42,
        "Coat Roughness": 0.14,
        "IOR": 1.52,
    }.items():
        bs.inputs[key].default_value = value
    coord = tree.nodes.new("ShaderNodeTexCoord")
    coord.location = (-600, 100)
    call = tree.nodes.new("ShaderNodeGroup")
    call.node_tree = group
    call.location = (-340, 100)
    tree.links.new(coord.outputs["Object"], call.inputs["Position"])
    tree.links.new(call.outputs["Color"], bs.inputs["Base Color"])
    return mat


def assign_materials(objects, field):
    mats = {role: growth_material(field, role) for role in PALETTES}
    # The original key-face atlas was shared. Recover the rose east button and
    # the four citrine controls from their independent mesh names.
    for obj in objects:
        for slot in obj.material_slots:
            name = slot.material.name
            if name.startswith("Aurora •"):
                slot.material = mats["shell"]
            elif name.startswith(("Tourmaline", "Morganite")) or (
                name.startswith("Gem cuts") and obj.name.startswith("East")
            ):
                slot.material = mats["rose"]
            elif name.startswith(("Gem cuts", "Citrine", "Heliodor")):
                slot.material = mats["honey"]
        for layer in list(obj.data.uv_layers):
            obj.data.uv_layers.remove(layer)
    for m in list(bpy.data.materials):
        if not m.users:
            bpy.data.materials.remove(m)
    for image in list(bpy.data.images):
        if image.source == "FILE" and not image.users:
            bpy.data.images.remove(image)
    assert not any(
        n.type == "TEX_IMAGE"
        for ob in objects
        for s in ob.material_slots
        for n in s.material.node_tree.nodes
    )
    return mats


def vertex_preview(obj, field):
    """Per-corner samples keep metal/pearl unmodulated at material borders."""
    mesh = obj.data
    if not any(slot.material.get("crystalRole") for slot in obj.material_slots):
        return
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    coords = coords.reshape(-1, 3)
    loops = np.array([loop.vertex_index for loop in mesh.loops])
    colors = np.ones((len(loops), 4), dtype=np.float32)
    for slot in obj.material_slots:
        role = slot.material.get("crystalRole")
        if role:
            indices = [
                i
                for p in mesh.polygons
                if p.material_index == slot.slot_index
                for i in p.loop_indices
            ]
            sampled = evaluate(field, Samples(coords, role))
            colors[indices, :3] = np.clip(sampled[loops[indices]], 0, 1)
    attr = mesh.color_attributes.new(
        name="Crystal fallback", type="FLOAT_COLOR", domain="CORNER"
    )
    attr.data.foreach_set("color", colors.ravel())
    mesh.color_attributes.active_color = attr


def export_web(out, objects, mats, field):
    # Meshes have a common identity frame in the input. Bake metric positions
    # and compensate Blender's Z-up -> glTF Y-up conversion for a face-on view.
    scene = bpy.context.scene
    unit = scene.unit_settings.scale_length
    base = min(v.co.y for ob in objects for v in ob.data.vertices)
    transform = (
        Matrix.Scale(unit, 4)
        @ Matrix.Rotation(np.pi / 2, 4, "X")
        @ Matrix.Translation((0, -base, 0))
    )
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        assert ob.matrix_world == Matrix.Identity(4), ob.name
        vertex_preview(ob, field)
        ob.data.transform(transform)
        ob.select_set(True)
    for mat in mats.values():
        mat["crystalUnit"] = unit
        mat["crystalFloor"] = base
        tree = mat.node_tree
        bs = tree.nodes.get("Principled BSDF")
        for link in list(bs.inputs["Base Color"].links):
            tree.links.remove(link)
        bs.inputs["Base Color"].default_value = (1, 1, 1, 1)
    scene.unit_settings.scale_length = 1
    bpy.ops.export_scene.gltf(
        filepath=str(out / "aurora_crystal_gamepad.glb"),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_animations=False,
        export_texcoords=False,
        export_extras=True,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
        export_cameras=False,
        export_lights=False,
    )
    shader = GLSL().shader(field)
    palette = {r: [linear(c) for c in cs] for r, cs in PALETTES.items()}
    (out / "growth.js").write_text(
        "export const palettes = "
        + json.dumps(palette)
        + ";\nexport const field = "
        + json.dumps(shader)
        + ";\n"
    )
    shutil.copy2(HERE / "showcase.js", out / "showcase.js")


def main():
    dst = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    dst.mkdir(parents=True, exist_ok=True)
    field = Field()
    objects = [ob for ob in bpy.context.scene.objects if ob.type == "MESH"]
    assert len(objects) == 27
    mats = assign_materials(objects, field)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.scene.render.filepath = "//正面.png"
    bpy.ops.wm.save_as_mainfile(filepath=str(dst / "水晶手柄-程序化.blend"))
    export_web(dst, objects, mats, field)


if __name__ == "__main__":
    main()
