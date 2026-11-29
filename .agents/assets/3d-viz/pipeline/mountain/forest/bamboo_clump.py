#!/usr/bin/env python3
"""Build atomic LHS_Bamboo_Clump GLB asset (岭南翠竹丛)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/forest/bamboo_clump.glb")


def build_bamboo_clump(culm_mat, leaf_mat):
    rng = random.Random(5209)

    bm_c = bmesh.new()
    uv_c = bm_c.loops.layers.uv.new("UVMap")
    col_c = bm_c.loops.layers.color.new("Color")

    bm_l = bmesh.new()
    uv_l = bm_l.loops.layers.uv.new("UVMap")
    col_l = bm_l.loops.layers.color.new("Color")

    def culm_col(p, fr):
        if p.z < 0.0:
            return col_srgb(0.45, 0.48, 0.36)
        ao = 0.72 + 0.28 * min(1.0, p.z / 3.8)
        return col_srgb(ao * 0.96, ao * 1.02, ao * 0.92)

    def bamboo_leaf_col(p):
        h_n = max(0.0, min(1.0, (p.z - 2.4) / 6.1))
        ao = 0.68 + 0.32 * h_n
        return col_srgb(min(1.0, ao * (0.94 + 0.08 * h_n)), min(1.0, ao * 1.04), min(1.0, ao * 0.88))

    # 8 gracefully arching segmented Mao Bamboo culms (lean_d creates poetic weeping arch!)
    culm_specs = [
        ( 0.04,  0.02,  25, 1.75, 8.50, 0.068, 9),
        (-0.24,  0.18, 148, 2.05, 8.15, 0.064, 9),
        ( 0.28, -0.16, 305, 1.95, 7.90, 0.062, 8),
        (-0.18, -0.32, 230, 2.35, 7.35, 0.058, 8),
        ( 0.42,  0.26,  62, 2.40, 7.10, 0.056, 8),
        (-0.48, -0.06, 192, 2.55, 6.55, 0.052, 7),
        ( 0.10,  0.46, 102, 2.25, 6.20, 0.050, 7),
        ( 0.36, -0.46, 345, 2.45, 5.55, 0.046, 6),
    ]

    for idx, (bx, by, az_deg, lean_d, h_m, r_base, n_int) in enumerate(culm_specs):
        az = math.radians(az_deg)
        dx, dy = math.cos(az), math.sin(az)

        p0 = Vector((bx, by, -0.45))
        p1 = Vector((bx + dx * lean_d * 0.08, by + dy * lean_d * 0.08, h_m * 0.38))
        p2 = Vector((bx + dx * lean_d * 0.40, by + dy * lean_d * 0.40, h_m * 0.82))
        p3 = Vector((bx + dx * lean_d, by + dy * lean_d, h_m * 0.96))

        def eval_culm(t):
            u = 1.0 - t
            return (u ** 3) * p0 + 3 * (u ** 2) * t * p1 + 3 * u * (t ** 2) * p2 + (t ** 3) * p3

        pts = []
        radii = []
        node_positions = []
        for k in range(n_int + 1):
            t_node = k / n_int
            r_here = r_base * (1.0 - 0.68 * (t_node ** 1.05))
            if k == 0:
                pts.append(eval_culm(0.0))
                radii.append(r_base * 1.15)
            else:
                t_prev = (k - 1) / n_int
                t_mid = 0.5 * (t_prev + t_node)
                r_mid = r_base * (1.0 - 0.68 * (t_mid ** 1.05))
                pts.append(eval_culm(t_mid))
                radii.append(r_mid * 0.94)

                p_node = eval_culm(t_node)
                pts.append(p_node)
                # Raised 3D bamboo nodal ring (+18% bulge)
                radii.append(r_here * (1.18 if k < n_int else 0.68))
                if p_node.z >= 2.35:
                    node_positions.append((p_node, t_node))

        # 4-sided smooth-shaded thin culm = ~960 tris total for all 8 culms + raised nodes!
        add_curved_tube(
            bm_c, uv_c, col_c, pts, radii, sides=4,
            cap_start=True, cap_end=True, color_fn=culm_col,
            uv_v_range=(0.0, n_int / 12.0), uv_u_repeat=1.0
        )

        # Lush layered feathery Alpha-Cutout bamboo leaf sprays (~720 tris!)
        for np_pos, t_n in node_positions:
            sprays_here = 4 if t_n > 0.68 else 3
            for s_k in range(sprays_here):
                sp_az = az + rng.uniform(-1.40, 1.40) + s_k * (2.0 * math.pi / sprays_here) * 0.72
                sdx, sdy = math.cos(sp_az), math.sin(sp_az)
                pitch = rng.uniform(-0.18, 0.34) if t_n < 0.88 else rng.uniform(0.04, 0.44)
                fwd = Vector((sdx * math.cos(pitch), sdy * math.cos(pitch), math.sin(pitch))).normalized()
                up_d = Vector((rng.uniform(-0.20, 0.20), rng.uniform(-0.20, 0.20), 1.0)).normalized()

                card_w = rng.uniform(1.10, 1.62) * (0.82 + 0.32 * (1.0 - abs(t_n - 0.74)))
                card_l = rng.uniform(1.22, 1.78) * (0.85 + 0.28 * (1.0 - abs(t_n - 0.70)))
                u_rng = (0.51, 0.99) if (t_n > 0.70 or rng.random() < 0.48) else (0.01, 0.49)

                add_domed_leaf_card(
                    bm_l, uv_l, col_l,
                    origin=np_pos - fwd * 0.14,
                    fwd_dir=fwd, up_dir=up_d,
                    width=card_w, length=card_l,
                    arch_height=card_l * 0.18, droop=card_l * 0.28,
                    u_range=u_rng, v_range=(0.02, 0.98),
                    color_fn=bamboo_leaf_col,
                )

    max_z = max(max(v.co.z for v in bm_c.verts), max(v.co.z for v in bm_l.verts))
    if max_z > 0.1:
        sc = 8.50 / max_z
        for v in bm_c.verts:
            if v.co.z > 0.0:
                v.co.z *= sc
        for v in bm_l.verts:
            if v.co.z > 0.0:
                v.co.z *= sc

    culms_obj = finalize_bmesh_object(bm_c, "LHS_Bamboo_Clump_Culms", culm_mat)
    leaves_obj = finalize_bmesh_object(
        bm_l, "LHS_Bamboo_Clump_Leaves", leaf_mat,
        radial_normal_center=Vector((0.0, 0.0, 5.4)), radial_blend=0.55
    )
    return culms_obj, leaves_obj


def main():
    args = parse_args(GLB_OUT)
    clear_scene()

    culm_alb, culm_norm, culm_rough = build_bamboo_culm_textures()
    bleaf_alb, bleaf_norm, bleaf_rough = build_bamboo_leaf_atlas()
    culm_mat = create_pbr_material(
        "LHS_Mat_BambooCulm", culm_alb, culm_norm, culm_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=0.95, sss_weight=0.04, specular_ior=0.48,
    )
    bleaf_mat = create_pbr_material(
        "LHS_Mat_BambooLeaf", bleaf_alb, bleaf_norm, bleaf_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.52, sss_weight=0.10, specular_ior=0.22,
    )

    bamboo_culms, bamboo_leaves = build_bamboo_clump(culm_mat, bleaf_mat)
    objs = [bamboo_culms, bamboo_leaves]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")

    export_forest_glb(objs, args.out)
    verify_glb(args.out)

if __name__ == "__main__":
    main()
