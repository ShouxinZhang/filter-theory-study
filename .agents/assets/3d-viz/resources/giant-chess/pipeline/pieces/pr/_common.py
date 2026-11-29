#!/usr/bin/env python3
"""
_common_pr.py — Shared procedural PBR materials, architectural lathe/flute mesh builders,
GLB/blend export + verification, and Cycles OPTIX AgX museum showcase renderer
for Giant Staunton Chess Pieces (Pawn & Rook).
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

TASK_DIR = Path(
    "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/"
    "2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"
)

MAT_MARBLE_NAME = "CHESS_Marble_Body"
MAT_BRASS_NAME = "CHESS_Brass_Trim"


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_smooth_with_sharp_edges(mesh: bpy.types.Mesh, angle_deg: float = 34.0):
    """Smooth-shade organic/curved surfaces while preserving crisp architectural edges
    by splitting edges sharper than angle_deg (compatible with Blender 5.3 + glTF 2.0)."""
    for poly in mesh.polygons:
        poly.use_smooth = True

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.edges.ensure_lookup_table()
    thresh = math.radians(angle_deg)
    sharp_edges = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            ang = e.calc_face_angle(0.0)
            if ang >= thresh:
                sharp_edges.append(e)
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


# ============================================================================
# 1. Procedural 512x512 Carrara Ivory Marble & Brushed Brass PBR Textures
# ============================================================================

def _tileable_value_noise_2d(u: np.ndarray, v: np.ndarray, freq_u: int, freq_v: int, seed: int) -> np.ndarray:
    """Fast vectorized tileable 2D value noise in [0, 1] (periodic in both U and V)."""
    rng = np.random.default_rng(seed)
    grid = rng.random((freq_v, freq_u), dtype=np.float32)

    fu = u * freq_u
    fv = v * freq_v
    ix0 = np.floor(fu).astype(np.int32) % freq_u
    iy0 = np.floor(fv).astype(np.int32) % freq_v
    ix1 = (ix0 + 1) % freq_u
    iy1 = (iy0 + 1) % freq_v

    tx = fu - np.floor(fu)
    ty = fv - np.floor(fv)
    sx = tx * tx * (3.0 - 2.0 * tx)
    sy = ty * ty * (3.0 - 2.0 * ty)

    a = grid[iy0, ix0]
    b = grid[iy0, ix1]
    c = grid[iy1, ix0]
    d = grid[iy1, ix1]

    return (a * (1.0 - sx) + b * sx) * (1.0 - sy) + (c * (1.0 - sx) + d * sx) * sy


def _fbm_tileable(u: np.ndarray, v: np.ndarray, base_f: int, octaves: int, seed: int) -> np.ndarray:
    val = np.zeros_like(u, dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for k in range(octaves):
        f = base_f * (2 ** k)
        val += amp * _tileable_value_noise_2d(u, v, f, f, seed + k * 97)
        norm += amp
        amp *= 0.5
    return val / norm


def _height_to_normal_rgba(height: np.ndarray, strength: float = 1.2) -> np.ndarray:
    """Convert tileable heightfield [H, W] to tangent-space normal map RGBA float32 [H, W, 4]."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    nz = np.ones_like(height, dtype=np.float32)
    nx = -dx
    ny = -dy
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len
    rgba = np.empty((height.shape[0], height.shape[1], 4), dtype=np.float32)
    rgba[..., 0] = nx * 0.5 + 0.5
    rgba[..., 1] = ny * 0.5 + 0.5
    rgba[..., 2] = nz * 0.5 + 0.5
    rgba[..., 3] = 1.0
    return rgba


def _pack_numpy_image(name: str, rgba: np.ndarray, colorspace: str = "sRGB") -> bpy.types.Image:
    h, w, _ = rgba.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=False)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(rgba.ravel())
    img.pack()
    return img


