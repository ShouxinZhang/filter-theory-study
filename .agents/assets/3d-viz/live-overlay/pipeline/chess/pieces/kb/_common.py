"""Shared craftsmanship utilities for Giant Staunton Chess Knight & Bishop.

Builds museum-grade procedural 512x512 packed Carrara Ivory Marble (CHESS_Mat_Body)
and Brushed Gold (CHESS_Mat_Trim) PBR materials, lathe/profile mesh builders,
UV projection helpers, GLB/blend export, and studio showcase rendering.
"""

from __future__ import annotations

import math
import os
import tempfile
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

TASK_ROOT = Path(
    "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/"
    "2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"
)

GLB_DIR = TASK_ROOT / "outputs" / "web" / "assets" / "chess" / "pieces"
BLEND_DIR = TASK_ROOT / "pipeline" / "blend"
RENDER_DIR = TASK_ROOT / "outputs" / "renders" / "chess"


def ensure_dirs() -> None:
    GLB_DIR.mkdir(parents=True, exist_ok=True)
    BLEND_DIR.mkdir(parents=True, exist_ok=True)
    RENDER_DIR.mkdir(parents=True, exist_ok=True)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


# ---------------------------------------------------------------------------
# Procedural Tileable 512x512 Textures (Carrara Ivory Marble & Brushed Gold)
# ---------------------------------------------------------------------------

def _tileable_fbm(
    size: int,
    freqs: Sequence[Tuple[int, float]],
    seed: int,
) -> np.ndarray:
    """Generate a smooth periodic (tileable) 2D fBm field in [0, 1] using FFT."""
    rng = np.random.default_rng(seed)
    field = np.zeros((size, size), dtype=np.float32)
    ky = np.fft.fftfreq(size) * size
    kx = np.fft.fftfreq(size) * size
    KX, KY = np.meshgrid(kx, ky)
    K2 = KX * KX + KY * KY

    total_amp = 0.0
    for f_cut, amp in freqs:
        noise = rng.standard_normal((size, size)).astype(np.float32)
        spec = np.fft.fft2(noise)
        # Smooth Gaussian band/low-pass filter for organic marble flow
        filt = np.exp(-K2 / (2.0 * (f_cut ** 2)))
        filt[0, 0] = 0.0
        layer = np.fft.ifft2(spec * filt).real.astype(np.float32)
        std = float(np.std(layer)) + 1e-8
        layer = (layer - float(np.mean(layer))) / std
        field += amp * layer
        total_amp += amp

    field /= max(total_amp, 1e-6)
    mn, mx = float(field.min()), float(field.max())
    return (field - mn) / max(mx - mn, 1e-6)


def _create_packed_image(name: str, rgba: np.ndarray, colorspace: str = "sRGB") -> bpy.types.Image:
    """Create a Blender image from a (H, W, 4) float32 array in [0, 1] and pack it safely."""
    h, w, _ = rgba.shape
    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=False, float_buffer=False)
    img.pixels.foreach_set(np.clip(rgba, 0.0, 1.0).ravel())
    img.update()
    # Save to a temporary PNG then pack into the blend file so Blender 5.3 EEVEE & glTF
    # always read the committed pixel buffer rather than an uninitialized packed stub.
    tmp_path = os.path.join(tempfile.gettempdir(), f"{name}_{os.getpid()}.png")
    img.filepath_raw = tmp_path
    img.file_format = "PNG"
    img.save()
    img.pack()
    try:
        os.remove(tmp_path)
    except OSError:
        pass
    img.colorspace_settings.name = colorspace
    return img


