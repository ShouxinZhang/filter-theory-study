#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.lawn.grass_cluster (UT_Lawn_GrassCluster)."""

import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector, Euler

from _common import (
    TASK_DIR,
    clear_scene,
    srgb_to_linear,
    col_srgb,
    lerp_rgb,
    value_noise_tileable,
    fbm_tileable,
    height_to_normal_map,
    make_packed_image,
    create_pbr_material,
    set_face_loops,
    finalize_bmesh_object,
    ground_object,
    report_mesh_stats,
    export_lawn_glb,
    verify_glb,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/lawn/grass_cluster.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/lawn_grass_cluster_showcase.png")

def build_grass_blade_textures():
    """
    256x256 neutral-bright longitudinal grass blade vein texture + normal + roughness.
    Designed to multiply cleanly with rich per-vertex AO gradient (#1e4418 -> #8dc24a).
    """
    W, H = 256, 256
    u = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]

    # Parallel longitudinal vascular veins + central midrib highlight
    veins = 0.5 + 0.5 * np.sin(u * 2.0 * math.pi * 14.0)
    fine_veins = 0.5 + 0.5 * np.sin(u * 2.0 * math.pi * 34.0 + 0.7)
    midrib = np.exp(-((u - 0.5) / 0.085) ** 2)
    edge_darken = 1.0 - 0.10 * np.exp(-((np.minimum(u, 1.0 - u)) / 0.06) ** 2)
    micro = fbm_tileable(W, H, 8, 12, octaves=3, seed=101)

    height = 0.35 * veins + 0.18 * fine_veins + 0.32 * midrib + 0.15 * micro

    # Keep albedo bright (~0.86..1.00) so vertex-color gradient stays crisp & vibrant
    albedo = np.zeros((H, W, 4), dtype=np.float32)
    base_lum = np.clip((0.86 + 0.09 * veins + 0.07 * midrib + 0.04 * (micro - 0.5)) * edge_darken, 0.76, 1.0)
    # Slight warm sunlight tint toward upper half of UV (v -> 1)
    albedo[:, :, 0] = np.clip(base_lum * (0.97 + 0.04 * v), 0.0, 1.0)
    albedo[:, :, 1] = np.clip(base_lum * (1.00 + 0.01 * v), 0.0, 1.0)
    albedo[:, :, 2] = np.clip(base_lum * (0.94 + 0.02 * midrib), 0.0, 1.0)
    albedo[:, :, 3] = 1.0

    # Waxy sunlit grass blades: smoother along midrib & tips, slightly rougher at base
    r_val = np.clip(0.58 - 0.14 * v - 0.08 * midrib + 0.08 * (micro - 0.5), 0.34, 0.72)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    norm = height_to_normal_map(height, strength=1.7)
    return (
        make_packed_image("UT_LawnGrass_Albedo", albedo, is_data=False),
        make_packed_image("UT_LawnGrass_Normal", norm, is_data=True),
        make_packed_image("UT_LawnGrass_Rough", rough, is_data=True),
    )


