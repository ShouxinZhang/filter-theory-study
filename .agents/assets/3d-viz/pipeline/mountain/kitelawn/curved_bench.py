#!/usr/bin/env python3
"""Build atomic LHS_Curved_Bench GLB asset (草坪弧形景观长椅)."""

import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
import numpy as np

from _common import (
    TASK_DIR,
    add_bow_tuft,
    add_box_uv,
    add_ribbon_strip,
    add_tube_along_points,
    clear_scene,
    export_glb,
    finalize_bmesh_object,
    generate_bench_atlases,
    generate_kite_atlas,
    generate_pergola_atlases,
    make_atlas_material,
    parse_args,
    set_faces_box_uv,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/kitelawn/curved_bench.glb")


def build_curved_bench(mat_bench):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # UV atlas quadrants for Bench:
    uv_granite_pol = (0.02, 0.48, 0.52, 0.98)
    uv_teak = (0.52, 0.98, 0.52, 0.98)
    uv_granite_base = (0.02, 0.48, 0.02, 0.48)
    uv_steel = (0.52, 0.98, 0.02, 0.48)

    # Gentle Shenzhen park curved bench:
    #   Chord length = 3.60 m (x in [-1.80, +1.80]), radius R = 4.65 m, sweep +-22.8 deg
    #   Center of arc circle at (0, +R, 0) so the bench opens gracefully toward +Y (front view!)
    #   and its center sits cleanly at (0, 0, 0) on the ground!
    R_mid = 4.65
    half_ang = math.asin(1.80 / R_mid)  # ~0.397 rad (~22.76 deg), chord = 3.60 m exactly!
    n_arc = 18

    def build_curved_extrusion(r_in, r_out, z_bot, z_top, ang0, ang1, segs, uv_r, uv_scale=0.55):
        """Sweep a solid curved rectangular cross-section between radii r_in..r_out and z_bot..z_top."""
        rings = []
        for i in range(segs + 1):
            a = ang0 + (i / float(segs)) * (ang1 - ang0)
            sa, ca = math.sin(a), math.cos(a)
            # Circle centered at (0, +R_mid, 0), bench sits along the southern arc (y = R_mid - r * cos(a))
            p_ib = Vector((r_in * sa, R_mid - r_in * ca, z_bot))
            p_ob = Vector((r_out * sa, R_mid - r_out * ca, z_bot))
            p_ot = Vector((r_out * sa, R_mid - r_out * ca, z_top))
            p_it = Vector((r_in * sa, R_mid - r_in * ca, z_top))
            rings.append([bm.verts.new(p_ib), bm.verts.new(p_ob), bm.verts.new(p_ot), bm.verts.new(p_it)])

        faces = []
        u0_r, u1_r, v0_r, v1_r = uv_r
        pad_u = (u1_r - u0_r) * 0.04
        pad_v = (v1_r - v0_r) * 0.04
        ua0, ua1 = u0_r + pad_u, u1_r - pad_u
        va0, va1 = v0_r + pad_v, v1_r - pad_v
        for i in range(segs):
            r0, r1 = rings[i], rings[i + 1]
            t0 = i / float(segs)
            t1 = (i + 1) / float(segs)
            # Ping-pong smooth arc UV along bench length (zero vertical facet seams!)
            su0 = abs(((t0 * 2.0) % 2.0) - 1.0)
            su1 = abs(((t1 * 2.0) % 2.0) - 1.0)
            u_a = ua0 + su0 * (ua1 - ua0)
            u_b = ua0 + su1 * (ua1 - ua0)
            for k in range(4):
                kn = (k + 1) % 4
                f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
                f.smooth = (k in (0, 2))
                for lp, uv in zip(f.loops, [(u_a, va0), (u_a, va1), (u_b, va1), (u_b, va0)]):
                    lp[uv_layer].uv = uv
                faces.append(f)
        # End caps
        f_start = bm.faces.new((rings[0][3], rings[0][2], rings[0][1], rings[0][0]))
        f_end = bm.faces.new((rings[-1][0], rings[-1][1], rings[-1][2], rings[-1][3]))
        for f in (f_start, f_end):
            f.smooth = False
            for lp, uv in zip(f.loops, [(ua0, va0), (ua1, va0), (ua1, va1), (ua0, va1)]):
                lp[uv_layer].uv = uv
        faces.extend([f_start, f_end])
        return faces

    # 1. Deep granite buried footing & recessed shadow-reveal base (z: -0.60 .. +0.10 m)
    build_curved_extrusion(R_mid - 0.24, R_mid + 0.24, -0.60, 0.10, -half_ang * 0.96, half_ang * 0.96, n_arc, uv_granite_base, 0.5)

    # 2. Main sculpted polished Lingnan granite bench body (z: +0.10 .. +0.43 m, depth 0.62 m)
    build_curved_extrusion(R_mid - 0.31, R_mid + 0.31, 0.10, 0.43, -half_ang, half_ang, n_arc, uv_granite_pol, 0.55)

    # 3. Raised chamfered polished granite end-cheeks / armrests at both ends (z: +0.42 .. +0.51 m)
    cap_span = 0.045
    build_curved_extrusion(R_mid - 0.32, R_mid + 0.32, 0.42, 0.51, -half_ang, -half_ang + cap_span, 3, uv_granite_pol, 0.6)
    build_curved_extrusion(R_mid - 0.32, R_mid + 0.32, 0.42, 0.51, half_ang - cap_span, half_ang, 3, uv_granite_pol, 0.6)

    # 4. 6 warm contoured oiled Burmese teak longitudinal seat slats (z: +0.44 .. +0.495 m)
    slat_ang0 = -half_ang + cap_span + 0.008
    slat_ang1 = half_ang - cap_span - 0.008
    n_slats = 6
    for s_idx in range(n_slats):
        f = (s_idx + 0.5) / float(n_slats)
        r_c = (R_mid - 0.275) + f * 0.55
        # Subtle ergonomic contour (front lip slightly higher, rear dips 1 cm)
        z_lift = 0.010 * math.sin(f * math.pi)
        build_curved_extrusion(r_c - 0.036, r_c + 0.036, 0.435 + z_lift, 0.490 + z_lift, slat_ang0, slat_ang1, n_arc, uv_teak, 0.7)

    # 5. Sleek reclined teak backrest along central 78% arc (z: +0.62 .. +0.86 m) + 4 dark steel brackets
    back_ang0 = -half_ang * 0.78
    back_ang1 = half_ang * 0.78
    for b_idx in range(3):
        z_b = 0.61 + b_idx * 0.095
        r_b = R_mid + 0.31 + b_idx * 0.045  # gentle ergonomic 14-deg recline toward -Y (rear)
        build_curved_extrusion(r_b - 0.022, r_b + 0.022, z_b, z_b + 0.068, back_ang0, back_ang1, 14, uv_teak, 0.7)

    # 4 curved brushed charcoal-steel backrest brackets anchored cleanly into granite top
    for k in range(4):
        a = back_ang0 + (k / 3.0) * (back_ang1 - back_ang0)
        sa, ca = math.sin(a), math.cos(a)
        pts_brk = [
            Vector(((R_mid + 0.24) * sa, R_mid - (R_mid + 0.24) * ca, 0.42)),
            Vector(((R_mid + 0.30) * sa, R_mid - (R_mid + 0.30) * ca, 0.55)),
            Vector(((R_mid + 0.36) * sa, R_mid - (R_mid + 0.36) * ca, 0.69)),
            Vector(((R_mid + 0.42) * sa, R_mid - (R_mid + 0.42) * ca, 0.85)),
        ]
        add_tube_along_points(bm, uv_layer, pts_brk, 0.020, 6, uv_steel)

    return finalize_bmesh_object(bm, "LHS_Curved_Bench", mat_bench)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    img_bench_alb, img_bench_rgh = generate_bench_atlases()
    mat_bench = make_atlas_material(
        "Mat_LHS_Bench", img_bench_alb, img_rough=img_bench_rgh, metallic=0.10, double_sided=False
    )
    obj = build_curved_bench(mat_bench)

    obj.data.calc_loop_triangles()
    tris = len(obj.data.loop_triangles)
    xs = [v.co.x for v in obj.data.vertices]
    ys = [v.co.y for v in obj.data.vertices]
    zs = [v.co.z for v in obj.data.vertices]
    print(
        f"[ASSET] {obj.name:18s}: {tris:6,d} tris | "
        f"X=[{min(xs):6.2f},{max(xs):6.2f}] ({max(xs)-min(xs):5.2f}m) | "
        f"Y=[{min(ys):6.2f},{max(ys):6.2f}] ({max(ys)-min(ys):5.2f}m) | "
        f"Z=[{min(zs):6.2f},{max(zs):6.2f}] ({max(zs)-min(zs):5.2f}m)"
    )

    export_glb(args.out)


if __name__ == "__main__":
    main()