def build_chess_materials(tex_size: int = 512) -> Tuple[bpy.types.Material, bpy.types.Material]:
    """Create CHESS_Mat_Body (Carrara Ivory Marble) and CHESS_Mat_Trim (Brushed Gold)."""
    # 1. Carrara Ivory Marble textures (512x512)
    y = np.linspace(0.0, 1.0, tex_size, endpoint=False, dtype=np.float32)
    x = np.linspace(0.0, 1.0, tex_size, endpoint=False, dtype=np.float32)
    X, Y = np.meshgrid(x, y)

    warp_x = _tileable_fbm(tex_size, [(3, 1.0), (7, 0.55), (16, 0.25)], seed=101)
    warp_y = _tileable_fbm(tex_size, [(3, 1.0), (8, 0.50), (18, 0.22)], seed=202)
    fine = _tileable_fbm(tex_size, [(10, 0.7), (24, 0.45), (48, 0.25)], seed=303)
    cloud = _tileable_fbm(tex_size, [(2, 1.0), (5, 0.5), (12, 0.2)], seed=404)

    # Diagonal flowing Carrara veins (periodic in [0, 1])
    phase1 = 2.0 * math.pi * (2.0 * X + 1.0 * Y) + 3.8 * (warp_x - 0.5) + 1.4 * (fine - 0.5)
    vein_primary = np.power(1.0 - np.abs(np.sin(phase1)), 7.5)

    phase2 = 2.0 * math.pi * (1.0 * X - 2.0 * Y) + 4.4 * (warp_y - 0.5) + 1.8 * (fine - 0.5)
    vein_secondary = np.power(1.0 - np.abs(np.sin(phase2)), 11.0)

    # Subtle warm-ivory base with cool-warm Carrara veining
    base_r = 0.945 - 0.040 * cloud - 0.015 * fine
    base_g = 0.928 - 0.042 * cloud - 0.016 * fine
    base_b = 0.892 - 0.040 * cloud - 0.014 * fine

    vein_mix = np.clip(0.52 * vein_primary + 0.34 * vein_secondary, 0.0, 0.82)
    # Vein color: refined warm-slate marble grey
    vr, vg, vb = 0.58, 0.57, 0.55
    r = base_r * (1.0 - vein_mix) + vr * vein_mix
    g = base_g * (1.0 - vein_mix) + vg * vein_mix
    b = base_b * (1.0 - vein_mix) + vb * vein_mix

    # Micro golden-mineral whisper along fine veins
    mineral = np.clip(vein_secondary * 0.45, 0.0, 1.0)
    r = r * (1.0 - 0.08 * mineral) + 0.82 * 0.08 * mineral
    g = g * (1.0 - 0.08 * mineral) + 0.77 * 0.08 * mineral
    b = b * (1.0 - 0.08 * mineral) + 0.68 * 0.08 * mineral

    marble_rgba = np.stack([r, g, b, np.ones_like(r)], axis=-1).astype(np.float32)
    img_marble_col = _create_packed_image("CHESS_Carrara_BaseColor", marble_rgba, "sRGB")

    # Roughness map: polished ivory stone (0.19 - 0.34), slightly rougher in veins
    rough = np.clip(0.20 + 0.07 * fine + 0.09 * vein_mix + 0.03 * cloud, 0.16, 0.40)
    rough_rgba = np.stack([rough, rough, rough, np.ones_like(rough)], axis=-1).astype(np.float32)
    img_marble_rough = _create_packed_image("CHESS_Carrara_Roughness", rough_rgba, "Non-Color")

    mat_body = bpy.data.materials.new("CHESS_Mat_Body")
    mat_body.use_nodes = True
    nt = mat_body.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (500, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, 0)
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.58
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.18
        bsdf.inputs["Coat Roughness"].default_value = 0.12

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-650, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-440, 0)
    mapping.inputs["Scale"].default_value = (1.6, 1.6, 1.6)

    tex_col = nt.nodes.new("ShaderNodeTexImage")
    tex_col.location = (-180, 140)
    tex_col.image = img_marble_col

    tex_rough = nt.nodes.new("ShaderNodeTexImage")
    tex_rough.location = (-180, -140)
    tex_rough.image = img_marble_rough

    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex_col.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], tex_rough.inputs["Vector"])
    nt.links.new(tex_col.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    # 2. Brushed Gold textures (512x512)
    rng = np.random.default_rng(777)
    # Horizontal brushed streaks (anisotropic feel in albedo & roughness)
    streak_1d = rng.standard_normal((tex_size, 1)).astype(np.float32)
    streak_2d = np.repeat(streak_1d, tex_size, axis=1)
    # Smooth slightly horizontally
    grain = _tileable_fbm(tex_size, [(6, 0.5), (20, 0.5), (60, 0.35)], seed=888)
    brushed = 0.65 * (streak_2d * 0.15 + 0.5) + 0.35 * grain
    brushed = np.clip(brushed, 0.0, 1.0)

    gr = np.clip(0.84 + 0.08 * (brushed - 0.5), 0.72, 0.94)
    gg = np.clip(0.68 + 0.07 * (brushed - 0.5), 0.56, 0.80)
    gb = np.clip(0.32 + 0.05 * (brushed - 0.5), 0.22, 0.44)
    gold_rgba = np.stack([gr, gg, gb, np.ones_like(gr)], axis=-1).astype(np.float32)
    img_gold_col = _create_packed_image("CHESS_Gold_BaseColor", gold_rgba, "sRGB")

    g_rough = np.clip(0.24 + 0.14 * (brushed - 0.5) + 0.05 * (grain - 0.5), 0.16, 0.40)
    g_rough_rgba = np.stack([g_rough, g_rough, g_rough, np.ones_like(g_rough)], axis=-1).astype(np.float32)
    img_gold_rough = _create_packed_image("CHESS_Gold_Roughness", g_rough_rgba, "Non-Color")

    mat_trim = bpy.data.materials.new("CHESS_Mat_Trim")
    mat_trim.use_nodes = True
    nt2 = mat_trim.node_tree
    nt2.nodes.clear()

    out2 = nt2.nodes.new("ShaderNodeOutputMaterial")
    out2.location = (500, 0)
    bsdf2 = nt2.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf2.location = (180, 0)
    bsdf2.inputs["Metallic"].default_value = 0.94

    tc2 = nt2.nodes.new("ShaderNodeTexCoord")
    tc2.location = (-600, 0)
    tex_gcol = nt2.nodes.new("ShaderNodeTexImage")
    tex_gcol.location = (-180, 140)
    tex_gcol.image = img_gold_col

    tex_grough = nt2.nodes.new("ShaderNodeTexImage")
    tex_grough.location = (-180, -140)
    tex_grough.image = img_gold_rough

    nt2.links.new(tc2.outputs["UV"], tex_gcol.inputs["Vector"])
    nt2.links.new(tc2.outputs["UV"], tex_grough.inputs["Vector"])
    nt2.links.new(tex_gcol.outputs["Color"], bsdf2.inputs["Base Color"])
    nt2.links.new(tex_grough.outputs["Color"], bsdf2.inputs["Roughness"])
    nt2.links.new(bsdf2.outputs["BSDF"], out2.inputs["Surface"])

    return mat_body, mat_trim


# ---------------------------------------------------------------------------
# Geometry Builders
# ---------------------------------------------------------------------------

def set_smooth_shading(obj: bpy.types.Object) -> None:
    mesh = obj.data
    if not isinstance(mesh, bpy.types.Mesh):
        return
    polys = mesh.polygons
    polys.foreach_set("use_smooth", [True] * len(polys))
    mesh.update()


def apply_cylindrical_uv(obj: bpy.types.Object, scale_u: float = 1.0, scale_v: float = 0.22) -> None:
    """Assign clean cylindrical/triplanar-friendly UV coordinates."""
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv_layer = bm.loops.layers.uv.verify()

    for face in bm.faces:
        n = face.normal
        # Use planar XY for near-horizontal caps, cylindrical around Z for vertical surfaces
        if abs(n.z) > 0.82:
            for loop in face.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * scale_v + 0.5, co.y * scale_v + 0.5)
        else:
            # Handle seam cleanly per-face
            us = []
            vs = []
            for loop in face.loops:
                co = loop.vert.co
                ang = math.atan2(co.y, co.x)
                u = (ang / (2.0 * math.pi) + 0.5) * scale_u
                v = co.z * scale_v
                us.append(u)
                vs.append(v)
            if max(us) - min(us) > 0.5 * scale_u:
                us = [u + scale_u if u < 0.5 * scale_u else u for u in us]
            for loop, u, v in zip(face.loops, us, vs):
                loop[uv_layer].uv = (u, v)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def apply_box_uv(obj: bpy.types.Object, scale: float = 0.25) -> None:
    """Assign clean seamless box-projected UV coordinates for organic sculpted parts."""
    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    uv_layer = bm.loops.layers.uv.verify()

    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if ax >= ay and ax >= az:
                u, v = co.y * scale, co.z * scale
            elif ay >= ax and ay >= az:
                u, v = co.x * scale, co.z * scale
            else:
                u, v = co.x * scale, co.y * scale
            loop[uv_layer].uv = (u, v)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def build_lathe_object(
    name: str,
    profile: Sequence[Tuple[float, float, int]],
    segments: int,
    materials: Sequence[bpy.types.Material],
    cap_bottom: bool = True,
    cap_top: bool = True,
    flute_fn=None,
) -> bpy.types.Object:
    """Build a revolved (lathe) mesh from (radius, z, mat_idx) points.

    Optional `flute_fn(r, z, theta) -> new_r` modulates radius for fluted columns.
    """
    bm = bmesh.new()
    rings: List[List[bmesh.types.BMVert]] = []
    ring_mats: List[int] = []

    for r, z, mat_idx in profile:
        ring: List[bmesh.types.BMVert] = []
        for s in range(segments):
            theta = (2.0 * math.pi * s) / segments
            rr = flute_fn(r, z, theta) if flute_fn is not None else r
            v = bm.verts.new((rr * math.cos(theta), rr * math.sin(theta), z))
            ring.append(v)
        rings.append(ring)
        ring_mats.append(mat_idx)

    bm.verts.ensure_lookup_table()

    for i in range(len(rings) - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        # Use upper ring's material index unless both match
        m_idx = ring_mats[i + 1] if ring_mats[i] != ring_mats[i + 1] else ring_mats[i]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = m_idx
            f.smooth = True

    if cap_bottom and profile[0][0] > 1e-4:
        center_b = bm.verts.new((0.0, 0.0, profile[0][1]))
        r0 = rings[0]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((center_b, r0[sn], r0[s]))
            f.material_index = ring_mats[0]
            f.smooth = False

    if cap_top and profile[-1][0] > 1e-4:
        center_t = bm.verts.new((0.0, 0.0, profile[-1][1]))
        rt = rings[-1]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((center_t, rt[s], rt[sn]))
            f.material_index = ring_mats[-1]
            f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    for m in materials:
        obj.data.materials.append(m)

    apply_cylindrical_uv(obj)
    return obj


def build_gold_ring(
    name: str,
    radius: float,
    z_center: float,
    tube_r: float,
    tube_h: float,
    segments: int,
    materials: Sequence[bpy.types.Material],
    mat_idx: int = 1,
) -> bpy.types.Object:
    """Build a crisp, slightly flattened brushed-gold decorative torus/collar ring."""
    bm = bmesh.new()
    minor_segs = 12
    rings = []
    for i in range(segments):
        theta = 2.0 * math.pi * i / segments
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segs):
            phi = 2.0 * math.pi * j / minor_segs
            rr = radius + tube_r * math.cos(phi)
            zz = z_center + tube_h * math.sin(phi)
            ring.append(bm.verts.new((rr * ct, rr * st, zz)))
        rings.append(ring)

    for i in range(segments):
        inext = (i + 1) % segments
        for j in range(minor_segs):
            jnext = (j + 1) % minor_segs
            f = bm.faces.new((rings[i][j], rings[inext][j], rings[inext][jnext], rings[i][jnext]))
            f.material_index = mat_idx
            f.smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    for m in materials:
        obj.data.materials.append(m)
    apply_cylindrical_uv(obj, scale_u=2.0, scale_v=1.2)
    return obj