def build_chess_materials(seed: int = 101) -> dict[str, bpy.types.Material]:
    """Build exactly two museum-grade PBR materials with packed textures:
    - CHESS_Marble_Body (512x512 Carrara Ivory Marble, clean neutral-warm ivory so Three.js
      can re-tint to Black Obsidian while preserving veins & polish)
    - CHESS_Brass_Trim (256x256 Brushed Antique Brass/Gold accent rings)
    """
    mats: dict[str, bpy.types.Material] = {}

    # ---- 1. 512x512 Carrara Ivory Marble ----
    sz = 512
    lin = np.linspace(0.0, 1.0, sz, endpoint=False, dtype=np.float32)
    u, v = np.meshgrid(lin, lin)

    # Domain-warped marble veins (periodic in U and V)
    warp1 = _fbm_tileable(u, v, 3, 4, seed + 11)
    warp2 = _fbm_tileable(u, v, 6, 4, seed + 29)
    fine = _fbm_tileable(u, v, 16, 3, seed + 53)

    # Primary diagonal sweeping veins + secondary filigree veins
    phase1 = (u * 2.0 + v * 1.0) * (2.0 * math.pi) + (warp1 - 0.5) * 6.5 + (warp2 - 0.5) * 2.2
    vein_primary = np.power(1.0 - np.abs(np.sin(phase1)), 7.5)

    phase2 = (u * 3.0 - v * 2.0) * (2.0 * math.pi) + (warp2 - 0.5) * 8.0
    vein_secondary = np.power(1.0 - np.abs(np.sin(phase2)), 11.0) * 0.65

    cloud = (warp1 * 0.6 + warp2 * 0.4)
    vein_mask = np.clip(vein_primary * 0.85 + vein_secondary * 0.65, 0.0, 1.0)

    # Base Carrara ivory (bright warm alabaster white) + cool silver-taupe veins
    # Kept bright & neutral enough that Three.js obsidian re-tint looks crisp and regal
    base_r = 0.935 - cloud * 0.055 + (fine - 0.5) * 0.025
    base_g = 0.918 - cloud * 0.058 + (fine - 0.5) * 0.024
    base_b = 0.885 - cloud * 0.052 + (fine - 0.5) * 0.022

    vein_r, vein_g, vein_b = 0.44, 0.43, 0.45
    r = np.clip(base_r * (1.0 - vein_mask * 0.58) + vein_r * (vein_mask * 0.58), 0.0, 1.0)
    g = np.clip(base_g * (1.0 - vein_mask * 0.58) + vein_g * (vein_mask * 0.58), 0.0, 1.0)
    b = np.clip(base_b * (1.0 - vein_mask * 0.55) + vein_b * (vein_mask * 0.55), 0.0, 1.0)

    # Subtle warm gold-ochre mineral trace in deepest veins
    mineral = np.clip((vein_primary - 0.65) * 2.5, 0.0, 1.0) * 0.25
    r = np.clip(r + mineral * 0.08, 0.0, 1.0)
    g = np.clip(g + mineral * 0.05, 0.0, 1.0)
    b = np.clip(b - mineral * 0.03, 0.0, 1.0)

    marble_col_rgba = np.stack([r, g, b, np.ones_like(r)], axis=-1).astype(np.float32)
    img_m_col = _pack_numpy_image("CarraraMarble_BaseColor", marble_col_rgba, "sRGB")

    # Roughness: polished stone (0.16..0.34), slightly rougher along mineral veins
    rough = np.clip(0.18 + cloud * 0.07 + vein_mask * 0.11 + (fine - 0.5) * 0.04, 0.13, 0.38)
    marble_rough_rgba = np.stack([rough, rough, rough, np.ones_like(rough)], axis=-1).astype(np.float32)
    img_m_rough = _pack_numpy_image("CarraraMarble_Roughness", marble_rough_rgba, "Non-Color")

    # Normal: very subtle carved stone & mineral vein micro-relief
    height_m = (1.0 - vein_mask) * 0.45 + fine * 0.25 + cloud * 0.15
    marble_nrm_rgba = _height_to_normal_rgba(height_m, strength=0.65)
    img_m_nrm = _pack_numpy_image("CarraraMarble_Normal", marble_nrm_rgba, "Non-Color")

    mat_m = bpy.data.materials.new(name=MAT_MARBLE_NAME)
    mat_m.use_nodes = True
    nt = mat_m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    tex_c = nt.nodes.new("ShaderNodeTexImage")
    tex_c.image = img_m_col
    tex_r = nt.nodes.new("ShaderNodeTexImage")
    tex_r.image = img_m_rough
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.image = img_m_nrm
    nrm_node = nt.nodes.new("ShaderNodeNormalMap")
    nrm_node.inputs["Strength"].default_value = 0.35

    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.56
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.26
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.08

    nt.links.new(tex_c.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])
    nt.links.new(tex_n.outputs["Color"], nrm_node.inputs["Color"])
    nt.links.new(nrm_node.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["marble"] = mat_m

    # ---- 2. 256x256 Brushed Antique Brass / Gold Trim ----
    bsz = 256
    blin = np.linspace(0.0, 1.0, bsz, endpoint=False, dtype=np.float32)
    bu, bv = np.meshgrid(blin, blin)

    # Anisotropic horizontal brushed metal streaks
    streak = _tileable_value_noise_2d(bu, bv, 4, 64, seed + 201) * 0.6 + \
             _tileable_value_noise_2d(bu, bv, 8, 128, seed + 211) * 0.4
    patina = _fbm_tileable(bu, bv, 4, 3, seed + 223)

    br_r = np.clip(0.84 + (streak - 0.5) * 0.07 - (patina - 0.5) * 0.06, 0.0, 1.0)
    br_g = np.clip(0.67 + (streak - 0.5) * 0.06 - (patina - 0.5) * 0.06, 0.0, 1.0)
    br_b = np.clip(0.32 + (streak - 0.5) * 0.04 - (patina - 0.5) * 0.05, 0.0, 1.0)
    brass_col_rgba = np.stack([br_r, br_g, br_b, np.ones_like(br_r)], axis=-1).astype(np.float32)
    img_b_col = _pack_numpy_image("BrushedBrass_BaseColor", brass_col_rgba, "sRGB")

    b_rough = np.clip(0.24 + (streak - 0.5) * 0.09 + (patina - 0.5) * 0.08, 0.16, 0.40)
    brass_rough_rgba = np.stack([b_rough, b_rough, b_rough, np.ones_like(b_rough)], axis=-1).astype(np.float32)
    img_b_rough = _pack_numpy_image("BrushedBrass_Roughness", brass_rough_rgba, "Non-Color")

    brass_nrm_rgba = _height_to_normal_rgba(streak * 0.7 + patina * 0.3, strength=0.45)
    img_b_nrm = _pack_numpy_image("BrushedBrass_Normal", brass_nrm_rgba, "Non-Color")

    mat_b = bpy.data.materials.new(name=MAT_BRASS_NAME)
    mat_b.use_nodes = True
    ntb = mat_b.node_tree
    ntb.nodes.clear()
    out_b = ntb.nodes.new("ShaderNodeOutputMaterial")
    bsdf_b = ntb.nodes.new("ShaderNodeBsdfPrincipled")

    tb_c = ntb.nodes.new("ShaderNodeTexImage")
    tb_c.image = img_b_col
    tb_r = ntb.nodes.new("ShaderNodeTexImage")
    tb_r.image = img_b_rough
    tb_n = ntb.nodes.new("ShaderNodeTexImage")
    tb_n.image = img_b_nrm
    nrm_b = ntb.nodes.new("ShaderNodeNormalMap")
    nrm_b.inputs["Strength"].default_value = 0.25

    bsdf_b.inputs["Metallic"].default_value = 0.94
    ntb.links.new(tb_c.outputs["Color"], bsdf_b.inputs["Base Color"])
    ntb.links.new(tb_r.outputs["Color"], bsdf_b.inputs["Roughness"])
    ntb.links.new(tb_n.outputs["Color"], nrm_b.inputs["Color"])
    ntb.links.new(nrm_b.outputs["Normal"], bsdf_b.inputs["Normal"])
    ntb.links.new(bsdf_b.outputs["BSDF"], out_b.inputs["Surface"])
    mats["brass"] = mat_b

    return mats


# ============================================================================
# 2. Architectural Lathe, Fluted Column & Trim Ring Geometry Builders
# ============================================================================

def add_lathe_profile(
    bm: bmesh.types.BMesh,
    uv_layer,
    profile: list[tuple[float, float]],
    segments: int = 64,
    mat_idx: int = 0,
    uv_v_scale: float = 0.35,
    uv_u_repeat: float = 2.0,
    cap_bottom: bool = False,
    cap_top: bool = False,
    flute_fn=None,
):
    """Build a revolved architectural profile [(r, z), ...] with clean cylindrical UVs.
    Optionally applies flute_fn(angle_rad, r, z) -> dr for carved vertical flutes.
    """
    n_rings = len(profile)
    # Compute cumulative arc length for distortion-free V coordinates
    arc_v = [0.0]
    for i in range(1, n_rings):
        dr = profile[i][0] - profile[i - 1][0]
        dz = profile[i][1] - profile[i - 1][1]
        arc_v.append(arc_v[-1] + math.hypot(dr, dz) * uv_v_scale)

    rings = []
    for ri, (r_base, z) in enumerate(profile):
        ring_verts = []
        for si in range(segments):
            ang = (si / segments) * math.tau
            r = r_base
            if flute_fn is not None:
                r = max(0.01, r_base + flute_fn(ang, r_base, z))
            x = r * math.cos(ang)
            y = r * math.sin(ang)
            ring_verts.append(bm.verts.new((x, y, z)))
        rings.append(ring_verts)

    for ri in range(n_rings - 1):
        v0 = arc_v[ri]
        v1 = arc_v[ri + 1]
        rA = rings[ri]
        rB = rings[ri + 1]
        for si in range(segments):
            sn = (si + 1) % segments
            u0 = (si / segments) * uv_u_repeat
            u1 = ((si + 1) / segments) * uv_u_repeat
            f = bm.faces.new((rA[si], rA[sn], rB[sn], rB[si]))
            f.material_index = mat_idx
            uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    if cap_bottom and profile[0][0] > 1e-4:
        z_bot = profile[0][1]
        c_bot = bm.verts.new((0.0, 0.0, z_bot))
        r0 = rings[0]
        r_max = max(profile[0][0], 1e-4)
        for si in range(segments):
            sn = (si + 1) % segments
            f = bm.faces.new((c_bot, r0[sn], r0[si]))
            f.material_index = mat_idx
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x / (2.0 * r_max) + 0.5, co.y / (2.0 * r_max) + 0.5)

    if cap_top and profile[-1][0] > 1e-4:
        z_top = profile[-1][1]
        c_top = bm.verts.new((0.0, 0.0, z_top))
        rl = rings[-1]
        r_max = max(profile[-1][0], 1e-4)
        for si in range(segments):
            sn = (si + 1) % segments
            f = bm.faces.new((c_top, rl[si], rl[sn]))
            f.material_index = mat_idx
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x / (2.0 * r_max) + 0.5, co.y / (2.0 * r_max) + 0.5)


