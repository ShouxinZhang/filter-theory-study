#!/usr/bin/env python3
"""Build atomic LHS_Fern_Cluster GLB asset (林下蕨类丛)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/forest/fern_cluster.glb")


def build_fern_cluster(fern_mat):
    rng = random.Random(5409)
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    col_layer = bm.loops.layers.color.new("Color")

    def add_open_fountain_frond(az, length, width, peak_h, tip_h, z_base, u_range, tint_rgb, segs=4):
        """
        Build an authentic open radial fountain-arching 3D V-folded tropical fern frond
        (segs*4 = 16 tris): rises gracefully outward from the ground rosette and sweeps
        open with gently weeping tips ABOVE ground (never diving underground like a skirt!).
        """
        dx, dy = math.cos(az), math.sin(az)
        sx, sy = -dy, dx
        u0, u1 = u_range
        um = 0.5 * (u0 + u1)

        # Quadratic Bezier profile in (r, z): starts at (0.04, z_base), arches up to peak, opens out to tip!
        r0, z0 = 0.03, z_base
        r1, z1 = length * 0.46, peak_h * 1.32
        r2, z2 = length, tip_h

        stations = []
        for i in range(segs + 1):
            t = i / segs
            u = 1.0 - t
            r_horiz = (u * u) * r0 + 2.0 * u * t * r1 + (t * t) * r2
            z_h = (u * u) * z0 + 2.0 * u * t * z1 + (t * t) * z2

            w_scale = 0.62 + 0.52 * math.sin(math.pi * (t ** 0.72))
            hw = width * 0.5 * w_scale
            v_fold = width * 0.12 * w_scale  # crisp botanical V-groove along rachis

            cx = dx * r_horiz
            cy = dy * r_horiz
            v_l = bm.verts.new(Vector((cx - sx * hw, cy - sy * hw, z_h + v_fold)))
            v_m = bm.verts.new(Vector((cx, cy, z_h)))
            v_r = bm.verts.new(Vector((cx + sx * hw, cy + sy * hw, z_h + v_fold)))
            stations.append((v_l, v_m, v_r, t))

        for i in range(segs):
            l0, m0, r0_v, t0 = stations[i]
            l1, m1, r1_v, t1 = stations[i + 1]
            va = 0.02 + 0.95 * t0
            vb = 0.02 + 0.95 * t1
            quads = [
                ((l0, m0, m1, l1), ((u0, va), (um, va), (um, vb), (u0, vb)), (t0, t0, t1, t1)),
                ((m0, r0_v, r1_v, m1), ((um, va), (u1, va), (u1, vb), (um, vb)), (t0, t0, t1, t1)),
            ]
            for verts, uvs, ts in quads:
                try:
                    f = bm.faces.new(verts)
                except ValueError:
                    continue
                f.smooth = True
                for loop, uv, tf in zip(f.loops, uvs, ts):
                    loop[uv_layer].uv = uv
                    # Rosette base AO -> bright sunlit arching fern fronds!
                    ao = 0.68 + 0.36 * (tf ** 0.75)
                    loop[col_layer] = col_srgb(
                        min(1.0, tint_rgb[0] * ao),
                        min(1.0, tint_rgb[1] * ao),
                        min(1.0, tint_rgb[2] * ao),
                    )

    # Tier 1 (Outer Spreading Mature Sword/Alsophila Fern Fronds): 11 fronds (176 tris)
    for k in range(11):
        az = (2.0 * math.pi * k / 11.0) + rng.uniform(-0.15, 0.15)
        add_open_fountain_frond(
            az=az,
            length=rng.uniform(0.84, 0.96),
            width=rng.uniform(0.36, 0.46),
            peak_h=rng.uniform(0.38, 0.50),
            tip_h=rng.uniform(0.14, 0.28),
            z_base=-0.10,
            u_range=(0.02, 0.54),
            tint_rgb=(0.94, 1.02, 0.90),
            segs=4,
        )

    # Tier 2 (Mid Ascending Tropical Fern Fronds): 7 fronds (112 tris)
    for k in range(7):
        az = (2.0 * math.pi * (k + 0.45) / 7.0) + rng.uniform(-0.18, 0.18)
        add_open_fountain_frond(
            az=az,
            length=rng.uniform(0.72, 0.86),
            width=rng.uniform(0.34, 0.42),
            peak_h=rng.uniform(0.68, 0.82),
            tip_h=rng.uniform(0.46, 0.62),
            z_base=-0.06,
            u_range=(0.02, 0.54),
            tint_rgb=(1.00, 1.08, 0.92),
            segs=4,
        )

    # Tier 3 (Tall Graceful Arching Miscanthus / Silvergrass Blades): 6 sprays (96 tris)
    for k in range(6):
        az = (2.0 * math.pi * (k + 0.20) / 6.0) + rng.uniform(-0.22, 0.22)
        add_open_fountain_frond(
            az=az,
            length=rng.uniform(0.68, 0.84),
            width=rng.uniform(0.28, 0.36),
            peak_h=rng.uniform(0.92, 1.10),
            tip_h=rng.uniform(0.74, 0.92),
            z_base=-0.10,
            u_range=(0.58, 0.98),
            tint_rgb=(1.04, 1.02, 0.92),
            segs=4,
        )

    # Tier 4 (Inner Bright Young Chartreuse Crown Fronds): 4 fronds (64 tris)
    for k in range(4):
        az = (2.0 * math.pi * k / 4.0) + rng.uniform(-0.22, 0.22)
        add_open_fountain_frond(
            az=az,
            length=rng.uniform(0.42, 0.54),
            width=rng.uniform(0.25, 0.32),
            peak_h=rng.uniform(0.56, 0.68),
            tip_h=rng.uniform(0.48, 0.62),
            z_base=-0.04,
            u_range=(0.02, 0.54),
            tint_rgb=(1.08, 1.14, 0.92),
            segs=4,
        )

    # Normalize exact footprint: 1.80 m wide x 1.10 m tall, preserving subtle -0.10 m root anchor!
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    max_w = max(max(xs) - min(xs), max(ys) - min(ys))
    max_z = max(v.co.z for v in bm.verts)
    if max_w > 0.1:
        sxy = 1.80 / max_w
        for v in bm.verts:
            v.co.x *= sxy
            v.co.y *= sxy
    if max_z > 0.1:
        sz = 1.10 / max_z
        for v in bm.verts:
            if v.co.z > 0.0:
                v.co.z *= sz

    fern_obj = finalize_bmesh_object(
        bm, "LHS_Fern_Cluster", fern_mat,
        radial_normal_center=Vector((0.0, 0.0, 0.18)), radial_blend=0.45
    )
    return fern_obj


def main():
    args = parse_args(GLB_OUT)
    clear_scene()

    fern_alb, fern_norm, fern_rough = build_fern_miscanthus_atlas()
    fern_mat = create_pbr_material(
        "LHS_Mat_FernCluster", fern_alb, fern_norm, fern_rough,
        use_vertex_color=True, double_sided=True, alpha_cutoff=0.45,
        normal_strength=0.55, sss_weight=0.08, specular_ior=0.22,
    )

    fern_cluster = build_fern_cluster(fern_mat)
    objs = [fern_cluster]
    stats = report_mesh_stats(objs)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")

    export_forest_glb(objs, args.out)
    verify_glb(args.out)

if __name__ == "__main__":
    main()