def join_objects(objects: Sequence[bpy.types.Object], final_name: str) -> bpy.types.Object:
    """Apply all modifiers on objects and join them into a single named mesh object."""
    bpy.ops.object.select_all(action="DESELECT")
    valid = [o for o in objects if o is not None and o.type == "MESH"]
    for o in valid:
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        for mod in list(o.modifiers):
            bpy.ops.object.modifier_apply(modifier=mod.name)
        o.select_set(False)

    bpy.ops.object.select_all(action="DESELECT")
    for o in valid:
        o.select_set(True)
    bpy.context.view_layer.objects.active = valid[0]
    if len(valid) > 1:
        bpy.ops.object.join()

    obj = bpy.context.view_layer.objects.active
    obj.name = final_name
    obj.data.name = final_name + "_Mesh"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return obj


def calibrate_and_verify(
    obj: bpy.types.Object,
    target_height: float,
    target_base_r: float,
) -> dict:
    """Strictly align bottom to Z=0.000, calibrate height to target_height, and compute stats."""
    mesh = obj.data
    verts = mesh.vertices
    zs = [v.co.z for v in verts]
    min_z = min(zs)
    max_z = max(zs)
    cur_h = max_z - min_z

    # Shift so min_z == 0.000 exactly
    if abs(min_z) > 1e-7:
        for v in verts:
            v.co.z -= min_z

    # Gently calibrate Z so exact height == target_height (preserves base at Z=0)
    if cur_h > 1e-4 and abs(cur_h - target_height) > 1e-5:
        sz = target_height / cur_h
        for v in verts:
            v.co.z *= sz

    mesh.update()

    # Recompute exact metrics
    xs = [v.co.x for v in verts]
    ys = [v.co.y for v in verts]
    zs = [v.co.z for v in verts]
    base_rs = [math.hypot(v.co.x, v.co.y) for v in verts if v.co.z <= 0.35]
    max_base_r = max(base_rs) if base_rs else 0.0

    # Triangulate count (without modifying mesh)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    tri_count = sum(max(1, len(f.verts) - 2) for f in bm.faces)
    bm.free()

    stats = {
        "name": obj.name,
        "min_x": min(xs),
        "max_x": max(xs),
        "min_y": min(ys),
        "max_y": max(ys),
        "min_z": min(zs),
        "max_z": max(zs),
        "height": max(zs) - min(zs),
        "base_radius": max_base_r,
        "target_base_r": target_base_r,
        "tris": tri_count,
        "verts": len(verts),
    }
    return stats