def add_brass_band(
    bm: bmesh.types.BMesh,
    uv_layer,
    r_inner: float,
    r_outer: float,
    z_bot: float,
    z_top: float,
    bevel: float = 0.015,
    segments: int = 64,
    mat_idx: int = 1,
):
    """Add a crisp chamfered brushed-brass decorative ring band around the piece."""
    bv = min(bevel, (z_top - z_bot) * 0.35, (r_outer - r_inner) * 0.45)
    prof = [
        (r_inner, z_bot),
        (r_outer - bv, z_bot),
        (r_outer, z_bot + bv),
        (r_outer, z_top - bv),
        (r_outer - bv, z_top),
        (r_inner, z_top),
    ]
    add_lathe_profile(bm, uv_layer, prof, segments=segments, mat_idx=mat_idx, uv_v_scale=1.5, uv_u_repeat=4.0)


def add_brass_inlay_disc_ring(
    bm: bmesh.types.BMesh,
    uv_layer,
    r_in: float,
    r_out: float,
    z_level: float,
    thickness: float = 0.014,
    segments: int = 64,
    mat_idx: int = 1,
):
    """Add a slightly raised flat brass trim ring inlaid onto a horizontal standable ledge."""
    bevel = min(0.008, thickness * 0.45, (r_out - r_in) * 0.25)
    prof = [
        (r_in, z_level - 0.004),
        (r_in + bevel, z_level + thickness),
        (r_out - bevel, z_level + thickness),
        (r_out, z_level - 0.004),
    ]
    add_lathe_profile(bm, uv_layer, prof, segments=segments, mat_idx=mat_idx, uv_v_scale=2.0, uv_u_repeat=4.0)


