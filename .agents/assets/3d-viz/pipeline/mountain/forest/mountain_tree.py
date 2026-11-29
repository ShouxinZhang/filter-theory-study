#!/usr/bin/env python3
"""Build atomic LHS_Mountain_Tree GLB asset (亚热带山地乔木)."""

import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from _common import (
    TASK_DIR,
    add_curved_tube,
    add_domed_leaf_card,
    build_bamboo_culm_textures,
    build_bamboo_leaf_atlas,
    build_fern_miscanthus_atlas,
    build_granite_moss_textures,
    build_mountain_bark_textures,
    build_mountain_canopy_atlas,
    clear_scene,
    create_pbr_material,
    eval_cubic_bezier,
    export_forest_glb,
    finalize_bmesh_object,
    ortho_frame,
    parse_args,
    report_mesh_stats,
    verify_glb,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/forest/mountain_tree.glb")


def build_mountain_tree(bark_mat, canopy_mat):
    rng = random.Random(5109)

    bm_t = bmesh.new()
    uv_t = bm_t.loops.layers.uv.new("UVMap")
    col_t = bm_t.loops.layers.color.new("Color")

    def bark_col(p, fr):
        ao = 0.62 if p.z < 0.0 else (0.76 + 0.24 * min(1.0, p.z / 4.8))
        return col_srgb(ao * 0.96, ao * 0.95, ao * 0.93)

    # Sturdy gnarled lower trunk with organic fluted root flare diving cleanly to z = -0.80 m!
    trunk_pts = eval_cubic_bezier(
        Vector((0.0, 0.0, -0.80)),
        Vector((0.12, -0.08, 0.55)),
        Vector((-0.18, 0.14, 2.05)),
        Vector((0.14, 0.08, 3.15)),
        steps=9,
    )
    trunk_radii = []
    for p in trunk_pts:
        if p.z < 0.0:
            # Smooth widening root skirt below ground (zero exposed stilts on steep slopes!)
            r = 0.72 + 0.26 * min(1.0, -p.z / 0.80)
        elif p.z < 1.15:
            u = p.z / 1.15
            r = 0.72 * ((1.0 - u) ** 1.6) + 0.37 * (1.0 - (1.0 - u) ** 1.6)
        else:
            r = 0.37 - 0.06 * ((p.z - 1.15) / 2.0)
        trunk_radii.append(r)

    def root_buttress(r_base, ang, frac, pt):
        if pt.z > 1.45:
            return r_base
        w = max(0.0, 1.0 - (pt.z + 0.80) / 2.25)
        # Sculptural organic 5-rib buttressed root collar hugging the trunk base!
        flute = 1.0 + 0.34 * (w ** 1.3) * (0.5 + 0.5 * math.cos(5.0 * ang + 0.5))
        return r_base * flute

    add_curved_tube(
        bm_t, uv_t, col_t, trunk_pts, trunk_radii, sides=8,
        cap_start=True, cap_end=False, color_fn=bark_col,
        uv_v_range=(0.0, 2.0), uv_u_repeat=2.0, buttress_fn=root_buttress, twist_rate=0.55
    )

    # 5 Organic curving primary boughs (graceful low-arching Lychee / Acacia mountain silhouette!)
    fork_top = trunk_pts[-1]
    bough_specs = [
        # (azimuth_deg, reach_r, tip_z, z_off, base_r, mid_bow_z)
        (  12, 3.70, 6.80, -0.15, 0.23, 0.75),
        (  86, 3.50, 7.65, -0.05, 0.22, 0.90),
        ( 164, 3.85, 6.45, -0.22, 0.24, 0.65),
        ( 238, 3.45, 7.25, -0.10, 0.21, 0.85),
        ( 310, 2.85, 8.65,  0.00, 0.21, 1.15),
    ]

    lobe_centers = []
    for az_deg, reach_r, tip_z, z_off, br, bow_z in bough_specs:
        az = math.radians(az_deg)
        dx, dy = math.cos(az), math.sin(az)
        # Sideways gnarl curve so boughs never look like stiff straight V-sticks!
        sx, sy = -dy, dx
        gnarl = rng.uniform(-0.55, 0.55)
        p0 = fork_top + Vector((dx * 0.08, dy * 0.08, z_off))
        p1 = fork_top + Vector((dx * reach_r * 0.34 + sx * gnarl, dy * reach_r * 0.34 + sy * gnarl, bow_z))
        p2 = fork_top + Vector((dx * reach_r * 0.76 - sx * gnarl * 0.4, dy * reach_r * 0.76 - sy * gnarl * 0.4, (tip_z - fork_top.z) * 0.82))
        p3 = fork_top + Vector((dx * reach_r, dy * reach_r, tip_z - fork_top.z))

        b_pts = eval_cubic_bezier(p0, p1, p2, p3, steps=5)
        b_rad = [br * (1.0 - 0.68 * (i / 5.0)) for i in range(6)]
        add_curved_tube(
            bm_t, uv_t, col_t, b_pts, b_rad, sides=5,
            cap_start=False, cap_end=True, color_fn=bark_col,
            uv_v_range=(0.0, 1.8), uv_u_repeat=1.2
        )
        # Lush lower-mid and outer-edge lobes wrap right around the bough!
        lobe_centers.append((b_pts[3] + Vector((0, 0, 0.45)), 2.25, 1.75))
        lobe_centers.append((p3 + Vector((0, 0, 0.35)), 2.40, 1.80))

        # 2 secondary limbs per bough
        for s_idx, side_sgn in enumerate((-1.0, 1.0)):
            mid_idx = 2 + s_idx
            sp0 = b_pts[mid_idx]
            sub_az = az + side_sgn * rng.uniform(0.58, 0.96)
            sdx, sdy = math.cos(sub_az), math.sin(sub_az)
            sub_len = rng.uniform(1.65, 2.25)
            dz = rng.uniform(0.75, 1.65)
            sp1 = sp0 + Vector((sdx * sub_len * 0.55, sdy * sub_len * 0.55, dz * 0.62))
            sp2 = sp0 + Vector((sdx * sub_len, sdy * sub_len, dz))
            s_pts = eval_cubic_bezier(sp0, sp0.lerp(sp1, 0.55), sp1, sp2, steps=3)
            s_rad = [b_rad[mid_idx] * 0.74 * (1.0 - 0.64 * (i / 3.0)) for i in range(4)]
            add_curved_tube(
                bm_t, uv_t, col_t, s_pts, s_rad, sides=4,
                cap_start=False, cap_end=True, color_fn=bark_col,
                uv_v_range=(0.0, 1.0), uv_u_repeat=1.0
            )
            lobe_centers.append((sp2 + Vector((0, 0, 0.25)), 1.95, 1.45))

    # Broad billowing upper dome lobes (gives full picturesque subtropical mountain umbrella!)
    lobe_centers.append((Vector((0.20, 0.15, 9.10)), 2.80, 1.85))
    lobe_centers.append((Vector((-1.15, 0.70, 8.20)), 2.35, 1.65))
    lobe_centers.append((Vector((1.05, -0.80, 7.90)), 2.25, 1.60))

    trunk_obj = finalize_bmesh_object(bm_t, "LHS_Mountain_Tree_Trunk", bark_mat)

    # --- 2) Lush Multi-Layered Deep Subtropical Canopy (~1,420 tris) ---
    bm_f = bmesh.new()
    uv_f = bm_f.loops.layers.uv.new("UVMap")
    col_f = bm_f.loops.layers.color.new("Color")

    crown_ctr = Vector((0.10, 0.05, 7.15))

    def canopy_col(p):
        h_norm = max(0.0, min(1.0, (p.z - 4.0) / 6.8))
        r_norm = min(1.0, (p - crown_ctr).length / 4.8)
        ao = 0.52 + 0.34 * h_norm + 0.22 * r_norm
        r_c = min(1.0, ao * (0.90 + 0.14 * h_norm))
        g_c = min(1.0, ao * (1.03 + 0.08 * h_norm))
        b_c = min(1.0, ao * (0.86 + 0.04 * (1.0 - h_norm)))
        return col_srgb(r_c, g_c, b_c)

    for idx_lobe, (l_ctr, l_rx, l_rz) in enumerate(lobe_centers):
        n_cards = 22 if l_rx >= 2.25 else 12
        for c_i in range(n_cards):
            u_fib = (c_i + 0.5) / n_cards
            phi = math.acos(1.0 - 1.78 * u_fib)
            theta = c_i * 2.39996323 + idx_lobe * 1.17 + rng.uniform(-0.22, 0.22)
            shell_r = rng.uniform(0.52, 1.04)

            dir_v = Vector((
                math.sin(phi) * math.cos(theta),
                math.sin(phi) * math.sin(theta),
                math.cos(phi) * 0.78 + 0.04,
            ))
            pos = l_ctr + Vector((dir_v.x * l_rx * shell_r, dir_v.y * l_rx * shell_r, dir_v.z * l_rz * shell_r))

            out_dir = (pos - crown_ctr)
            if out_dir.length < 0.2:
                out_dir = Vector((math.cos(theta), math.sin(theta), 0.5))
            fwd = (out_dir.normalized() + Vector((rng.uniform(-0.30, 0.30), rng.uniform(-0.30, 0.30), rng.uniform(-0.10, 0.32)))).normalized()
            up_d = Vector((rng.uniform(-0.24, 0.24), rng.uniform(-0.24, 0.24), 1.0)).normalized()

            card_w = rng.uniform(1.65, 2.25)
            card_l = rng.uniform(1.60, 2.20)
            use_sunlit = (pos.z > 7.8) or (pos.z > 6.8 and rng.random() < 0.45)
            u_rng = (0.51, 0.99) if use_sunlit else (0.01, 0.49)

            add_domed_leaf_card(
                bm_f, uv_f, col_f,
                origin=pos - fwd * (card_l * 0.36),
                fwd_dir=fwd, up_dir=up_d,
                width=card_w, length=card_l,
                arch_height=card_l * 0.16, droop=card_l * 0.14,
                u_range=u_rng, v_range=(0.03, 0.97),
                color_fn=canopy_col,
            )

    # Normalize exact height = 11.0 m, crown width = 9.5 m, preserving z = -0.80 m root skirt!
    max_z = max(v.co.z for v in bm_f.verts)
    if max_z > 0.1:
        scale_z = 11.0 / max_z
        for v in bm_f.verts:
            if v.co.z > 0.0:
                v.co.z *= scale_z
        for v in trunk_obj.data.vertices:
            if v.co.z > 0.0:
                v.co.z *= scale_z
        trunk_obj.data.update()

    xs = [v.co.x for v in bm_f.verts]
    ys = [v.co.y for v in bm_f.verts]
    cur_w = max(max(xs) - min(xs), max(ys) - min(ys))
    if cur_w > 0.1:
        scale_xy = 9.5 / cur_w
        for v in bm_f.verts:
            v.co.x *= scale_xy
            v.co.y *= scale_xy
        for v in trunk_obj.data.vertices:
            v.co.x *= scale_xy
            v.co.y *= scale_xy
        trunk_obj.data.update()

    # Clamp root skirt bottom to exact -0.80 m
    min_tz = min(v.co.z for v in trunk_obj.data.vertices)
    if min_tz < -0.05:
        sk = 0.80 / (-min_tz)
        for v in trunk_obj.data.vertices:
            if v.co.z < 0.0:
                v.co.z *= sk
        trunk_obj.data.update()

    canopy_obj = finalize_bmesh_object(
        bm_f, "LHS_Mountain_Tree_Canopy", canopy_mat,
        radial_normal_center=crown_ctr, radial_blend=0.68
    )
    return trunk_obj, canopy_obj


def main():
    args = parse_args(GLB_OUT)
    clear_scene()

    bark_alb, bark_norm, bark_rough = build_mountain_bark_textures()
    canopy_alb, canopy_norm, canopy_rough = build_mountain_canopy_atlas()
    bark_mat = create_pbr_material(
        "LHS_Mat_TreeBark", bark_alb, bark_norm, bark_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=1.15, sss_weight=0.0, specular_ior=0.35,
    )
    canopy_mat = create_pbr_material(
        "LHS_Mat_TreeCanopy", canopy_alb, canopy_norm, canopy_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.60, sss_weight=0.08, specular_ior=0.22,
    )

    tree_trunk, tree_canopy = build_mountain_tree(bark_mat, canopy_mat)
    objs = [tree_trunk, tree_canopy]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")

    export_forest_glb(objs, args.out)
    verify_glb(args.out)

if __name__ == "__main__":
    main()
