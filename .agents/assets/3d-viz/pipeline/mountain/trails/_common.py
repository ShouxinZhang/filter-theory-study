#!/usr/bin/env python3
"""Shared atlas textures, material, geometry builders, and GLB exporter for mountain/trails."""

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
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/local/share/fonts/simsun.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
]

# Unified 1024x1024 PBR Atlas Tile UV bounds (u0, v0, u1, v1) with generous bleed margin
ATLAS_TILES = {
    "granite_light": (0.02, 0.52, 0.48, 0.98),  # Light Lingnan bush-hammered granite
    "cedar_wood":    (0.52, 0.52, 0.98, 0.98),  # Warm red-cedar / wood-grain stainless
    "bronze_dark":   (0.02, 0.02, 0.48, 0.48),  # Aged dark Lingnan bronze / cast iron
    "lantern_glass": (0.52, 0.27, 0.73, 0.48),  # Warm glowing frosted opal glass
    "granite_dark":  (0.77, 0.27, 0.98, 0.48),  # Architectural concrete pier / dark granite base
    "brass_gold":    (0.52, 0.02, 0.98, 0.23),  # Burnished antique gold-brass inlays & lettering
}


# ---------------------------------------------------------------------------
# Scene Cleanup & Procedural 1024x1024 Unified PBR Texture Atlas (NumPy)
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def make_image_from_rgba(name, rgba_float, colorspace="sRGB"):
    h, w, _ = rgba_float.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    flat = np.clip(rgba_float, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.update()
    img.pack()
    if colorspace != "sRGB":
        try:
            img.colorspace_settings.name = colorspace
        except Exception:
            pass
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


def height_to_normal_rgba(height_map, strength=2.2):
    """Convert a 2D [0..1] height map to tangent-space normal RGBA [0..1]."""
    dx = np.roll(height_map, -1, axis=1) - np.roll(height_map, 1, axis=1)
    dy = np.roll(height_map, -1, axis=0) - np.roll(height_map, 1, axis=0)
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(height_map)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nx = nx * inv_len * 0.5 + 0.5
    ny = ny * inv_len * 0.5 + 0.5
    nz = nz * inv_len * 0.5 + 0.5
    return np.stack([nx, ny, nz, np.ones_like(nz)], axis=-1)


def generate_atlas_textures():
    """
    Generate a single crisp 1024x1024 PBR Atlas shared across all 4 trail props:
      - BaseColor (sRGB)
      - Roughness (Non-Color)
      - Metallic  (Non-Color)
      - Normal    (Non-Color)
      - Emissive  (sRGB; non-zero ONLY in lantern_glass quadrant!)
    """
    S = 1024
    half = S // 2
    q = S // 4

    albedo = np.zeros((S, S, 4), dtype=np.float32)
    albedo[:, :, 3] = 1.0
    rough = np.full((S, S), 0.75, dtype=np.float32)
    metal = np.zeros((S, S), dtype=np.float32)
    height = np.full((S, S), 0.5, dtype=np.float32)
    emissive = np.zeros((S, S, 4), dtype=np.float32)
    emissive[:, :, 3] = 1.0

    # Helper to fill a pixel rectangle [y0:y1, x0:x1] (note: Blender V=0 is bottom row y=0)
    # ------------------------------------------------------------------
    # 1. Light Lingnan Bush-Hammered Granite [y: 512..1024, x: 0..512]
    # ------------------------------------------------------------------
    rng = np.random.default_rng(401)
    g_fbm = fbm_2d(half, half, [6, 18, 48, 120], [0.30, 0.28, 0.24, 0.18], seed=401)
    speck = rng.normal(0.0, 0.058, size=(half, half)).astype(np.float32)
    biotite = (rng.random((half, half)) < 0.105).astype(np.float32) * (-0.24)
    quartz = (rng.random((half, half)) < 0.075).astype(np.float32) * 0.13
    chisel = rng.uniform(-0.045, 0.045, size=(half, half)).astype(np.float32)

    val_g = np.clip(0.58 + 0.16 * (g_fbm - 0.5) + speck + biotite + quartz, 0.22, 0.86)
    albedo[half:S, 0:half, 0] = np.clip(val_g * 1.04, 0.0, 1.0)
    albedo[half:S, 0:half, 1] = np.clip(val_g * 1.00, 0.0, 1.0)
    albedo[half:S, 0:half, 2] = np.clip(val_g * 0.93, 0.0, 1.0)
    rough[half:S, 0:half] = np.clip(0.84 - 0.12 * quartz + 0.08 * g_fbm, 0.68, 0.95)
    metal[half:S, 0:half] = 0.0
    height[half:S, 0:half] = np.clip(0.5 + 0.28 * (g_fbm - 0.5) + chisel + 0.18 * biotite, 0.0, 1.0)

    # ------------------------------------------------------------------
    # 2. Warm Red-Cedar / Teak Timber & Wood-Grain Metal [y: 512..1024, x: 512..1024]
    # ------------------------------------------------------------------
    yy, xx = np.mgrid[0:half, 0:half].astype(np.float32)
    uu = xx / float(half)
    vv = yy / float(half)
    w_warp = fbm_2d(half, half, [3, 8, 22], [0.55, 0.30, 0.15], seed=402)
    w_fine = fbm_2d(half, half, [10, 40, 110], [0.40, 0.35, 0.25], seed=403)
    # Longitudinal cedar wood fibers along U (horizontal) with warm cathedral bands
    rings = np.sin((vv * 22.0 + w_warp * 3.8 + np.sin(uu * math.pi * 2.0) * 0.5) * math.pi * 2.0)
    grain = 0.5 + 0.5 * rings
    grain = np.power(grain, 0.72)
    fibers = np.sin((vv * 96.0 + w_fine * 5.0) * math.pi * 2.0) * 0.5 + 0.5
    tone_w = 0.58 * grain + 0.27 * fibers + 0.15 * w_fine

    # Warm Shenzhen park oiled red-cedar / walnut teak
    albedo[half:S, half:S, 0] = np.clip(0.24 + 0.34 * tone_w, 0.0, 1.0)
    albedo[half:S, half:S, 1] = np.clip(0.11 + 0.19 * tone_w, 0.0, 1.0)
    albedo[half:S, half:S, 2] = np.clip(0.055 + 0.095 * tone_w, 0.0, 1.0)
    rough[half:S, half:S] = np.clip(0.46 + 0.16 * (1.0 - tone_w), 0.38, 0.68)
    metal[half:S, half:S] = 0.06
    height[half:S, half:S] = np.clip(0.45 + 0.20 * grain + 0.15 * fibers, 0.0, 1.0)

    # ------------------------------------------------------------------
    # 3. Aged Dark Lingnan Cast Bronze [y: 0..512, x: 0..512]
    # ------------------------------------------------------------------
    b_fbm = fbm_2d(half, half, [6, 16, 48], [0.45, 0.35, 0.20], seed=404)
    b_brush = fbm_2d(half, half, [4, 36, 128], [0.25, 0.45, 0.30], seed=405)
    b_val = 0.55 + 0.45 * (0.6 * b_fbm + 0.4 * b_brush)
    albedo[0:half, 0:half, 0] = np.clip(0.16 * b_val + 0.03, 0.0, 1.0)
    albedo[0:half, 0:half, 1] = np.clip(0.125 * b_val + 0.025, 0.0, 1.0)
    albedo[0:half, 0:half, 2] = np.clip(0.095 * b_val + 0.02, 0.0, 1.0)
    rough[0:half, 0:half] = np.clip(0.30 + 0.16 * b_fbm, 0.24, 0.50)
    metal[0:half, 0:half] = 0.86
    height[0:half, 0:half] = np.clip(0.5 + 0.10 * (b_brush - 0.5), 0.0, 1.0)

    # ------------------------------------------------------------------
    # 4. Warm Glowing Frosted Opal Glass [y: 256..512, x: 512..768]
    # ------------------------------------------------------------------
    yg, xg = np.mgrid[0:q, 0:q].astype(np.float32)
    ug = (xg / float(q) - 0.5) * 2.0
    vg = (yg / float(q) - 0.5) * 2.0
    radial = np.clip(1.0 - 0.42 * (ug * ug * 0.65 + vg * vg * 0.85), 0.42, 1.0)
    frost = fbm_2d(q, q, [12, 36, 84], [0.4, 0.35, 0.25], seed=406)

    albedo[q:half, half:half + q, 0] = np.clip(0.99 * (0.94 + 0.06 * frost), 0.0, 1.0)
    albedo[q:half, half:half + q, 1] = np.clip(0.90 * (0.92 + 0.08 * frost), 0.0, 1.0)
    albedo[q:half, half:half + q, 2] = np.clip(0.68 * (0.90 + 0.10 * frost), 0.0, 1.0)
    rough[q:half, half:half + q] = 0.24
    metal[q:half, half:half + q] = 0.0
    height[q:half, half:half + q] = 0.5 + 0.08 * (frost - 0.5)

    # Warm amber-gold emissive glow ONLY inside the frosted glass quadrant
    glow = radial * (0.88 + 0.12 * frost)
    emissive[q:half, half:half + q, 0] = np.clip(1.00 * glow, 0.0, 1.0)
    emissive[q:half, half:half + q, 1] = np.clip(0.70 * glow, 0.0, 1.0)
    emissive[q:half, half:half + q, 2] = np.clip(0.24 * glow, 0.0, 1.0)

    # ------------------------------------------------------------------
    # 5. Dark Bush-Hammered Granite / Architectural Concrete Pier [y: 256..512, x: 768..1024]
    # ------------------------------------------------------------------
    rng5 = np.random.default_rng(407)
    c_fbm = fbm_2d(q, q, [6, 18, 52], [0.40, 0.35, 0.25], seed=407)
    c_speck = rng5.normal(0.0, 0.042, size=(q, q)).astype(np.float32)
    c_val = np.clip(0.38 + 0.12 * (c_fbm - 0.5) + c_speck, 0.18, 0.58)
    albedo[q:half, half + q:S, 0] = np.clip(c_val * 1.01, 0.0, 1.0)
    albedo[q:half, half + q:S, 1] = np.clip(c_val * 1.00, 0.0, 1.0)
    albedo[q:half, half + q:S, 2] = np.clip(c_val * 0.97, 0.0, 1.0)
    rough[q:half, half + q:S] = np.clip(0.87 + 0.08 * (c_fbm - 0.5), 0.78, 0.96)
    metal[q:half, half + q:S] = 0.0
    height[q:half, half + q:S] = np.clip(0.5 + 0.22 * (c_fbm - 0.5) + c_speck, 0.0, 1.0)

    # ------------------------------------------------------------------
    # 6. Burnished Antique Gold-Brass [y: 0..256, x: 512..1024]
    # ------------------------------------------------------------------
    au_fbm = fbm_2d(q, half, [8, 24, 64], [0.45, 0.35, 0.20], seed=408)
    au_val = 0.88 + 0.16 * (au_fbm - 0.5)
    albedo[0:q, half:S, 0] = np.clip(0.86 * au_val, 0.0, 1.0)
    albedo[0:q, half:S, 1] = np.clip(0.68 * au_val, 0.0, 1.0)
    albedo[0:q, half:S, 2] = np.clip(0.30 * au_val, 0.0, 1.0)
    rough[0:q, half:S] = np.clip(0.28 + 0.10 * au_fbm, 0.22, 0.42)
    metal[0:q, half:S] = 0.92
    height[0:q, half:S] = np.clip(0.5 + 0.06 * (au_fbm - 0.5), 0.0, 1.0)

    # Pack images (ORM packs R=1.0, G=Roughness, B=Metallic cleanly for both Cycles & glTF 2.0!)
    tex = {}
    tex["albedo"] = make_image_from_rgba("LHS_TrailAtlas_Albedo", albedo, "sRGB")
    orm = np.stack([np.ones_like(rough), rough, metal, np.ones_like(rough)], axis=-1)
    tex["orm"] = make_image_from_rgba("LHS_TrailAtlas_ORM", orm, "Non-Color")
    tex["normal"] = make_image_from_rgba(
        "LHS_TrailAtlas_Normal", height_to_normal_rgba(height, strength=2.4), "Non-Color"
    )
    tex["emissive"] = make_image_from_rgba("LHS_TrailAtlas_Emissive", emissive, "sRGB")
    return tex


def build_unified_atlas_material(tex):
    """Single Principled BSDF material for ALL 4 trail props (1 Draw Call per prop InstancedMesh!)."""
    mat = bpy.data.materials.new("LHS_TrailProps_Atlas_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")

    # Base Color
    n_col = nt.nodes.new("ShaderNodeTexImage")
    n_col.image = tex["albedo"]
    nt.links.new(tc.outputs["UV"], n_col.inputs["Vector"])
    nt.links.new(n_col.outputs["Color"], bsdf.inputs["Base Color"])

    # Packed ORM (R=AO/1.0, G=Roughness, B=Metallic) — single image node so glTF exports 1 clean ORM texture!
    n_orm = nt.nodes.new("ShaderNodeTexImage")
    n_orm.image = tex["orm"]
    nt.links.new(tc.outputs["UV"], n_orm.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(n_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    # Normal Map
    n_nrm_tex = nt.nodes.new("ShaderNodeTexImage")
    n_nrm_tex.image = tex["normal"]
    nt.links.new(tc.outputs["UV"], n_nrm_tex.inputs["Vector"])
    n_nrm = nt.nodes.new("ShaderNodeNormalMap")
    n_nrm.inputs["Strength"].default_value = 0.65
    nt.links.new(n_nrm_tex.outputs["Color"], n_nrm.inputs["Color"])
    nt.links.new(n_nrm.outputs["Normal"], bsdf.inputs["Normal"])

    # Emissive (non-zero ONLY in lantern frosted-glass quadrant!)
    n_emi = nt.nodes.new("ShaderNodeTexImage")
    n_emi.image = tex["emissive"]
    nt.links.new(tc.outputs["UV"], n_emi.inputs["Vector"])
    nt.links.new(n_emi.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 4.6

    return mat


# ---------------------------------------------------------------------------
# BMesh Architectural Geometry Primitives with Per-Tile UV Projection
# ---------------------------------------------------------------------------

def assign_tile_box_uv(faces, uv_layer, tile_key, tile_span=0.95):
    """
    Project box-mapped UVs strictly inside ATLAS_TILES[tile_key] without ever
    crossing tile boundaries (zero mipmap bleed!).
    """
    u0, v0, u1, v1 = ATLAS_TILES[tile_key]
    du = u1 - u0
    dv = v1 - v0

    # Gather local bbox of these faces so UVs normalize cleanly within the tile
    xs, ys, zs = [], [], []
    for f in faces:
        for loop in f.loops:
            co = loop.vert.co
            xs.append(co.x)
            ys.append(co.y)
            zs.append(co.z)
    if not xs:
        return
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    rx = max(max_x - min_x, 1e-4)
    ry = max(max_y - min_y, 1e-4)
    rz = max(max_z - min_z, 1e-4)

    for f in faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                lu = (co.x - min_x) / rx
                lv = (co.y - min_y) / ry
            elif ax >= ay:
                lu = (co.y - min_y) / ry
                lv = (co.z - min_z) / rz
            else:
                lu = (co.x - min_x) / rx
                lv = (co.z - min_z) / rz
            lu = min(max(lu * tile_span + (1.0 - tile_span) * 0.5, 0.0), 1.0)
            lv = min(max(lv * tile_span + (1.0 - tile_span) * 0.5, 0.0), 1.0)
            loop[uv_layer].uv = (u0 + lu * du, v0 + lv * dv)


def add_box(bm, uv_layer, center, size, tile_key, rot_euler=(0.0, 0.0, 0.0), bevel=0.0, segments=1):
    mat = (
        Matrix.Translation(Vector(center))
        @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    )
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    vset = set(verts)
    edges = [e for e in bm.edges if e.verts[0] in vset and e.verts[1] in vset]
    if bevel > 0.0 and edges:
        b_ret = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        vset.update(b_ret["verts"])
    faces = [f for f in bm.faces if all(v in vset for v in f.verts)]
    for f in faces:
        f.smooth = False
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    assign_tile_box_uv(faces, uv_layer, tile_key)
    return faces


def add_tapered_prism(bm, uv_layer, z0, z1, r0, r1, sides, tile_key, rot_z=0.0, xy=(0.0, 0.0), smooth=False):
    """Create a closed tapered N-gon prism / cylinder between z0 and z1."""
    cx, cy = xy
    bot_v = []
    top_v = []
    for i in range(sides):
        ang = rot_z + (2.0 * math.pi * i) / sides
        ca, sa = math.cos(ang), math.sin(ang)
        bot_v.append(bm.verts.new((cx + r0 * ca, cy + r0 * sa, z0)))
        top_v.append(bm.verts.new((cx + r1 * ca, cy + r1 * sa, z1)))

    faces = []
    for i in range(sides):
        j = (i + 1) % sides
        f = bm.faces.new((bot_v[i], bot_v[j], top_v[j], top_v[i]))
        f.smooth = smooth
        faces.append(f)
    f_bot = bm.faces.new(list(reversed(bot_v)))
    f_bot.smooth = False
    f_top = bm.faces.new(top_v)
    f_top.smooth = False
    faces.extend([f_bot, f_top])
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    assign_tile_box_uv(faces, uv_layer, tile_key)
    return faces


def add_chamfered_rect_prism(bm, uv_layer, z0, z1, wx0, wy0, wx1, wy1, ch0, ch1, tile_key, xy=(0.0, 0.0)):
    """Create a closed 8-corner chamfered rectangular prism tapering from (wx0,wy0) to (wx1,wy1)."""
    cx, cy = xy

    def ring_pts(wx, wy, ch):
        hx, hy = wx * 0.5, wy * 0.5
        c = min(ch, hx * 0.45, hy * 0.45)
        return [
            (cx + hx - c, cy - hy),
            (cx + hx,     cy - hy + c),
            (cx + hx,     cy + hy - c),
            (cx + hx - c, cy + hy),
            (cx - hx + c, cy + hy),
            (cx - hx,     cy + hy - c),
            (cx - hx,     cy - hy + c),
            (cx - hx + c, cy - hy),
        ]

    p0 = ring_pts(wx0, wy0, ch0)
    p1 = ring_pts(wx1, wy1, ch1)
    bv = [bm.verts.new((x, y, z0)) for (x, y) in p0]
    tv = [bm.verts.new((x, y, z1)) for (x, y) in p1]
    faces = []
    n = len(bv)
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((bv[i], bv[j], tv[j], tv[i]))
        f.smooth = False
        faces.append(f)
    fb = bm.faces.new(list(reversed(bv)))
    ft = bm.faces.new(tv)
    fb.smooth = False
    ft.smooth = False
    faces.extend([fb, ft])
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    assign_tile_box_uv(faces, uv_layer, tile_key)
    return faces


def add_tube_segment(bm, uv_layer, p0, p1, radius, tile_key, sides=10, smooth=True):
    """Create a cylinder tube from 3D point p0 to p1."""
    v0 = Vector(p0)
    v1 = Vector(p1)
    axis = v1 - v0
    length = axis.length
    if length < 1e-5:
        return []
    z_dir = axis.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    bv, tv = [], []
    for i in range(sides):
        ang = (2.0 * math.pi * i) / sides
        radial = (x_dir * math.cos(ang) + y_dir * math.sin(ang)) * radius
        bv.append(bm.verts.new(v0 + radial))
        tv.append(bm.verts.new(v1 + radial))

    faces = []
    for i in range(sides):
        j = (i + 1) % sides
        f = bm.faces.new((bv[i], bv[j], tv[j], tv[i]))
        f.smooth = smooth
        faces.append(f)
    faces.append(bm.faces.new(list(reversed(bv))))
    faces.append(bm.faces.new(tv))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    assign_tile_box_uv(faces, uv_layer, tile_key)
    return faces


def add_3d_text_into_bmesh(bm, uv_layer, text_str, size_m, extrude_m, center_xyz, tile_key, rot_euler=(math.pi * 0.5, 0.0, 0.0)):
    """Convert crisp Blender CJK/Latin FONT curve to triangles and merge directly into bm."""
    font_path = next((p for p in CJK_FONT_CANDIDATES if os.path.exists(p)), None)
    try:
        curve = bpy.data.curves.new(name="TempTxtCurve", type="FONT")
        curve.body = text_str
        curve.size = size_m
        curve.extrude = extrude_m
        curve.resolution_u = 2
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        if font_path:
            curve.font = bpy.data.fonts.load(font_path, check_existing=True)
        txt_obj = bpy.data.objects.new("TempTxtObj", curve)
        bpy.context.scene.collection.objects.link(txt_obj)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = txt_obj.evaluated_get(depsgraph)
        mesh_data = bpy.data.meshes.new_from_object(eval_obj)

        tmp_bm = bmesh.new()
        tmp_bm.from_mesh(mesh_data)
        mat = Matrix.Translation(Vector(center_xyz)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(tmp_bm, matrix=mat, verts=tmp_bm.verts)

        # Copy vertices & faces into target bm
        v_map = {}
        new_faces = []
        for v in tmp_bm.verts:
            v_map[v.index] = bm.verts.new(v.co)
        for f in tmp_bm.faces:
            try:
                nf = bm.faces.new([v_map[v.index] for v in f.verts])
                nf.smooth = False
                new_faces.append(nf)
            except ValueError:
                pass
        bmesh.ops.recalc_face_normals(bm, faces=new_faces)
        assign_tile_box_uv(new_faces, uv_layer, tile_key)

        tmp_bm.free()
        bpy.data.objects.remove(txt_obj, do_unlink=True)
        bpy.data.curves.remove(curve, do_unlink=True)
        bpy.data.meshes.remove(mesh_data, do_unlink=True)
    except Exception as exc:
        print(f"[WARN] Text merge skipped for '{text_str}': {exc}")


def finalize_prop_mesh(bm, name, atlas_mat):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(atlas_mat)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def export_glb(filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=84,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.3f} MB)")
    return sz_mb


def parse_args(default_out):
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)