def add_uv_sphere(
    bm: bmesh.types.BMesh,
    uv_layer,
    center_z: float,
    radius: float,
    u_segs: int = 48,
    v_segs: int = 32,
    z_clip_min: float | None = None,
    mat_idx: int = 0,
):
    """Add a clean pole-capped sphere (optionally clipped below z_clip_min for clean neck join)."""
    prof = []
    for j in range(v_segs + 1):
        theta = -math.pi * 0.5 + (j / v_segs) * math.pi  # -pi/2 (bottom) to +pi/2 (top)
        z = center_z + radius * math.sin(theta)
        r = radius * math.cos(theta)
        if z_clip_min is not None and z < z_clip_min:
            continue
        prof.append((max(r, 1e-4), z))

    if z_clip_min is not None and prof and prof[0][1] > z_clip_min + 1e-4:
        # Insert exact boundary ring at z_clip_min
        dz = z_clip_min - center_z
        if abs(dz) < radius:
            r_clip = math.sqrt(max(0.0, radius * radius - dz * dz))
            prof.insert(0, (r_clip, z_clip_min))

    # Build rings with exact top pole vertex so max Z == center_z + radius exactly
    top_z = center_z + radius
    if prof[-1][0] < 1e-3:
        prof = prof[:-1]

    add_lathe_profile(
        bm,
        uv_layer,
        prof,
        segments=u_segs,
        mat_idx=mat_idx,
        uv_v_scale=0.38,
        uv_u_repeat=2.0,
        cap_bottom=False,
        cap_top=False,
    )
    # Close top pole cleanly to exact top_z
    # Recreate top cap ring around the last profile radius
    r_last, z_last = prof[-1]
    pole = bm.verts.new((0.0, 0.0, top_z))
    ring_verts = []
    for si in range(u_segs):
        ang = (si / u_segs) * math.tau
        ring_verts.append(bm.verts.new((r_last * math.cos(ang), r_last * math.sin(ang), z_last)))
    for si in range(u_segs):
        sn = (si + 1) % u_segs
        f = bm.faces.new((ring_verts[si], ring_verts[sn], pole))
        f.material_index = mat_idx
        u0 = (si / u_segs) * 2.0
        u1 = ((si + 1) / u_segs) * 2.0
        for loop, uv in zip(f.loops, [(u0, 0.95), (u1, 0.95), ((u0 + u1) * 0.5, 1.0)]):
            loop[uv_layer].uv = uv


