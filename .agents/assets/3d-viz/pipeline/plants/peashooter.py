#!/usr/bin/env python3
"""
peashooter.py — 植物大战僵尸豌豆射手 (Peashooter) 高精有机 3D 建模、骨骼动画与 Cycles AgX 棚拍脚本
风格: 经典圆润 Q 弹高清重制风（类似《花园战争》细腻光影与叶脉，色彩明快）

产出:
  - outputs/web/assets/plants/peashooter.glb    (标准 glTF 2.0 Y-up, 含 6 骨蒙皮与 Idle/Shoot/LookAround 3 段动画)
  - pipeline/blend/peashooter.blend             (可直接在 Blender GUI 手调精修)
  - outputs/renders/plants/peashooter_showcase.png (传 --render 时渲染 1600x900 Cycles OPTIX AgX 棚拍预览)

运行方式:
  /home/wudizhe001/.local/opt/blender-5.3.0-linux-x64/blender --background --python pipeline/plants/peashooter.py -- --render
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

TASK_DIR = Path(
    "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/"
    "2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"
)
DEFAULT_GLB_OUT = TASK_DIR / "outputs/web/assets/plants/peashooter.glb"
DEFAULT_BLEND_OUT = TASK_DIR / "pipeline/blend/peashooter.blend"
DEFAULT_RENDER_OUT = TASK_DIR / "outputs/renders/plants/peashooter_showcase.png"


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build PvZ Peashooter rigged GLB + .blend + showcase render")
    parser.add_argument("--out", default=str(DEFAULT_GLB_OUT), help="Output GLB path")
    parser.add_argument("--blend", default=str(DEFAULT_BLEND_OUT), help="Output .blend path")
    parser.add_argument("--render", action="store_true", help="Also render Cycles OPTIX AgX showcase PNG")
    parser.add_argument("--render-out", default=str(DEFAULT_RENDER_OUT), help="Showcase PNG path")
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_smooth(obj):
    if obj.type != "MESH":
        return
    for poly in obj.data.polygons:
        poly.use_smooth = True


# ============================================================================
# 1. 程序化烘焙高精 PBR 植物与材质系统（Cycles + glTF 2.0 通用）
# ============================================================================

def make_organic_leaf_image(name: str, base_rgb, mid_rgb, tip_rgb, size=512, vein_strength=0.14):
    """生成带渐变、细腻中脉、侧脉与微斑点的植物有机漫反射贴图（打包进 GLB/blend）"""
    img = bpy.data.images.new(name=name, width=size, height=size, alpha=False)
    pixels = [0.0] * (size * size * 4)

    def hash2(ix, iy):
        n = (ix * 374761393 + iy * 668265263) ^ (ix * iy * 1274126177)
        n = (n ^ (n >> 13)) * 1274126177
        return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0

    def vnoise(x, y):
        ix, iy = int(math.floor(x)), int(math.floor(y))
        fx, fy = x - ix, y - iy
        ux, uy = fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy)
        a = hash2(ix, iy)
        b = hash2(ix + 1, iy)
        c = hash2(ix, iy + 1)
        d = hash2(ix + 1, iy + 1)
        return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy

    for y in range(size):
        v = y / (size - 1)  # 0 = base, 1 = tip
        for x in range(size):
            u = x / (size - 1)  # 0.5 = center midrib
            # Base -> Mid -> Tip rich botanical gradient
            if v < 0.55:
                t = v / 0.55
                r = base_rgb[0] + (mid_rgb[0] - base_rgb[0]) * t
                g = base_rgb[1] + (mid_rgb[1] - base_rgb[1]) * t
                b = base_rgb[2] + (mid_rgb[2] - base_rgb[2]) * t
            else:
                t = (v - 0.55) / 0.45
                r = mid_rgb[0] + (tip_rgb[0] - mid_rgb[0]) * t
                g = mid_rgb[1] + (tip_rgb[1] - mid_rgb[1]) * t
                b = mid_rgb[2] + (tip_rgb[2] - mid_rgb[2]) * t

            # Central midrib + chevron side veins
            dist_center = abs(u - 0.5)
            midrib = math.exp(-((dist_center / 0.028) ** 2)) * (1.0 - 0.55 * v)
            chevron_phase = (v * 14.0 - dist_center * 10.0) * math.pi
            side_vein = (max(0.0, math.cos(chevron_phase)) ** 8) * math.exp(-dist_center * 3.2) * (1.0 - 0.4 * v)

            # Soft organic cellular mottle
            n1 = vnoise(u * 14.0, v * 14.0) - 0.5
            n2 = vnoise(u * 38.0 + 7.1, v * 38.0 + 3.4) - 0.5
            mottle = (n1 * 0.065 + n2 * 0.032)

            highlight = (midrib * 0.85 + side_vein * 0.42) * vein_strength
            r = min(1.0, max(0.0, r + highlight * 0.95 + mottle * 0.7))
            g = min(1.0, max(0.0, g + highlight * 1.15 + mottle * 1.0))
            b = min(1.0, max(0.0, b + highlight * 0.35 + mottle * 0.4))

            idx = (y * size + x) * 4
            pixels[idx] = r
            pixels[idx + 1] = g
            pixels[idx + 2] = b
            pixels[idx + 3] = 1.0

    img.pixels.foreach_set(pixels)
    img.pack()
    return img


def make_plant_material(name: str, img, roughness=0.34, sss_weight=0.22, coat=0.14):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img

    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Specular IOR Level"].default_value = 0.52
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = sss_weight
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.035
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.18

    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_solid_material(name: str, rgba, roughness=0.2, coat=0.0, emission=None):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = 0.05
    if emission is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = emission
        bsdf.inputs["Emission Strength"].default_value = 1.6
    return mat


def build_materials():
    # Vibrant sunlit PvZ Garden Warfare palette
    img_head = make_organic_leaf_image(
        "PVZ_Head_Tex",
        base_rgb=(0.14, 0.48, 0.06),
        mid_rgb=(0.28, 0.72, 0.10),
        tip_rgb=(0.45, 0.84, 0.16),
        size=512,
        vein_strength=0.06,
    )
    img_leaf = make_organic_leaf_image(
        "PVZ_Leaf_Tex",
        base_rgb=(0.07, 0.30, 0.04),
        mid_rgb=(0.16, 0.56, 0.07),
        tip_rgb=(0.34, 0.76, 0.12),
        size=512,
        vein_strength=0.22,
    )
    img_stem = make_organic_leaf_image(
        "PVZ_Stem_Tex",
        base_rgb=(0.10, 0.36, 0.05),
        mid_rgb=(0.22, 0.62, 0.09),
        tip_rgb=(0.30, 0.72, 0.12),
        size=256,
        vein_strength=0.10,
    )
    img_pea = make_organic_leaf_image(
        "PVZ_Pea_Tex",
        base_rgb=(0.24, 0.74, 0.10),
        mid_rgb=(0.38, 0.88, 0.16),
        tip_rgb=(0.56, 0.96, 0.28),
        size=256,
        vein_strength=0.04,
    )

    return {
        "head": make_plant_material("PVZ_Mat_Head", img_head, roughness=0.38, sss_weight=0.30, coat=0.08),
        "throat": make_solid_material("PVZ_Mat_Throat", (0.012, 0.038, 0.010, 1.0), roughness=0.94, coat=0.0),
        "leaf": make_plant_material("PVZ_Mat_Leaf", img_leaf, roughness=0.40, sss_weight=0.32, coat=0.08),
        "stem": make_plant_material("PVZ_Mat_Stem", img_stem, roughness=0.42, sss_weight=0.24, coat=0.06),
        "eye_black": make_solid_material("PVZ_Mat_EyeBlack", (0.008, 0.010, 0.012, 1.0), roughness=0.05, coat=1.0),
        "eye_highlight": make_solid_material(
            "PVZ_Mat_EyeHighlight", (1.0, 1.0, 1.0, 1.0), roughness=0.04, coat=0.4, emission=(1.0, 1.0, 1.0, 1.0)
        ),
        "pea": make_plant_material("PVZ_Mat_Pea", img_pea, roughness=0.26, sss_weight=0.32, coat=0.16),
    }


# ============================================================================
# 2. 核心有机几何建模
# ============================================================================

HEAD_CENTER_Z = 0.88
HEAD_CENTER_X = 0.00


def build_head_and_snout(mats):
    """
    单一连续放样有机头部 + 外翻喇叭嘴 + 厚卷唇边 + 深暗内凹炮膛
    正面朝向 +X，无任何拼缝！
    """
    # Profile samples: (x_local, radius, z_offset, oval_y_scale, oval_z_scale, mat_slot)
    # From rear crown (-0.33) -> plump cranium -> gentle bridge -> flared trumpet -> rolled lip -> deep inner throat
    profile = [
        # Back of cranium (closed at back pole)
        (-0.335, 0.018, 0.025, 1.00, 1.00, 0),
        (-0.322, 0.088, 0.028, 1.00, 1.00, 0),
        (-0.285, 0.175, 0.032, 1.00, 1.02, 0),
        (-0.220, 0.246, 0.030, 1.02, 1.04, 0),
        (-0.130, 0.288, 0.022, 1.04, 1.05, 0),
        (-0.025, 0.296, 0.010, 1.04, 1.03, 0),
        (0.075, 0.268, 0.000, 1.02, 1.00, 0),
        (0.155, 0.212, -0.006, 1.00, 0.98, 0),
        # Smooth organic transition into snout neck
        (0.215, 0.152, -0.008, 0.98, 0.98, 0),
        (0.275, 0.138, -0.006, 0.98, 0.99, 0),
        (0.335, 0.156, -0.003, 1.00, 1.00, 0),
        # Flared trumpet mouth + plump rolled outer lip
        (0.395, 0.198, 0.000, 1.00, 1.01, 0),
        (0.442, 0.232, 0.000, 1.00, 1.01, 0),
        (0.468, 0.234, 0.000, 1.00, 1.01, 0),  # outer lip peak
        (0.478, 0.212, 0.000, 1.00, 1.01, 0),  # front lip apex
        (0.465, 0.178, 0.000, 1.00, 1.00, 0),  # inner lip roll
        (0.435, 0.156, 0.000, 1.00, 1.00, 1),  # throat rim transition
        # Deep dark inner throat barrel
        (0.365, 0.138, -0.002, 1.00, 1.00, 1),
        (0.255, 0.120, -0.004, 1.00, 1.00, 1),
        (0.145, 0.095, -0.004, 1.00, 1.00, 1),
        (0.105, 0.018, -0.004, 1.00, 1.00, 1),  # throat back cap
    ]

    n_seg = 40
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rings = []
    for r_idx, (xl, rad, zoff, sy, sz, _mslot) in enumerate(profile):
        ring = []
        for s in range(n_seg):
            ang = 2.0 * math.pi * s / n_seg
            cy = math.cos(ang)
            cz = math.sin(ang)
            # Subtle organic cheek fullness & brow lift on main head region
            cheek_boost = 0.0
            if -0.18 < xl < 0.16:
                t_head = math.cos((xl + 0.01) / 0.18 * math.pi * 0.5)
                cheek_boost = 0.012 * max(0.0, t_head) * (1.0 - abs(cz)) * (1.0 if cz < 0.25 else 0.4)
            vy = (rad + cheek_boost) * sy * cy
            vz = HEAD_CENTER_Z + zoff + rad * sz * cz
            vx = HEAD_CENTER_X + xl
            v = bm.verts.new((vx, vy, vz))
            ring.append(v)
        rings.append(ring)

    # Back cap & inner throat cap
    bm.faces.new(list(reversed(rings[0]))).material_index = 0
    bm.faces.new(rings[-1]).material_index = 1

    # Connect rings with clean quads + UVs
    n_rings = len(rings)
    for i in range(n_rings - 1):
        mat_idx = profile[i + 1][5]
        v0_uv = i / (n_rings - 1)
        v1_uv = (i + 1) / (n_rings - 1)
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            f = bm.faces.new((rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]))
            f.material_index = mat_idx
            u0 = s / n_seg
            u1 = (s + 1) / n_seg
            uvs = [(u0, v0_uv), (u1, v0_uv), (u1, v1_uv), (u0, v1_uv)]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("PVZ_Pea_Head_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("PVZ_Pea_Head", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mats["head"])
    obj.data.materials.append(mats["throat"])
    set_smooth(obj)

    # Apply Subdivision level 1 for silky-smooth organic silhouette
    mod = obj.modifiers.new("Subsurf", "SUBSURF")
    mod.levels = 1
    mod.render_levels = 1
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return obj


def build_sculpted_leaf(name: str, length: float, max_width: float, thickness: float,
                        arch_height: float, tip_curl: float, mat, u_segs=18, v_segs=8):
    """
    构造带中央隆起主脉、V 形舒展叶面与圆润边缘的高精雕刻叶片（基部位于局部原点，沿 +X 伸展）
    """
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # Build closed upper + lower surfaces for solid fleshy botanical thickness
    top_grid = []
    bot_grid = []

    for i in range(u_segs + 1):
        t = i / u_segs  # 0 = stem base, 1 = leaf tip
        # Organic broad-lanceolate / ovate leaf width profile
        w_env = math.sin(math.pow(t, 0.72) * math.pi)
        half_w = max_width * 0.5 * max(0.008, w_env)

        # Graceful arch + tip droop/curl
        x_base = t * length
        z_arch = math.sin(t * math.pi * 0.88) * arch_height - (t ** 2.4) * tip_curl

        # Local thickness tapers cleanly toward edges & tip
        th_center = thickness * (1.0 - 0.65 * t)

        row_top = []
        row_bot = []
        for j in range(v_segs + 1):
            s = (j / v_segs) * 2.0 - 1.0  # -1..+1 across width
            abs_s = abs(s)
            y = s * half_w
            # Gentle V-cupping + subtle midrib ridge
            v_cup = (abs_s ** 1.6) * max_width * 0.09 * math.sin(t * math.pi)
            midrib_bump = math.exp(-((abs_s / 0.16) ** 2)) * th_center * 0.55 * (1.0 - 0.6 * t)
            edge_taper = math.sqrt(max(0.0, 1.0 - s * s * 0.96))

            z_top = z_arch + v_cup + th_center * 0.55 * edge_taper + midrib_bump * 0.35
            z_bot = z_arch + v_cup - th_center * 0.45 * edge_taper - midrib_bump * 0.65

            row_top.append(bm.verts.new((x_base, y, z_top)))
            row_bot.append(bm.verts.new((x_base, y, z_bot)))
        top_grid.append(row_top)
        bot_grid.append(row_bot)

    # Top faces
    for i in range(u_segs):
        v0, v1 = i / u_segs, (i + 1) / u_segs
        for j in range(v_segs):
            u0, u1 = j / v_segs, (j + 1) / v_segs
            f = bm.faces.new((top_grid[i][j], top_grid[i + 1][j], top_grid[i + 1][j + 1], top_grid[i][j + 1]))
            for loop, uv in zip(f.loops, [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]):
                loop[uv_layer].uv = uv
            # Bottom faces (reversed winding)
            fb = bm.faces.new((bot_grid[i][j + 1], bot_grid[i + 1][j + 1], bot_grid[i + 1][j], bot_grid[i][j]))
            for loop, uv in zip(fb.loops, [(u1, v0), (u1, v1), (u0, v1), (u0, v0)]):
                loop[uv_layer].uv = uv

    # Stitch left & right leaf edges
    for i in range(u_segs):
        v0, v1 = i / u_segs, (i + 1) / u_segs
        f_l = bm.faces.new((bot_grid[i][0], bot_grid[i + 1][0], top_grid[i + 1][0], top_grid[i][0]))
        for loop, uv in zip(f_l.loops, [(0, v0), (0, v1), (0, v1), (0, v0)]):
            loop[uv_layer].uv = uv
        f_r = bm.faces.new((top_grid[i][v_segs], top_grid[i + 1][v_segs], bot_grid[i + 1][v_segs], bot_grid[i][v_segs]))
        for loop, uv in zip(f_r.loops, [(1, v0), (1, v1), (1, v1), (1, v0)]):
            loop[uv_layer].uv = uv

    # Base & tip edge stitch
    for j in range(v_segs):
        u0, u1 = j / v_segs, (j + 1) / v_segs
        bm.faces.new((top_grid[0][j], top_grid[0][j + 1], bot_grid[0][j + 1], bot_grid[0][j]))
        bm.faces.new((bot_grid[u_segs][j], bot_grid[u_segs][j + 1], top_grid[u_segs][j + 1], top_grid[u_segs][j]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    set_smooth(obj)
    return obj


def build_base_leaves(mats):
    """4 瓣错落舒展的莲座基生叶，贴合地面 z >= 0.000 m，紧密包裹茎基无裸露断茬"""
    specs = [
        # (angle_deg, length, width, thickness, arch, curl, pitch_deg)
        (36.0, 0.52, 0.28, 0.034, 0.135, 0.095, 2.0),
        (130.0, 0.49, 0.27, 0.032, 0.125, 0.088, 3.0),
        (226.0, 0.51, 0.28, 0.034, 0.130, 0.092, 2.5),
        (318.0, 0.48, 0.26, 0.032, 0.120, 0.085, 2.0),
    ]
    leaves = []
    for idx, (ang, l, w, th, arch, curl, pitch) in enumerate(specs):
        lf = build_sculpted_leaf(f"PVZ_BaseLeaf_{idx}", l, w, th, arch, curl, mats["leaf"])
        lf.location = (0.0, 0.0, 0.022)
        lf.rotation_euler = Euler((0.0, -math.radians(pitch), math.radians(ang)), "XYZ")
        leaves.append(lf)

    # Join all 4 base leaves into one clean PVZ_Pea_BaseLeaves object
    bpy.ops.object.select_all(action="DESELECT")
    for lf in leaves:
        lf.select_set(True)
    bpy.context.view_layer.objects.active = leaves[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    joined.name = "PVZ_Pea_BaseLeaves"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Guarantee min Z == 0.000 m so leaf tips rest cleanly on ground plane
    min_z = min((joined.matrix_world @ v.co).z for v in joined.data.vertices)
    for v in joined.data.vertices:
        v.co.z -= min_z
    joined.data.update()
    return joined


def build_head_leaf(mats):
    """后脑勺微卷俏皮冠叶（连接在后脑上方，剪影清晰灵动）"""
    leaf = build_sculpted_leaf("PVZ_Pea_HeadLeaf", 0.42, 0.195, 0.028, 0.15, 0.11, mats["leaf"], u_segs=18, v_segs=8)
    leaf.location = (-0.270, 0.0, HEAD_CENTER_Z + 0.105)
    # Point backward (-X) and gracefully upward with iconic PvZ cowlick silhouette
    leaf.rotation_euler = Euler((0.0, -math.radians(32.0), math.pi), "XYZ")
    bpy.ops.object.select_all(action="DESELECT")
    leaf.select_set(True)
    bpy.context.view_layer.objects.active = leaf
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return leaf


def build_stem_and_calyx(mats):
    """优雅 S 形柔性花茎 + 颈部 5 瓣花萼托环"""
    n_rings = 24
    n_seg = 24
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    rings = []
    for i in range(n_rings + 1):
        t = i / n_rings
        z = 0.015 + t * (HEAD_CENTER_Z - 0.19)
        # Classic S-curve: sweeps gently back (-X) in mid-stem then forward into head base
        cx = -0.085 * math.sin(t * math.pi) - 0.02 * (1.0 - t)
        # Smooth taper: sturdy root bulb -> slender neck -> flare into calyx
        rad = 0.072 * (1.0 - 0.36 * t) + 0.018 * math.exp(-((t / 0.12) ** 2)) + 0.015 * (t ** 6)
        # Tangent direction for ring tilt
        dt = 0.01
        t2 = min(1.0, t + dt)
        z2 = 0.015 + t2 * (HEAD_CENTER_Z - 0.19)
        cx2 = -0.085 * math.sin(t2 * math.pi) - 0.02 * (1.0 - t2)
        tang = Vector((cx2 - cx, 0.0, z2 - z)).normalized()
        side_y = Vector((0.0, 1.0, 0.0))
        normal_x = side_y.cross(tang).normalized()

        ring = []
        for s in range(n_seg):
            ang = 2.0 * math.pi * s / n_seg
            p = Vector((cx, 0.0, z)) + normal_x * (math.cos(ang) * rad) + side_y * (math.sin(ang) * rad)
            ring.append(bm.verts.new(p))
        rings.append(ring)

    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(n_rings):
        v0, v1 = i / n_rings, (i + 1) / n_rings
        for s in range(n_seg):
            sn = (s + 1) % n_seg
            f = bm.faces.new((rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]))
            u0, u1 = s / n_seg, (s + 1) / n_seg
            for loop, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                loop[uv_layer].uv = uv

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("PVZ_Pea_Stem_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    stem_obj = bpy.data.objects.new("PVZ_Pea_Stem", mesh)
    bpy.context.collection.objects.link(stem_obj)
    stem_obj.data.materials.append(mats["stem"])
    set_smooth(stem_obj)

    # 5-petal sculpted calyx cradling bottom of head at neck joint (clearly visible outside head)
    petals = []
    for k in range(5):
        ang = math.radians(k * 72.0 + 18.0)
        p = build_sculpted_leaf(f"PVZ_Calyx_{k}", 0.165, 0.098, 0.020, 0.026, 0.052, mats["leaf"], u_segs=12, v_segs=6)
        # Start around the neck collar just below the head chin (z ~ 0.575) and flare outward + gently down
        r_start = 0.042
        p.location = (-0.015 + r_start * math.cos(ang), r_start * math.sin(ang), HEAD_CENTER_Z - 0.305)
        p.rotation_euler = Euler((0.0, math.radians(16.0), ang), "XYZ")
        petals.append(p)

    bpy.ops.object.select_all(action="DESELECT")
    for p in petals:
        p.select_set(True)
    bpy.context.view_layer.objects.active = petals[0]
    bpy.ops.object.join()
    calyx_obj = bpy.context.active_object
    calyx_obj.name = "PVZ_Pea_Calyx"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return stem_obj, calyx_obj


def build_eyes(mats):
    """漆黑高光椭球双眼 + 双白色高光珠，精准贴合头部前上方颊面（无悬空无穿模）"""
    eye_objs = []
    for side, sign in (("L", 1.0), ("R", -1.0)):
        parts = []

        # Main glossy black oval eye (high-res smooth ellipsoid)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=24, radius=1.0, location=(0, 0, 0))
        sclera = bpy.context.active_object
        sclera.scale = (0.044, 0.060, 0.078)
        bpy.ops.object.transform_apply(scale=True)
        sclera.data.materials.append(mats["eye_black"])
        set_smooth(sclera)
        parts.append(sclera)

        # Primary upper-front crisp white specular catchlight (sits cleanly flush on cornea)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=14, radius=0.021, location=(0.033, sign * -0.014, 0.026))
        hl1 = bpy.context.active_object
        hl1.scale = (0.50, 0.86, 1.08)
        bpy.ops.object.transform_apply(scale=True)
        hl1.data.materials.append(mats["eye_highlight"])
        set_smooth(hl1)
        parts.append(hl1)

        # Secondary tiny lower-back glint
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.0095, location=(0.036, sign * 0.017, -0.022))
        hl2 = bpy.context.active_object
        hl2.scale = (0.50, 0.85, 0.95)
        bpy.ops.object.transform_apply(scale=True)
        hl2.data.materials.append(mats["eye_highlight"])
        set_smooth(hl2)
        parts.append(hl2)

        bpy.ops.object.select_all(action="DESELECT")
        for p in parts:
            p.select_set(True)
        bpy.context.view_layer.objects.active = sclera
        bpy.ops.object.join()
        eye = bpy.context.active_object
        eye.name = f"PVZ_Pea_Eye_{side}"

        # Compute flush cheek seating on front-upper cranium (x=0.115, r_head~0.240)
        # Normal points outward along (+X, sign*Y, +Z) so the glossy dome protrudes cleanly ~0.026m
        eye.location = (0.122, sign * 0.194, HEAD_CENTER_Z + 0.098)
        eye.rotation_euler = Euler((0.0, -math.radians(18.0), sign * math.radians(46.0)), "XYZ")
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        eye_objs.append(eye)

    return eye_objs


def build_pea_projectile(mats, location=(0.76, 0.0, HEAD_CENTER_Z)):
    """新鲜饱满绿豌豆弹丸（含微凹有机纹理）"""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=20, radius=0.125, location=location)
    pea = bpy.context.active_object
    pea.name = "PVZ_Pea_Ammo"
    pea.data.materials.append(mats["pea"])
    set_smooth(pea)
    return pea


# ============================================================================
# 3. 6 骨有机骨架蒙皮与 3 段经典 PvZ 骨骼动画 (Idle / Shoot / LookAround)
# ============================================================================

def build_armature_and_skin(meshes):
    arm_data = bpy.data.armatures.new("PVZ_Pea_Armature")
    arm_obj = bpy.data.objects.new("PVZ_Pea_Rig", arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones

    b_root = eb.new("Root")
    b_root.head = (0.0, 0.0, 0.0)
    b_root.tail = (0.0, 0.0, 0.16)

    b_s1 = eb.new("Stem_Low")
    b_s1.head = (-0.02, 0.0, 0.06)
    b_s1.tail = (-0.075, 0.0, 0.42)
    b_s1.parent = b_root

    b_s2 = eb.new("Stem_Up")
    b_s2.head = (-0.075, 0.0, 0.42)
    b_s2.tail = (-0.01, 0.0, 0.72)
    b_s2.parent = b_s1

    b_head = eb.new("Head")
    b_head.head = (-0.01, 0.0, 0.72)
    b_head.tail = (0.04, 0.0, 1.06)
    b_head.parent = b_s2

    b_snout = eb.new("Snout")
    b_snout.head = (0.18, 0.0, HEAD_CENTER_Z)
    b_snout.tail = (0.48, 0.0, HEAD_CENTER_Z)
    b_snout.parent = b_head

    b_leaf = eb.new("HeadLeaf")
    b_leaf.head = (-0.285, 0.0, HEAD_CENTER_Z + 0.065)
    b_leaf.tail = (-0.58, 0.0, HEAD_CENTER_Z + 0.18)
    b_leaf.parent = b_head

    bpy.ops.object.mode_set(mode="OBJECT")

    # Add muzzle anchor empty parented to Snout bone
    muzzle = bpy.data.objects.new("PVZ_Pea_Muzzle", None)
    muzzle.empty_display_type = "PLAIN_AXES"
    muzzle.empty_display_size = 0.08
    bpy.context.collection.objects.link(muzzle)
    muzzle.parent = arm_obj
    muzzle.parent_type = "BONE"
    muzzle.parent_bone = "Snout"
    # Relative to Snout tail (which is at 0.48, 0, HEAD_CENTER_Z)
    muzzle.location = (0.0, 0.0, 0.0)

    # Assign clean smooth skin weights per mesh
    for obj in meshes:
        obj.parent = arm_obj
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm_obj

        vgs = {bname: obj.vertex_groups.new(name=bname) for bname in ("Root", "Stem_Low", "Stem_Up", "Head", "Snout", "HeadLeaf")}

        for v in obj.data.vertices:
            co = v.co
            if obj.name == "PVZ_Pea_BaseLeaves":
                # Root holds center, slight stem influence near collar
                dist_xy = math.hypot(co.x, co.y)
                w_stem = max(0.0, 1.0 - dist_xy / 0.16) * 0.25
                vgs["Root"].add([v.index], 1.0 - w_stem, "REPLACE")
                if w_stem > 0.01:
                    vgs["Stem_Low"].add([v.index], w_stem, "REPLACE")
            elif obj.name == "PVZ_Pea_Stem":
                # Smooth vertical blend across Root -> Stem_Low -> Stem_Up -> Head
                z = co.z
                if z < 0.12:
                    t = max(0.0, (z - 0.02) / 0.10)
                    vgs["Root"].add([v.index], 1.0 - t, "REPLACE")
                    vgs["Stem_Low"].add([v.index], t, "REPLACE")
                elif z < 0.45:
                    t = (z - 0.12) / 0.33
                    vgs["Stem_Low"].add([v.index], 1.0 - t, "REPLACE")
                    vgs["Stem_Up"].add([v.index], t, "REPLACE")
                else:
                    t = min(1.0, (z - 0.45) / 0.25)
                    vgs["Stem_Up"].add([v.index], 1.0 - t, "REPLACE")
                    vgs["Head"].add([v.index], t, "REPLACE")
            elif obj.name == "PVZ_Pea_Calyx":
                vgs["Head"].add([v.index], 0.80, "REPLACE")
                vgs["Stem_Up"].add([v.index], 0.20, "REPLACE")
            elif obj.name == "PVZ_Pea_Head":
                # Snout bone smoothly controls front trumpet (x > 0.16) for elastic shoot puff!
                if co.x <= 0.14:
                    vgs["Head"].add([v.index], 1.0, "REPLACE")
                elif co.x >= 0.30:
                    vgs["Snout"].add([v.index], 1.0, "REPLACE")
                else:
                    t = (co.x - 0.14) / 0.16
                    t = t * t * (3.0 - 2.0 * t)
                    vgs["Head"].add([v.index], 1.0 - t, "REPLACE")
                    vgs["Snout"].add([v.index], t, "REPLACE")
            elif obj.name.startswith("PVZ_Pea_Eye_"):
                vgs["Head"].add([v.index], 1.0, "REPLACE")
            elif obj.name == "PVZ_Pea_HeadLeaf":
                # Smooth bend from head attachment out to leaf tip
                dist = max(0.0, (-0.285 - co.x) / 0.30)
                t = min(1.0, dist)
                vgs["Head"].add([v.index], 1.0 - t * 0.85, "REPLACE")
                vgs["HeadLeaf"].add([v.index], t * 0.85, "REPLACE")

    return arm_obj, muzzle


def bake_animation_clips(arm_obj):
    """创建 3 段 NLA 轨道动画剪辑（Idle / Shoot / LookAround），glTF 2.0 导出自动识别全部 3 段"""
    bpy.context.scene.render.fps = 24
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def reset_pose():
        for b in pb:
            b.location = (0.0, 0.0, 0.0)
            b.rotation_euler = (0.0, 0.0, 0.0)
            b.scale = (1.0, 1.0, 1.0)

    def key_all(frame):
        for b in pb:
            b.keyframe_insert(data_path="rotation_euler", frame=frame)
            b.keyframe_insert(data_path="scale", frame=frame)

    def push_to_nla(action_name):
        act = arm_obj.animation_data.action
        act.name = action_name
        track = arm_obj.animation_data.nla_tracks.new()
        track.name = action_name
        start_f = int(act.frame_range[0])
        track.strips.new(action_name, start_f, act)
        arm_obj.animation_data.action = None

    arm_obj.animation_data_create()

    # 1. Idle (48 frames = 2.0s seamless rhythmic PvZ bounce & head-bob)
    act_idle = bpy.data.actions.new("Idle")
    arm_obj.animation_data.action = act_idle
    idle_frames = [1, 13, 25, 37, 49]
    for f, phase in zip(idle_frames, [0.0, 0.5 * math.pi, math.pi, 1.5 * math.pi, 2.0 * math.pi]):
        reset_pose()
        s = math.sin(phase)
        c = math.cos(phase)
        pb["Stem_Low"].rotation_euler = (0.045 * s, 0.0, 0.075 * c)
        pb["Stem_Up"].rotation_euler = (-0.03 * s, 0.0, -0.095 * c)
        pb["Head"].rotation_euler = (0.05 * s, 0.04 * c, 0.08 * c)
        pb["Snout"].scale = (1.0 + 0.03 * s, 1.0 - 0.015 * s, 1.0 + 0.02 * s)
        pb["HeadLeaf"].rotation_euler = (0.0, 0.0, -0.14 * s)
        key_all(f)
    push_to_nla("Idle")

    # 2. Shoot (28 frames = 1.17s classic anticipation -> cheek-puff launch -> settle)
    act_shoot = bpy.data.actions.new("Shoot")
    arm_obj.animation_data.action = act_shoot
    shoot_keys = [
        # (frame, stem_low_z, stem_up_z, head_z, head_scale, snout_scale, leaf_z)
        (1, 0.0, 0.0, 0.0, (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), 0.0),
        (8, -0.22, -0.18, -0.14, (0.94, 1.14, 1.12), (0.86, 1.16, 1.16), -0.26),   # inhale & puff cheeks!
        (13, 0.24, 0.20, 0.16, (1.08, 0.92, 0.94), (1.28, 1.24, 1.24), 0.30),      # SNAP fire & snout flare!
        (19, -0.08, -0.06, -0.05, (0.98, 1.03, 1.03), (0.95, 1.03, 1.03), -0.10),  # elastic rebound
        (29, 0.0, 0.0, 0.0, (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), 0.0),
    ]
    for f, slz, suz, hz, hs, ss, lz in shoot_keys:
        reset_pose()
        pb["Stem_Low"].rotation_euler = (0.0, 0.0, slz)
        pb["Stem_Up"].rotation_euler = (0.0, 0.0, suz)
        pb["Head"].rotation_euler = (0.0, 0.0, hz)
        pb["Head"].scale = hs
        pb["Snout"].scale = ss
        pb["HeadLeaf"].rotation_euler = (0.0, 0.0, lz)
        key_all(f)
    push_to_nla("Shoot")

    # 3. LookAround (72 frames = 3.0s curious scan left & right)
    act_look = bpy.data.actions.new("LookAround")
    arm_obj.animation_data.action = act_look
    look_keys = [
        (1, 0.0, 0.0, 0.0),
        (18, 0.34, 0.08, -0.10),
        (36, 0.0, -0.04, 0.05),
        (54, -0.34, 0.08, 0.10),
        (73, 0.0, 0.0, 0.0),
    ]
    for f, yaw, pitch, roll in look_keys:
        reset_pose()
        pb["Stem_Up"].rotation_euler = (roll * 0.4, yaw * 0.35, pitch * 0.5)
        pb["Head"].rotation_euler = (roll, yaw, pitch)
        pb["HeadLeaf"].rotation_euler = (0.0, -yaw * 0.3, -pitch * 0.6)
        key_all(f)
    push_to_nla("LookAround")

    reset_pose()
    bpy.ops.object.mode_set(mode="OBJECT")


# ============================================================================
# 4. 导出 GLB / .blend 与 Cycles OPTIX AgX 棚拍预览
# ============================================================================

def export_glb(filepath: Path):
    filepath.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_yup=True,
        export_apply=False,
        export_animations=True,
        export_nla_strips=True,
        export_skins=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_cameras=False,
        export_lights=False,
    )


def verify_glb(filepath: Path):
    with filepath.open("rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        assert magic == b"glTF" and ver == 2
        clen, _ = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(clen))
    accessors = gltf.get("accessors", [])
    tris = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            if "indices" in prim:
                tris += accessors[prim["indices"]]["count"] // 3
    anims = [a.get("name") for a in gltf.get("animations", [])]
    skins = len(gltf.get("skins", []))
    sz_mb = filepath.stat().st_size / (1024 * 1024)
    print(f"[GLB VERIFIED] {filepath} | {sz_mb:.3f} MB | {tris:,} tris | skins={skins} | anims={anims}")
    return sz_mb, tris, anims


def render_showcase(mats, render_path: Path):
    """在明亮清爽的日光花园摄影棚中渲染 1600x900 Cycles OPTIX AgX 预览（附一颗腾空绿豌豆弹丸）"""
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
    scene.view_settings.exposure = 0.25

    # Seamless curved studio cyclorama backdrop (eliminates hard horizon line)
    bm_cyc = bmesh.new()
    w_cyc = 12.0
    pts_2d = []
    # Flat floor from y=-4.0 to y=2.0, then smooth quarter-circle curve up to z=5.5
    for i in range(9):
        pts_2d.append((-4.0 + i * 0.75, -0.004))
    r_curve = 2.4
    for k in range(1, 17):
        ang = (k / 16.0) * (math.pi * 0.5)
        pts_2d.append((2.0 + r_curve * math.sin(ang), -0.004 + r_curve * (1.0 - math.cos(ang))))
    pts_2d.append((2.0 + r_curve, 6.0))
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
    # Orient cyclorama perpendicular to camera viewing direction (camera is at +X, -Y looking toward -X, +Y)
    cyc.rotation_euler = Euler((0.0, 0.0, math.radians(44.0)), "XYZ")
    set_smooth(cyc)
    cyc.data.materials.append(make_solid_material("Studio_Backdrop", (0.09, 0.14, 0.18, 1.0), roughness=0.88))

    bpy.ops.mesh.primitive_cylinder_add(vertices=72, radius=0.66, depth=0.036, location=(0, 0, -0.020))
    plinth = bpy.context.active_object
    bevel = plinth.modifiers.new("Bevel", "BEVEL")
    bevel.width = 0.012
    bevel.segments = 4
    set_smooth(plinth)
    plinth.data.materials.append(make_solid_material("Lawn_Plinth", (0.065, 0.22, 0.048, 1.0), roughness=0.82))

    # Add hero hovering pea projectile right outside the trumpet snout for showcase storytelling!
    build_pea_projectile(mats, location=(0.76, 0.0, HEAD_CENTER_Z + 0.01))

    # World sky gradient (clean sunlit studio)
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.14, 0.21, 0.27, 1.0)
    bg.inputs["Strength"].default_value = 0.85

    # Three-point sunlit studio lights (DISK softboxes for organic round specular highlights)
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

    add_area("KeyLight", (2.6, -2.4, 3.0), (0.05, 0.0, 0.60), 420.0, 2.4, (1.0, 0.96, 0.88))
    add_area("FillLight", (-2.4, -2.0, 1.6), (0.05, 0.0, 0.60), 140.0, 3.2, (0.78, 0.90, 1.0))
    add_area("RimLight", (-2.0, 2.4, 2.4), (0.05, 0.0, 0.65), 260.0, 2.0, (0.90, 1.0, 0.84))

    # Full-body Hero 3/4 front-right camera with comfortable breathing room
    cam_data = bpy.data.cameras.new("ShowcaseCam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("ShowcaseCam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = (2.45, -2.55, 1.18)
    direction = Vector((0.06, 0.0, 0.60)) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
    print(f"[SHOWCASE RENDERED] {render_path}")


def main():
    args = parse_args()
    clear_scene()
    mats = build_materials()

    head = build_head_and_snout(mats)
    base_leaves = build_base_leaves(mats)
    head_leaf = build_head_leaf(mats)
    stem, calyx = build_stem_and_calyx(mats)
    eyes = build_eyes(mats)

    all_meshes = [head, base_leaves, head_leaf, stem, calyx, *eyes]
    arm_obj, _muzzle = build_armature_and_skin(all_meshes)
    bake_animation_clips(arm_obj)

    # Save clean editable .blend (before adding showcase studio props)
    blend_path = Path(args.blend)
    blend_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[BLEND SAVED] {blend_path}")

    # Export clean rigged + animated GLB
    glb_path = Path(args.out)
    export_glb(glb_path)
    verify_glb(glb_path)

    if args.render:
        render_showcase(mats, Path(args.render_out))


if __name__ == "__main__":
    main()