def export_piece(
    obj: bpy.types.Object,
    glb_path: Path,
    blend_path: Path,
) -> int:
    """Export the single piece object to GLB (Y-up) and save the .blend file."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.export_scene.gltf(
        filepath=str(glb_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
    )

    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    return glb_path.stat().st_size


# ---------------------------------------------------------------------------
# Museum Studio Showcase Renderer
# ---------------------------------------------------------------------------

def render_showcase(
    obj: bpy.types.Object,
    output_png: Path,
    height: float,
    cam_azimuth_deg: float = -38.0,
    cam_elev_deg: float = 14.0,
    dist_mult: float = 1.95,
    res_x: int = 1280,
    res_y: int = 1120,
) -> None:
    """Render a clean museum-studio showcase PNG (does not touch saved GLB/blend)."""
    scene = bpy.context.scene
    # Auto-select EEVEE engine compatible with Blender 4.x / 5.x
    engines = [item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items]
    if "BLENDER_EEVEE" in engines:
        scene.render.engine = "BLENDER_EEVEE"
    elif "BLENDER_EEVEE_NEXT" in engines:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    else:
        scene.render.engine = "CYCLES"

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output_png)

    # Color management
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.15

    # Dark warm-slate studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.052, 0.068, 1.0)
        bg.inputs["Strength"].default_value = 0.65

    # Studio pedestal floor (subtle dark polished stone)
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=12.0, depth=0.2, location=(0, 0, -0.1))
    floor = bpy.context.active_object
    floor.name = "_StudioFloor"
    mat_floor = bpy.data.materials.new("_StudioFloorMat")
    mat_floor.use_nodes = True
    f_bsdf = mat_floor.node_tree.nodes.get("Principled BSDF")
    if f_bsdf:
        f_bsdf.inputs["Base Color"].default_value = (0.055, 0.060, 0.075, 1.0)
        f_bsdf.inputs["Roughness"].default_value = 0.28
        f_bsdf.inputs["Metallic"].default_value = 0.10
    floor.data.materials.append(mat_floor)

    # 1.84m Robot scale reference silhouette (subtle matte blue-grey cylinder next to piece)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.28, depth=1.84, location=(0.0, -3.1, 0.92))
    ref_cyl = bpy.context.active_object
    ref_cyl.name = "_ScaleRef_1p84m"
    mat_ref = bpy.data.materials.new("_ScaleRefMat")
    mat_ref.use_nodes = True
    r_bsdf = mat_ref.node_tree.nodes.get("Principled BSDF")
    if r_bsdf:
        r_bsdf.inputs["Base Color"].default_value = (0.18, 0.42, 0.62, 1.0)
        r_bsdf.inputs["Roughness"].default_value = 0.55
    ref_cyl.data.materials.append(mat_ref)

    # Three-point museum lighting
    def add_area_light(name, loc, target, energy, size, color):
        ldata = bpy.data.lights.new(name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        direction = Vector(target) - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    mid_z = height * 0.52
    add_area_light("KeyLight", (8.5, -7.5, height * 1.25), (0, 0, mid_z), 3600.0, 5.5, (1.0, 0.96, 0.90))
    add_area_light("FillLight", (-7.5, -6.5, height * 0.72), (0, 0, mid_z), 1200.0, 6.5, (0.78, 0.88, 1.0))
    add_area_light("RimLight", (-6.0, 8.5, height * 1.15), (0, 0, mid_z), 2600.0, 4.5, (1.0, 0.93, 0.82))
    add_area_light("TopAccent", (1.5, -1.0, height + 5.5), (0, 0, height * 0.6), 900.0, 4.0, (0.95, 0.97, 1.0))

    # Camera framed cleanly on full piece
    az = math.radians(cam_azimuth_deg)
    el = math.radians(cam_elev_deg)
    dist = height * dist_mult
    target = Vector((0.0, 0.0, height * 0.49))
    cam_pos = target + Vector((
        dist * math.cos(el) * math.cos(az),
        dist * math.cos(el) * math.sin(az),
        dist * math.sin(el),
    ))

    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_data.lens = 48.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = (target - cam_pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