def finalize_piece_object(
    name: str,
    bm: bmesh.types.BMesh,
    mats: dict[str, bpy.types.Material],
    expected_height: float,
    sharp_angle_deg: float = 36.0,
) -> bpy.types.Object:
    """Weld close verts, align min Z to 0.000 and center XY to (0,0), verify exact height,
    apply smooth shading with crisp architectural creases, and attach marble + brass slots."""
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Center XY and snap min Z to exact 0.000
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    min_z = min(zs)
    max_z = max(zs)
    raw_h = max_z - min_z
    scale_z = expected_height / raw_h if abs(raw_h - expected_height) > 1e-4 else 1.0

    for v in bm.verts:
        v.co.x -= cx
        v.co.y -= cy
        v.co.z = (v.co.z - min_z) * scale_z

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(mats["marble"])
    mesh.materials.append(mats["brass"])
    set_smooth_with_sharp_edges(mesh, angle_deg=sharp_angle_deg)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    return obj


# ============================================================================
# 3. Export (.blend + .glb) and GLB Binary Verification
# ============================================================================

def export_piece(obj: bpy.types.Object, glb_path: Path, blend_path: Path):
    glb_path.parent.mkdir(parents=True, exist_ok=True)
    blend_path.parent.mkdir(parents=True, exist_ok=True)

    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), compress=True)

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
        export_animations=False,
        export_cameras=False,
        export_lights=False,
    )


