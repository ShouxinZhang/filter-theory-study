#!/usr/bin/env python3
"""Shared textures, PBR materials, geometry builders, and GLB exporter for mountain/architecture."""

import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler
import numpy as np


TASK_DIR = "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"

CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/local/share/fonts/simsun.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]


# ---------------------------------------------------------------------------
# Scene Cleanup & Procedural PBR Texture Synthesis (NumPy)
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def make_image_from_rgba(name, rgba_float):
    h, w, _ = rgba_float.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    flat = np.clip(rgba_float, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


def fbm_2d(h, w, freqs, weights, seed=42):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx /= float(w)
    yy /= float(h)
    acc = np.zeros((h, w), dtype=np.float32)
    wsum = 0.0
    for f, wt in zip(freqs, weights):
        gx = int(max(2, f))
        gy = int(max(2, f))
        grid = rng.random((gy, gx), dtype=np.float32)
        u = (xx * gx) % gx
        v = (yy * gy) % gy
        x0 = np.floor(u).astype(np.int32)
        y0 = np.floor(v).astype(np.int32)
        x1 = (x0 + 1) % gx
        y1 = (y0 + 1) % gy
        fx = u - x0
        fy = v - y0
        sx = fx * fx * (3.0 - 2.0 * fx)
        sy = fy * fy * (3.0 - 2.0 * fy)
        c00 = grid[y0, x0]
        c10 = grid[y0, x1]
        c01 = grid[y1, x0]
        c11 = grid[y1, x1]
        val = (c00 * (1.0 - sx) + c10 * sx) * (1.0 - sy) + (c01 * (1.0 - sx) + c11 * sx) * sy
        acc += val * wt
        wsum += wt
    return acc / max(wsum, 1e-6)


def generate_textures():
    tex = {}
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H

    # 1. Lingnan Light Bush-Hammered Ashlar Granite (广东麻石)
    rng = np.random.default_rng(101)
    g_n = fbm_2d(H, W, [6, 18, 48, 128], [0.30, 0.30, 0.24, 0.16], seed=101)
    speck = rng.normal(0.0, 0.055, size=(H, W)).astype(np.float32)
    biotite = (rng.random((H, W)) < 0.085).astype(np.float32) * (-0.22)
    quartz = (rng.random((H, W)) < 0.065).astype(np.float32) * 0.12

    # Crisp ashlar block joints (running bond)
    rows = 6.0
    cols = 3.0
    row_idx = np.floor(v * rows).astype(np.int32)
    u_shift = (u + (row_idx % 2) * 0.5 / cols) % 1.0
    h_dist = np.abs(v * rows - np.round(v * rows))
    v_dist = np.abs(u_shift * cols - np.round(u_shift * cols))
    mortar_h = np.clip((h_dist - 0.014) / 0.020, 0.0, 1.0)
    mortar_v = np.clip((v_dist - 0.008) / 0.015, 0.0, 1.0)
    mortar = np.minimum(mortar_h, mortar_v)
    block_tone = rng.uniform(0.92, 1.07, size=(6, 4)).astype(np.float32)[
        row_idx % 6, np.floor(u_shift * cols).astype(np.int32) % 4
    ]

    val_g = np.clip((0.64 + 0.14 * g_n + speck + biotite + quartz) * block_tone, 0.25, 0.92)
    val_g = val_g * (0.62 + 0.38 * mortar)
    r_g = np.clip(val_g * 1.03, 0.0, 1.0)
    g_g = np.clip(val_g * 0.99, 0.0, 1.0)
    b_g = np.clip(val_g * 0.93, 0.0, 1.0)
    tex["granite_light"] = make_image_from_rgba(
        "LHS_Granite_Light_Albedo", np.stack([r_g, g_g, b_g, np.ones_like(r_g)], axis=-1)
    )

    # 2. Natural-Hewn Lingnan Cliff / Monolith Granite (北麓景石天然暖灰花岗岩，细腻矿脉零斑块感)
    rng2 = np.random.default_rng(202)
    m_low = fbm_2d(H, W, [3, 8, 20, 48, 112], [0.30, 0.26, 0.20, 0.14, 0.10], seed=202)
    m_strata = np.sin((v * 4.2 + m_low * 1.9 + u * 0.6) * math.pi * 2.0) * 0.5 + 0.5
    m_vein = fbm_2d(H, W, [6, 18, 52], [0.45, 0.35, 0.20], seed=212)
    # Subtle natural stone fissure lines (gentle contrast 0.80..1.00, no leopard spots!)
    fissure = 0.80 + 0.20 * np.clip(np.abs(m_vein - 0.5) * 4.5, 0.0, 1.0)
    speck2 = rng2.normal(0.0, 0.048, size=(H, W)).astype(np.float32)
    biotite2 = (rng2.random((H, W)) < 0.075).astype(np.float32) * (-0.16)
    quartz2 = (rng2.random((H, W)) < 0.055).astype(np.float32) * 0.11
    moss = np.clip((fbm_2d(H, W, [4, 12, 30], [0.5, 0.3, 0.2], seed=222) - 0.66) * 2.8, 0.0, 1.0) * 0.22

    # Warm Shenzhen natural granite (pale ochre-grey mineral tone harmonizing with light ashlar)
    base_m = np.clip((0.40 + 0.22 * m_low + 0.065 * m_strata + speck2 + biotite2 + quartz2) * fissure, 0.18, 0.78)
    rm = base_m * 1.05 * (1.0 - moss) + 0.14 * moss
    gm = base_m * 1.00 * (1.0 - moss) + 0.22 * moss
    bm = base_m * 0.91 * (1.0 - moss) + 0.10 * moss
    tex["granite_monolith"] = make_image_from_rgba(
        "LHS_Granite_Monolith_Albedo", np.stack([rm, gm, bm, np.ones_like(rm)], axis=-1)
    )

    # 3. Glazed Emerald-Jade Ceramic Roof Tiles (岭南碧绿琉璃瓦)
    # U runs across ribs (barrel tile flutes), V runs down roof slope (overlapping tile courses)
    tile_u = u * 18.0
    flute = 0.5 + 0.5 * np.cos(tile_u * math.pi * 2.0)
    flute_crest = np.power(flute, 0.72)
    course_v = v * 12.0
    course_frac = course_v - np.floor(course_v)
    lap_shadow = np.clip(course_frac / 0.16, 0.52, 1.0)
    glaze_var = fbm_2d(H, W, [5, 14, 36], [0.48, 0.32, 0.20], seed=303)
    tile_idx_u = np.floor(tile_u).astype(np.int32) % 18
    tile_idx_v = np.floor(course_v).astype(np.int32) % 12
    rng3 = np.random.default_rng(309)
    per_tile = rng3.uniform(0.86, 1.14, size=(12, 18)).astype(np.float32)[tile_idx_v, tile_idx_u]

    shade_t = (0.64 + 0.36 * flute_crest) * lap_shadow * per_tile * (0.88 + 0.24 * glaze_var)
    # Authentic Lingnan emerald-jade ceramic glaze (rich deep jade with bright turquoise-emerald crests)
    rt = np.clip(0.025 + 0.055 * shade_t, 0.0, 1.0)
    gt = np.clip(0.140 + 0.255 * shade_t, 0.0, 1.0)
    bt = np.clip(0.095 + 0.165 * shade_t, 0.0, 1.0)
    tex["jade_tile"] = make_image_from_rgba(
        "LHS_JadeTile_Albedo", np.stack([rt, gt, bt, np.ones_like(rt)], axis=-1)
    )

    # 4. Cinnabar-Red Lacquered Wood (朱红大漆立柱，阳光下饱满鲜润)
    grain_r = fbm_2d(H, W, [6, 20, 64], [0.45, 0.35, 0.20], seed=404)
    streak_r = np.sin((u * 22.0 + grain_r * 1.8) * math.pi * 2.0) * 0.5 + 0.5
    t_r = 0.60 * grain_r + 0.40 * streak_r
    rr = np.clip(0.46 + 0.20 * t_r, 0.0, 1.0)
    gr = np.clip(0.044 + 0.032 * t_r, 0.0, 1.0)
    br = np.clip(0.024 + 0.018 * t_r, 0.0, 1.0)
    tex["lacquer_red"] = make_image_from_rgba(
        "LHS_LacquerRed_Albedo", np.stack([rr, gr, br, np.ones_like(rr)], axis=-1)
    )

    # 5. Warm Architectural Oiled Cedar Wood (暖柚木/雪松格栅与美人靠)
    n1 = fbm_2d(H, W, [5, 14, 36, 72], [0.42, 0.30, 0.18, 0.10], seed=505)
    n2 = fbm_2d(H, W, [10, 48, 96], [0.35, 0.40, 0.25], seed=515)
    w_grain = np.sin((v * 24.0 + n1 * 2.4) * math.pi * 2.0) * 0.5 + 0.5
    plank_i = np.floor(v * 8.0).astype(np.int32) % 8
    rng5 = np.random.default_rng(525)
    p_tone = rng5.uniform(0.86, 1.14, size=8).astype(np.float32)[plank_i]
    seam = np.abs(v * 8.0 - np.round(v * 8.0))
    seam_m = np.clip((seam - 0.010) / 0.018, 0.52, 1.0)
    tw = np.clip(0.55 * w_grain + 0.30 * n2 + 0.15 * n1, 0.0, 1.0)
    rw = np.clip((0.36 + 0.30 * tw) * p_tone * seam_m, 0.0, 1.0)
    gw = np.clip((0.18 + 0.19 * tw) * p_tone * seam_m, 0.0, 1.0)
    bw = np.clip((0.065 + 0.085 * tw) * p_tone * seam_m, 0.0, 1.0)
    tex["cedar_wood"] = make_image_from_rgba(
        "LHS_CedarWood_Albedo", np.stack([rw, gw, bw, np.ones_like(rw)], axis=-1)
    )

    # 6. Brushed Architectural Antique Bronze Plaque Texture (拉丝古铜景石铭牌底板)
    br_n = fbm_2d(H, W, [6, 20, 64], [0.4, 0.35, 0.25], seed=606)
    brush_h = fbm_2d(H, W, [3, 96], [0.25, 0.75], seed=616)
    # Decorative double recessed Lingnan meander frame border
    border_u = np.minimum(u, 1.0 - u)
    border_v = np.minimum(v, 1.0 - v)
    b_edge = np.minimum(border_u * 2.5, border_v)
    frame_line1 = ((b_edge > 0.045) & (b_edge < 0.068)).astype(np.float32)
    frame_line2 = ((b_edge > 0.088) & (b_edge < 0.102)).astype(np.float32)
    gold_line = np.clip(frame_line1 + frame_line2 * 0.75, 0.0, 1.0)

    # Warm brushed antique bronze (rich warm bronze-umber sheen rather than flat black)
    patina = 0.76 + 0.28 * (0.50 * br_n + 0.50 * brush_h)
    rb = np.clip(0.24 * patina * (1.0 - gold_line) + 0.76 * gold_line, 0.0, 1.0)
    gb = np.clip(0.165 * patina * (1.0 - gold_line) + 0.56 * gold_line, 0.0, 1.0)
    bb = np.clip(0.095 * patina * (1.0 - gold_line) + 0.22 * gold_line, 0.0, 1.0)
    tex["bronze_plaque"] = make_image_from_rgba(
        "LHS_BronzePlaque_Albedo", np.stack([rb, gb, bb, np.ones_like(rb)], axis=-1)
    )

    return tex


def make_pbr_mat(
    name,
    albedo_img=None,
    base_color=(0.6, 0.6, 0.6, 1.0),
    metallic=0.0,
    roughness=0.5,
    coat_weight=0.0,
    coat_roughness=0.12,
    bump_strength=0.0,
    emission_color=None,
    emission_strength=0.0,
    alpha=1.0,
    uv_scale=(1.0, 1.0),
):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    if albedo_img is not None:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
        ti = nt.nodes.new("ShaderNodeTexImage")
        ti.image = albedo_img
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], ti.inputs["Vector"])
        nt.links.new(ti.outputs["Color"], bsdf.inputs["Base Color"])
        if bump_strength > 0.0:
            bmp = nt.nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = bump_strength
            bmp.inputs["Distance"].default_value = 0.03
            nt.links.new(ti.outputs["Color"], bmp.inputs["Height"])
            nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    else:
        bsdf.inputs["Base Color"].default_value = base_color

    if emission_color is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission_color
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_materials(tex):
    mats = {}
    mats["granite_light"] = make_pbr_mat(
        "LHS_Mat_GraniteLight",
        albedo_img=tex["granite_light"],
        roughness=0.72,
        bump_strength=0.14,
    )
    mats["granite_monolith"] = make_pbr_mat(
        "LHS_Mat_GraniteMonolith",
        albedo_img=tex["granite_monolith"],
        roughness=0.80,
        bump_strength=0.22,
    )
    mats["jade_tile"] = make_pbr_mat(
        "LHS_Mat_JadeTile",
        albedo_img=tex["jade_tile"],
        metallic=0.04,
        roughness=0.18,
        coat_weight=0.85,
        coat_roughness=0.08,
        bump_strength=0.16,
    )
    mats["lacquer_red"] = make_pbr_mat(
        "LHS_Mat_LacquerRed",
        albedo_img=tex["lacquer_red"],
        metallic=0.02,
        roughness=0.28,
        coat_weight=0.52,
        coat_roughness=0.14,
        bump_strength=0.05,
    )
    mats["cedar_wood"] = make_pbr_mat(
        "LHS_Mat_CedarWood",
        albedo_img=tex["cedar_wood"],
        roughness=0.54,
        coat_weight=0.14,
        coat_roughness=0.28,
        bump_strength=0.12,
    )
    mats["slate_metal"] = make_pbr_mat(
        "LHS_Mat_SlateBrownMetal",
        base_color=(0.068, 0.054, 0.048, 1.0),
        metallic=0.42,
        roughness=0.38,
        coat_weight=0.15,
    )
    mats["plaster_white"] = make_pbr_mat(
        "LHS_Mat_LingnanPlaster",
        base_color=(0.82, 0.79, 0.72, 1.0),
        roughness=0.78,
    )
    mats["gold_gilt"] = make_pbr_mat(
        "LHS_Mat_GoldGilt",
        base_color=(0.82, 0.62, 0.20, 1.0),
        metallic=0.92,
        roughness=0.22,
        coat_weight=0.35,
    )
    mats["bronze_plaque"] = make_pbr_mat(
        "LHS_Mat_BronzePlaque",
        albedo_img=tex["bronze_plaque"],
        metallic=0.76,
        roughness=0.34,
        bump_strength=0.08,
    )
    mats["tinted_glass"] = make_pbr_mat(
        "LHS_Mat_TintedGlass",
        base_color=(0.12, 0.16, 0.15, 1.0),
        metallic=0.08,
        roughness=0.08,
        coat_weight=0.80,
        alpha=0.52,
    )
    mats["lantern_glow"] = make_pbr_mat(
        "LHS_Mat_LanternGlow",
        base_color=(0.98, 0.84, 0.56, 1.0),
        roughness=0.35,
        emission_color=(1.00, 0.76, 0.36, 1.0),
        emission_strength=3.6,
    )
    mats["foliage_green"] = make_pbr_mat(
        "LHS_Mat_PlanterFoliage",
        base_color=(0.055, 0.185, 0.055, 1.0),
        roughness=0.72,
    )
    mats["bougainvillea"] = make_pbr_mat(
        "LHS_Mat_Bougainvillea",
        base_color=(0.58, 0.045, 0.24, 1.0),
        roughness=0.62,
    )
    return mats


