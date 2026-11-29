#!/usr/bin/env python3
"""Build atomic LHS_Granite_Outcrop GLB asset (苔藓花岗岩巨石)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/forest/granite_outcrop.glb")


def build_granite_outcrop(granite_mat):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    def sculpt_crag(center, radii, yaw, tilt_x, tilt_y, subdiv=2, seed=0):
        """
        Sculpt a bold angular faceted Lingnan granite crag with crisp fracture planes,
        flat weathered table-ledge crests (not round egg domes!), and deep -1.40 m skirt.
        """
        lrng = random.Random(seed)
        tmp = bmesh.new()
        bmesh.ops.create_icosphere(tmp, subdivisions=subdiv, radius=1.0)

        # Deterministic slanted geological cleavage planes (top shelf + crisp steep walls!)
        planes = [
            (Vector((0.18, -0.14, 0.97)).normalized(), 0.72),   # Slanted weathered granite top ledge!
            (Vector((-0.82, 0.35, 0.45)).normalized(), 0.74),   # Steep NW cliff facet
            (Vector((0.78, -0.45, 0.42)).normalized(), 0.74),   # Steep SE cliff facet
            (Vector((0.15, -0.94, 0.28)).normalized(), 0.72),   # Crisp front shear face
            (Vector((-0.25, 0.92, 0.30)).normalized(), 0.75),   # Rear fracture plane
        ]
        for _ in range(6):
            n = Vector((lrng.uniform(-1, 1), lrng.uniform(-1, 1), lrng.uniform(-0.15, 0.85))).normalized()
            d = lrng.uniform(0.68, 0.86)
            planes.append((n, d))

        rot_m = Euler((tilt_x, tilt_y, yaw), "XYZ").to_matrix()

        for v in tmp.verts:
            p = v.co.copy()
            # Strong planar cleavage clipping creates authentic angular Lingnan boulders!
            for n, d in planes:
                proj = p.dot(n)
                if proj > d:
                    p -= n * ((proj - d) * 0.90)

            # Stepped horizontal bedding cracks + angular rock roughness
            ledge = 0.065 * math.sin(p.z * 6.8 + p.x * 2.4)
            j_ang = math.sin(p.x * 4.5 + seed) * math.cos(p.y * 5.2 - seed)
            p.x *= 1.0 + 0.11 * j_ang + ledge
            p.y *= 1.0 - 0.09 * j_ang
            p.z *= 1.0 + 0.05 * math.sin(p.x * 3.8 + p.y * 3.4)

            p = Vector((p.x * radii[0], p.y * radii[1], p.z * radii[2]))
            p = rot_m @ p + center

            # Deep solid embedded mountain-cliff skirt (-1.40 m) flaring slightly outward
            if p.z < 0.08:
                depth_t = min(1.0, (0.08 - p.z) / max(0.5, radii[2]))
                p.z = -1.40 * (0.45 + 0.55 * depth_t)
                rel_xy = Vector((p.x - center.x, p.y - center.y, 0.0))
                p.x += rel_xy.x * (0.14 * depth_t)
                p.y += rel_xy.y * (0.14 * depth_t)

            v.co = p

        v_map = {}
        for v in tmp.verts:
            v_map[v.index] = bm.verts.new(v.co)
        for f in tmp.faces:
            try:
                nf = bm.faces.new([v_map[v.index] for v in f.verts])
                nf.smooth = False  # Crisp faceted geological granite cleavage!
            except ValueError:
                pass
        tmp.free()

    # 4 interlocking blocky Lingnan granite crags (320 + 80 + 80 + 80 = 560 tris!)
    sculpt_crag(
        center=Vector((-0.25, 0.15, 1.38)),
        radii=(2.05, 1.62, 1.95),
        yaw=0.26, tilt_x=0.08, tilt_y=-0.10, subdiv=3, seed=701
    )
    sculpt_crag(
        center=Vector((1.48, -0.32, 0.85)),
        radii=(1.38, 1.20, 1.32),
        yaw=-0.72, tilt_x=-0.12, tilt_y=0.14, subdiv=2, seed=709
    )
    sculpt_crag(
        center=Vector((-1.55, -0.45, 0.52)),
        radii=(1.28, 1.08, 0.98),
        yaw=1.12, tilt_x=0.10, tilt_y=0.06, subdiv=2, seed=719
    )
    sculpt_crag(
        center=Vector((0.32, 0.98, 0.78)),
        radii=(1.32, 1.05, 1.24),
        yaw=2.25, tilt_x=-0.08, tilt_y=-0.12, subdiv=2, seed=733
    )

    bm.normal_update()

    # Exact dimensional normalization: 4.80 x 3.60 x 3.20 m above ground, -1.40 m deep skirt!
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    wx = max(xs) - min(xs)
    wy = max(ys) - min(ys)
    max_z = max(v.co.z for v in bm.verts)
    min_z = min(v.co.z for v in bm.verts)

    sx = 4.80 / max(wx, 1e-4)
    sy = 3.60 / max(wy, 1e-4)
    sz_pos = 3.20 / max(max_z, 1e-4)
    sz_neg = 1.40 / max(-min_z, 1e-4)

    for v in bm.verts:
        v.co.x = (v.co.x - cx) * sx
        v.co.y = (v.co.y - cy) * sy
        if v.co.z >= 0.0:
            v.co.z *= sz_pos
        else:
            v.co.z *= sz_neg

    bm.normal_update()

    # Crisp Unstretched Planar UV Projection into 2-Panel Granite + Moss-Top Atlas!
    for f in bm.faces:
        fn = f.normal
        fc = f.calc_center_median()
        # Top mossy shelves: upward-facing ledges above ground (fn.z > 0.54 and z > 0.35)
        is_moss_top = (fn.z > 0.54) and (fc.z > 0.35)

        # Build crisp orthonormal tangent frame on the facet for ZERO texture stretching!
        ref_up = Vector((0.0, 0.0, 1.0)) if abs(fn.z) < 0.85 else Vector((1.0, 0.0, 0.0))
        tang = fn.cross(ref_up).normalized()
        bitang = fn.cross(tang).normalized()

        # Project face verts locally so every facet fits cleanly inside its panel without crossing U=0.5!
        us = [loop.vert.co.dot(tang) * 0.14 for loop in f.loops]
        vs = [loop.vert.co.dot(bitang) * 0.24 for loop in f.loops]
        u_mean = sum(us) / len(us)
        u_center = 0.75 if is_moss_top else 0.25

        for loop, u_raw, v_raw in zip(f.loops, us, vs):
            p = loop.vert.co
            # Center inside panel [0.03..0.47] (granite) or [0.53..0.97] (moss-top), V wraps seamlessly!
            u_local = u_center + max(-0.21, min(0.21, (u_raw - u_mean) + 0.06 * math.sin(fc.x + fc.y)))
            v_local = v_raw
            loop[uv_layer].uv = (u_local, v_local)

            # Deep ground-contact & crevice AO
            h_ao = 0.48 if p.z < -0.15 else (0.72 + 0.28 * min(1.0, max(0.0, p.z) / 2.2))
            c = min(1.0, h_ao * (0.94 + 0.08 * max(0.0, fn.z)))
            loop[col_layer] = col_srgb(c, c, c * 0.98)

    outcrop_obj = finalize_bmesh_object(bm, "LHS_Granite_Outcrop", granite_mat)
    return outcrop_obj


def main():
    args = parse_args(GLB_OUT)
    clear_scene()

    gran_alb, gran_norm, gran_rough = build_granite_moss_textures()
    granite_mat = create_pbr_material(
        "LHS_Mat_GraniteMoss", gran_alb, gran_norm, gran_rough,
        use_vertex_color=True, double_sided=False, alpha_cutoff=None,
        normal_strength=1.35, sss_weight=0.0, specular_ior=0.36,
    )

    granite_outcrop = build_granite_outcrop(granite_mat)
    objs = [granite_outcrop]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")

    export_forest_glb(objs, args.out)
    verify_glb(args.out)

if __name__ == "__main__":
    main()