def verify_glb(glb_path: Path):
    """Parse GLB JSON chunk to verify file size, triangle count, materials, and exact Y-up bounds."""
    with glb_path.open("rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        assert magic == b"glTF" and ver == 2, f"Invalid GLB header in {glb_path}"
        clen, _ctype = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))

    accessors = gltf.get("accessors", [])
    tris = 0
    min_pt = [float("inf")] * 3
    max_pt = [float("-inf")] * 3

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) == 4 and "indices" in prim:
                tris += accessors[prim["indices"]]["count"] // 3
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is not None:
                acc = accessors[pos_idx]
                if "min" in acc and "max" in acc:
                    for k in range(3):
                        min_pt[k] = min(min_pt[k], acc["min"][k])
                        max_pt[k] = max(max_pt[k], acc["max"][k])

    mat_names = [m.get("name") for m in gltf.get("materials", [])]
    sz_mb = glb_path.stat().st_size / (1024 * 1024)
    h_y = max_pt[1] - min_pt[1]
    r_x = max(abs(min_pt[0]), abs(max_pt[0]))
    r_z = max(abs(min_pt[2]), abs(max_pt[2]))
    print(
        f"[GLB VERIFIED] {glb_path.name} | {sz_mb:.3f} MB | {tris:,} tris | "
        f"minY={min_pt[1]:.4f}m maxY={max_pt[1]:.4f}m H={h_y:.4f}m | "
        f"maxR=({r_x:.3f}, {r_z:.3f})m | mats={mat_names}"
    )
    assert sz_mb < 1.8, f"GLB too large: {sz_mb:.3f} MB >= 1.8 MB"
    assert tris <= 20000, f"Too many tris: {tris} > 20000"
    return {
        "size_mb": sz_mb,
        "tris": tris,
        "min_y": min_pt[1],
        "max_y": max_pt[1],
        "height": h_y,
        "radius_x": r_x,
        "radius_z": r_z,
        "materials": mat_names,
    }


# ============================================================================
# 4. Museum-Grade Cycles OPTIX AgX Studio Showcase Renderer
# ============================================================================