# ---------------------------------------------------------------------------
# BMesh Geometric Primitives & Box-UV Helpers
# ---------------------------------------------------------------------------

def ensure_uv_layer(bm):
    uv_layer = bm.loops.layers.uv.get("UVMap")
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new("UVMap")
    return uv_layer


def apply_box_uv_faces(faces, uv_layer, scale=0.35):
    for f in faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                loop[uv_layer].uv = (co.x * scale, co.z * scale)


def finish_mesh(bm, name, mat, parent=None, uv_box_scale=0.35, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = ensure_uv_layer(bm)
    if uv_box_scale > 0.0:
        apply_box_uv_faces(bm.faces, uv_layer, scale=uv_box_scale)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth and len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    if parent is not None:
        obj.parent = parent
    return obj


def add_box(bm, center, size, rot_euler=(0.0, 0.0, 0.0), bevel=0.0):
    mat_t = Matrix.Translation(Vector(center))
    mat_r = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    mat_s = Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_t @ mat_r @ mat_s)
    verts = res["verts"]
    if bevel > 0.0:
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            offset_type="OFFSET",
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    return verts


def add_prism_ngon(bm, center_xy, z0, z1, r0, r1, sides=8, phase_rad=math.pi / 8.0, cap_top=True, cap_bot=True):
    cx, cy = center_xy
    bot_v = []
    top_v = []
    for i in range(sides):
        ang = phase_rad + (2.0 * math.pi * i) / sides
        ca, sa = math.cos(ang), math.sin(ang)
        bot_v.append(bm.verts.new((cx + ca * r0, cy + sa * r0, z0)))
        top_v.append(bm.verts.new((cx + ca * r1, cy + sa * r1, z1)))
    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((bot_v[i], bot_v[j], top_v[j], top_v[i]))
    if cap_top:
        bm.faces.new(top_v)
    if cap_bot:
        bm.faces.new(list(reversed(bot_v)))
    return bot_v, top_v