def add_vfolded_grass_blade(bm, uv_layer, col_layer, root_xy, yaw, height, base_width,
                            lean_rad, arch_strength, twist_rad, rng):
    """
    Build one crisp 3-segment gracefully arched V-folded 3D grass blade (12 tris):
      Row 0 (t=0.00): 3 verts (L, midrib, R) -> resting cleanly at z = 0
      Row 1 (t=0.34): 3 verts (L, midrib, R) -> 2 quads (4 tris)
      Row 2 (t=0.68): 3 verts (L, midrib, R) -> 2 quads (4 tris)
      Row 3 (t=0.88): 2 verts (L, R)         -> 3 tris
      Row 4 (t=1.00): 1 sharp tip vert       -> 1 tri
    Total = 12 tris.
    """
    # Rich botanical vertex-color AO gradient (sRGB):
    #   Base #1e4418 -> Mid #4a8c28 -> Golden-green sunlit tip #8dc24a
    jitter_g = rng.uniform(-0.035, 0.040)
    jitter_warm = rng.uniform(-0.030, 0.045)

    c_base_srgb = (
        max(0.06, 0.118 + jitter_warm * 0.35),
        max(0.16, 0.267 + jitter_g * 0.50),
        max(0.05, 0.094),
    )
    c_mid1_srgb = (
        0.215 + jitter_warm * 0.6,
        0.435 + jitter_g * 0.8,
        0.125,
    )
    c_mid2_srgb = (
        0.375 + jitter_warm * 0.9,
        0.630 + jitter_g * 0.9,
        0.195 + jitter_warm * 0.2,
    )
    c_tip_srgb = (
        min(0.70, 0.553 + jitter_warm),
        min(0.86, 0.761 + jitter_g * 0.7),
        min(0.38, 0.290 + jitter_warm * 0.3),
    )

    dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_xy = Vector((-math.sin(yaw), math.cos(yaw), 0.0))

    # Quadratic/cubic graceful droop curve parameterized by t in [0, 1]
    ts = [0.00, 0.34, 0.68, 0.88, 1.00]
    widths = [base_width, base_width * 0.86, base_width * 0.54, base_width * 0.19, 0.0]
    colors_srgb = [
        c_base_srgb,
        c_mid1_srgb,
        c_mid2_srgb,
        lerp_rgb(c_mid2_srgb, c_tip_srgb, 0.68),
        c_tip_srgb,
    ]

    # Compute spine points along the graceful arch
    spine = []
    tangents = []
    total_reach = height * math.sin(lean_rad) * (1.0 + 0.55 * arch_strength)
    for t in ts:
        # Horizontal reach grows super-linearly so blade rises briskly then arches outward gracefully
        r_dist = total_reach * (0.48 * t + 0.52 * (t ** 1.85))
        # Vertical height peaks near t~0.82-0.95 and gently arches/droops at tip
        z_arch = height * math.cos(lean_rad * 0.52) * (t - 0.16 * arch_strength * (t ** 2.6))
        if t == 0.0:
            z_arch = 0.0
        else:
            z_arch = max(0.015, z_arch)
        p = Vector((root_xy[0], root_xy[1], 0.0)) + dir_xy * r_dist + Vector((0.0, 0.0, z_arch))
        spine.append(p)

    for i in range(len(spine)):
        if i == 0:
            tg = spine[1] - spine[0]
        elif i == len(spine) - 1:
            tg = spine[-1] - spine[-2]
        else:
            tg = spine[i + 1] - spine[i - 1]
        tangents.append(tg.normalized())

    rows = []
    row_cols = []
    for i, t in enumerate(ts):
        p = spine[i]
        tg = tangents[i]
        tw = twist_rad * (t ** 1.15)
        ct, st = math.cos(tw), math.sin(tw)
        # Local cross-blade lateral axis & normal axis (tilted by axial twist)
        lat = (side_xy * ct + dir_xy.cross(Vector((0, 0, 1))).cross(tg).normalized() * 0.0)
        # Orthonormalize lateral & blade-front normal against tangent
        lat = (side_xy * ct + dir_xy * st)
        lat = (lat - tg * lat.dot(tg))
        if lat.length < 1e-5:
            lat = side_xy
        else:
            lat.normalize()
        bnorm = tg.cross(lat).normalized()

        hw = widths[i] * 0.5
        c_edge = col_srgb(*colors_srgb[i])
        # Subtle brighter central midrib vein catches golden sunlight
        c_mid = col_srgb(
            min(1.0, colors_srgb[i][0] * 1.07),
            min(1.0, colors_srgb[i][1] * 1.06),
            min(1.0, colors_srgb[i][2] * 1.05),
        )

        if i <= 2:
            # 3-vertex V-folded cross section (midrib creased ~0.26 * hw)
            crease = hw * 0.28
            v_l = bm.verts.new(p - lat * hw + bnorm * crease)
            v_m = bm.verts.new(p - bnorm * (crease * 0.45))
            v_r = bm.verts.new(p + lat * hw + bnorm * crease)
            # Keep root strictly grounded at z = 0
            if i == 0:
                v_l.co.z = 0.0
                v_m.co.z = 0.0
                v_r.co.z = 0.0
            rows.append((v_l, v_m, v_r))
            row_cols.append((c_edge, c_mid, c_edge))
        elif i == 3:
            v_l = bm.verts.new(p - lat * hw)
            v_r = bm.verts.new(p + lat * hw)
            rows.append((v_l, v_r))
            row_cols.append((c_edge, c_edge))
        else:
            v_tip = bm.verts.new(p)
            rows.append((v_tip,))
            row_cols.append((c_mid,))

    # Build faces: Row 0 -> Row 1 (2 quads = 4 tris)
    for seg in (0, 1):
        v0l, v0m, v0r = rows[seg]
        v1l, v1m, v1r = rows[seg + 1]
        c0l, c0m, c0r = row_cols[seg]
        c1l, c1m, c1r = row_cols[seg + 1]
        t0, t1 = ts[seg], ts[seg + 1]

        f1 = bm.faces.new((v0l, v0m, v1m, v1l))
        set_face_loops(f1, uv_layer, col_layer,
                       [(0.0, t0), (0.5, t0), (0.5, t1), (0.0, t1)],
                       [c0l, c0m, c1m, c1l])
        f2 = bm.faces.new((v0m, v0r, v1r, v1m))
        set_face_loops(f2, uv_layer, col_layer,
                       [(0.5, t0), (1.0, t0), (1.0, t1), (0.5, t1)],
                       [c0m, c0r, c1r, c1m])

    # Row 2 (3 verts) -> Row 3 (2 verts): 3 tris
    v2l, v2m, v2r = rows[2]
    v3l, v3r = rows[3]
    c2l, c2m, c2r = row_cols[2]
    c3l, c3r = row_cols[3]
    t2, t3 = ts[2], ts[3]

    f3a = bm.faces.new((v2l, v2m, v3l))
    set_face_loops(f3a, uv_layer, col_layer, [(0.0, t2), (0.5, t2), (0.15, t3)], [c2l, c2m, c3l])
    f3b = bm.faces.new((v2m, v3r, v3l))
    set_face_loops(f3b, uv_layer, col_layer, [(0.5, t2), (0.85, t3), (0.15, t3)], [c2m, c3r, c3l])
    f3c = bm.faces.new((v2m, v2r, v3r))
    set_face_loops(f3c, uv_layer, col_layer, [(0.5, t2), (1.0, t2), (0.85, t3)], [c2m, c2r, c3r])

    # Row 3 (2 verts) -> Tip (1 vert): 1 tri
    v_tip = rows[4][0]
    c_tip = row_cols[4][0]
    f4 = bm.faces.new((v3l, v3r, v_tip))
    set_face_loops(f4, uv_layer, col_layer, [(0.15, t3), (0.85, t3), (0.5, 1.0)], [c3l, c3r, c_tip])