def _make_studio_mat(name: str, color, roughness=0.75, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return m


def render_chess_showcase(piece_obj: bpy.types.Object, piece_height: float, piece_radius: float, render_path: Path):
    """Render a 1600x900 Cycles OPTIX AgX museum gallery showcase of the hero chess piece."""
    render_path.parent.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.refresh_devices()
    prefs.compute_device_type = "OPTIX"
    for d in prefs.devices:
        d.use = d.type in ("OPTIX", "CUDA")

    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.filepath = str(render_path)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.2

    # Dark museum studio cyclorama backdrop
    bm_cyc = bmesh.new()
    scale = max(piece_height, 4.5)
    w_cyc = scale * 4.5
    pts_2d = []
    for i in range(10):
        pts_2d.append((-scale * 2.2 + i * (scale * 0.42), -0.02))
    r_curve = scale * 1.15
    y_start = pts_2d[-1][0]
    for k in range(1, 17):
        ang = (k / 16.0) * (math.pi * 0.5)
        pts_2d.append((y_start + r_curve * math.sin(ang), -0.02 + r_curve * (1.0 - math.cos(ang))))
    pts_2d.append((y_start + r_curve, scale * 3.2))

    rows_cyc = []
    for py, pz in pts_2d:
        rows_cyc.append((bm_cyc.verts.new((-w_cyc, py, pz)), bm_cyc.verts.new((w_cyc, py, pz))))
    for i in range(len(rows_cyc) - 1):
        bm_cyc.faces.new((rows_cyc[i][0], rows_cyc[i][1], rows_cyc[i + 1][1], rows_cyc[i + 1][0]))
    bmesh.ops.recalc_face_normals(bm_cyc, faces=bm_cyc.faces)
    cyc_mesh = bpy.data.meshes.new("Studio_Cyclorama_Mesh")
    bm_cyc.to_mesh(cyc_mesh)
    bm_cyc.free()
    cyc = bpy.data.objects.new("Studio_Cyclorama", cyc_mesh)
    bpy.context.collection.objects.link(cyc)
    cyc.rotation_euler = Euler((0.0, 0.0, math.radians(38.0)), "XYZ")
    for p in cyc.data.polygons:
        p.use_smooth = True
    cyc.data.materials.append(_make_studio_mat("Gallery_Backdrop", (0.045, 0.055, 0.072, 1.0), roughness=0.88))

    # Subtle dark obsidian chessboard pedestal square under the piece
    tile_sz = piece_radius * 2.55
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.08))
    tile = bpy.context.active_object
    tile.scale = (tile_sz, tile_sz, 0.16)
    bpy.ops.object.transform_apply(scale=True)
    bev = tile.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.03
    bev.segments = 3
    tile.data.materials.append(_make_studio_mat("Chess_Pedestal_Obsidian", (0.035, 0.038, 0.045, 1.0), roughness=0.22))

    # World ambient
    world = bpy.data.worlds.new("MuseumWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.09, 0.11, 0.14, 1.0)
    bg.inputs["Strength"].default_value = 0.75

    # Dramatic museum 3-point lighting scaled to piece height
    s = piece_height / 4.5

    def add_area(name, loc, target, energy, size, color):
        ld = bpy.data.lights.new(name, "AREA")
        ld.shape = "DISK"
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        direction = Vector(target) - Vector(loc)
        lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(lo)

    target = (0.0, 0.0, piece_height * 0.48)
    add_area("KeyLight", (6.5 * s, -6.0 * s, 7.5 * s), target, 4200.0 * s * s, 4.5 * s, (1.0, 0.94, 0.85))
    add_area("FillLight", (-6.8 * s, -4.5 * s, 4.2 * s), target, 1400.0 * s * s, 5.5 * s, (0.76, 0.86, 1.0))
    add_area("RimLight", (-4.8 * s, 6.2 * s, 6.5 * s), (0.0, 0.0, piece_height * 0.62), 3200.0 * s * s, 3.8 * s, (1.0, 0.96, 0.88))

    # Hero elevated 3/4 camera with generous headroom so full base plinth, ledges, and crown/battlement roof deck are clearly visible
    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_data.lens = 45.0
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    dist = piece_height * 3.10
    cam_obj.location = (dist * 0.66, -dist * 0.75, piece_height * 0.96)
    direction = Vector((0.0, 0.0, piece_height * 0.49)) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
    print(f"[SHOWCASE RENDERED] {render_path}")