def add_lathe(bm, center_xy, profile_rz, sides=16, phase_rad=0.0, cap_bot=True, cap_top=True):
    """Revolve list of (r, z) tuples around vertical axis at center_xy."""
    cx, cy = center_xy
    rings = []
    for r, z in profile_rz:
        ring = []
        rr = max(r, 1e-4)
        for i in range(sides):
            ang = phase_rad + (2.0 * math.pi * i) / sides
            ring.append(bm.verts.new((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr, z)))
        rings.append(ring)
    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    if cap_bot and len(rings) > 0:
        bm.faces.new(list(reversed(rings[0])))
    if cap_top and len(rings) > 0:
        bm.faces.new(rings[-1])


def add_cylinder_between(bm, p0, p1, r0, r1=None, segments=10, cap_ends=True):
    if r1 is None:
        r1 = r0
    p0 = Vector(p0)
    p1 = Vector(p1)
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis / length
    up = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.95 else Vector((1.0, 0.0, 0.0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    v0 = []
    v1 = []
    for i in range(segments):
        ang = (2.0 * math.pi * i) / segments
        ca, sa = math.cos(ang), math.sin(ang)
        off = x_dir * ca + y_dir * sa
        v0.append(bm.verts.new(p0 + off * r0))
        v1.append(bm.verts.new(p1 + off * r1))
    for i in range(segments):
        j = (i + 1) % segments
        bm.faces.new((v0[i], v0[j], v1[j], v1[i]))
    if cap_ends:
        bm.faces.new(list(reversed(v0)))
        bm.faces.new(v1)


def add_beam_between(bm, p0, p1, width, height, up_hint=Vector((0.0, 0.0, 1.0))):
    """Add an oriented rectangular beam connecting p0 to p1."""
    p0 = Vector(p0)
    p1 = Vector(p1)
    d = p1 - p0
    L = d.length
    if L < 1e-5:
        return
    x_dir = d / L
    if abs(x_dir.dot(up_hint)) > 0.98:
        up_hint = Vector((1.0, 0.0, 0.0))
    y_dir = up_hint.cross(x_dir).normalized()
    z_dir = x_dir.cross(y_dir).normalized()
    hw, hh = width * 0.5, height * 0.5
    corners_local = [
        (-hw, -hh),
        (hw, -hh),
        (hw, hh),
        (-hw, hh),
    ]
    r0 = [bm.verts.new(p0 + y_dir * cy + z_dir * cz) for cy, cz in corners_local]
    r1 = [bm.verts.new(p1 + y_dir * cy + z_dir * cz) for cy, cz in corners_local]
    for i in range(4):
        j = (i + 1) % 4
        bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    bm.faces.new(list(reversed(r0)))
    bm.faces.new(r1)


def add_curved_loft(bm, section_rings, uv_layer=None, u_scale=1.0, v_scale=1.0, closed_profile=True):
    """Loft a list of vertex coordinate rings [[Vector,...], ...] into quad faces with clean UVs."""
    n_rings = len(section_rings)
    if n_rings < 2:
        return
    m = len(section_rings[0])
    v_rings = [[bm.verts.new(pt) for pt in ring] for ring in section_rings]
    n_seg = m if closed_profile else (m - 1)
    for k in range(n_rings - 1):
        v0 = (k / float(n_rings - 1)) * v_scale
        v1 = ((k + 1) / float(n_rings - 1)) * v_scale
        for i in range(n_seg):
            j = (i + 1) % m
            u0 = (i / float(n_seg)) * u_scale
            u1 = ((i + 1) / float(n_seg)) * u_scale
            try:
                f = bm.faces.new((v_rings[k][i], v_rings[k][j], v_rings[k + 1][j], v_rings[k + 1][i]))
                if uv_layer is not None:
                    uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
                    for loop, uv in zip(f.loops, uvs):
                        loop[uv_layer].uv = uv
            except ValueError:
                pass


def export_glb(filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=80,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.2f} MB)")
    return sz_mb


def parse_args(default_out):
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)