def build_grass_cluster(grass_mat):
    """
    UT_Lawn_GrassCluster: 22 distinct 3-segment V-folded arched 3D blades (~264 tris),
    ~0.95 m cluster diameter, 0.26-0.44 m blade heights, grounded strictly at z = 0.
    """
    rng = random.Random(202611)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.float_color.new("Color")

    # 3 concentric organic rings totaling 22 distinct blades (0.26-0.44 m heights)
    rings = [
        # (count, r_min, r_max, h_min, h_max, lean_deg_min, lean_deg_max, w_min, w_max)
        (6,  0.02, 0.11, 0.37, 0.48, 12.0, 26.0, 0.030, 0.042),  # Tall lush upright core (max_z ~0.43 m)
        (9,  0.11, 0.23, 0.32, 0.44, 28.0, 46.0, 0.032, 0.045),  # Graceful mid-arch blades
        (7,  0.21, 0.31, 0.27, 0.37, 45.0, 62.0, 0.034, 0.046),  # Radiating outer skirt (~0.95 m span)
    ]

    golden_angle = 2.39996323
    blade_idx = 0
    for count, r_min, r_max, h_min, h_max, l_min, l_max, w_min, w_max in rings:
        for k in range(count):
            base_ang = (2.0 * math.pi * k / count) + blade_idx * 0.27 + rng.uniform(-0.22, 0.22)
            rad = rng.uniform(r_min, r_max)
            rx = rad * math.cos(base_ang)
            ry = rad * math.sin(base_ang)
            # Blade leans predominantly outward with natural organic swirl variation
            yaw = base_ang + rng.uniform(-0.42, 0.42)
            height = rng.uniform(h_min, h_max)
            lean_rad = math.radians(rng.uniform(l_min, l_max))
            arch_strength = rng.uniform(0.45, 0.92)
            twist_rad = rng.uniform(-0.62, 0.62)
            width = rng.uniform(w_min, w_max)

            add_vfolded_grass_blade(
                bm, uv_layer, col_layer,
                (rx, ry), yaw, height, width, lean_rad, arch_strength, twist_rad, rng
            )
            blade_idx += 1

    # Normalize cluster horizontal width smoothly close to ~0.95 m while preserving exact blade heights
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    span_xy = max(max(xs) - min(xs), max(ys) - min(ys))
    if span_xy > 1e-4:
        target_span = 0.95
        s_xy = target_span / span_xy
        cx = 0.5 * (max(xs) + min(xs))
        cy = 0.5 * (max(ys) + min(ys))
        for v in bm.verts:
            v.co.x = (v.co.x - cx) * s_xy
            v.co.y = (v.co.y - cy) * s_xy
            if v.co.z < 0.0:
                v.co.z = 0.0

    return finalize_bmesh_object(bm, "UT_Lawn_GrassCluster", grass_mat, upward_normal_blend=0.52)


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()

    g_alb, g_norm, g_rough = build_grass_blade_textures()
    grass_mat = create_pbr_material(
        "UT_Mat_Lawn_Grass", g_alb, g_norm, g_rough,
        use_vertex_color=True, double_sided=True,
        normal_strength=0.62, sss_weight=0.28, specular_ior=0.52,
    )

    grass_obj = build_grass_cluster(grass_mat)
    ground_object(grass_obj)

    objs = [grass_obj]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:24s}: {v}")

    export_lawn_glb(objs, glb_out)
    verify_glb(glb_out)

    if do_render:
        render_single_asset_showcase(objs, render_out)


if __name__ == "__main__":
    main()
