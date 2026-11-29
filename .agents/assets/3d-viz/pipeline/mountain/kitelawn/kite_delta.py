#!/usr/bin/env python3
"""Build atomic LHS_Kite_Delta GLB asset (三角特技彩鸢)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/kitelawn/kite_delta.glb")


def build_kite_delta(mat_kites):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # Wingspan = 2.60 m (x in [-1.30, +1.30]), nose y = +0.88 m, trailing edge y = -0.62 m
    half_span = 1.30
    y_nose = 0.88
    y_trail = -0.62

    nu, nv = 12, 8
    grid = []
    for iv in range(nv + 1):
        tv = iv / float(nv)  # 0 at trailing edge, 1 at nose
        # Subtle swallow-swept delta trailing cutout in middle
        row = []
        for iu in range(nu + 1):
            tu = (iu / float(nu)) * 2.0 - 1.0  # -1..+1
            atu = abs(tu)
            # Local trailing y curves slightly forward near center & back at outer tips
            y_tr_local = y_trail + 0.14 * (1.0 - atu) ** 1.6
            # Leading edge sweeps linearly from nose to wingtips
            y_le_local = y_nose - atu * (y_nose - y_trail)
            y_val = y_tr_local + tv * (y_le_local - y_tr_local)
            # Wingtip slightly tapered near nose
            x_val = tu * half_span * (1.0 - 0.995 * tv * (1.0 - 0.02)) if False else tu * half_span * (1.0 - tv * 0.998)
            # Correct swept delta planform: x_max at given y
            x_val = tu * half_span * max(0.0, 1.0 - tv)
            y_val = y_trail + 0.16 * (1.0 - abs(x_val) / half_span) ** 1.5 * (1.0 - tv) + tv * (y_nose - y_trail)

            # 3D aerodynamic reflex camber + swept anhedral/dihedral gull wing curve
            ax = abs(x_val) / half_span
            camber_z = 0.14 * (ax ** 1.35) + 0.065 * math.sin(tv * math.pi) * (1.0 - 0.4 * ax)
            row.append((bm.verts.new((x_val, y_val, camber_z)), x_val, y_val))
        grid.append(row)

    # Map Delta sail cleanly into Q1 (u in [0.52, 0.98], v in [0.52, 0.98])
    def delta_uv(xv, yv):
        un = (xv / half_span) * 0.5 + 0.5
        vn = max(0.0, min(1.0, (yv - y_trail) / (y_nose - y_trail)))
        return (0.52 + un * 0.46, 0.52 + vn * 0.46)

    for iv in range(nv):
        for iu in range(nu):
            quad = [grid[iv][iu], grid[iv][iu + 1], grid[iv + 1][iu + 1], grid[iv + 1][iu]]
            uniq = []
            for item in quad:
                if not uniq or (item[0].co - uniq[-1][0].co).length > 1e-4:
                    uniq.append(item)
            if len(uniq) >= 3 and (uniq[0][0].co - uniq[-1][0].co).length < 1e-4:
                uniq.pop()
            if len(uniq) >= 3:
                try:
                    f = bm.faces.new([q[0] for q in uniq])
                    f.smooth = True
                    for lp, (_, xv, yv) in zip(f.loops, uniq):
                        lp[uv_layer].uv = delta_uv(xv, yv)
                except ValueError:
                    pass

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)

    # Sculpted vertical triangular stabilizer keel underneath (x=0, z down to -0.40 m)
    k0 = bm.verts.new((0.0, y_nose - 0.12, 0.02))
    k1 = bm.verts.new((0.0, y_trail + 0.22, 0.02))
    k2 = bm.verts.new((0.0, 0.10, -0.40))
    f_keel = bm.faces.new((k0, k1, k2))
    f_keel.smooth = False
    for lp, uv in zip(f_keel.loops, [(0.75, 0.94), (0.75, 0.56), (0.86, 0.72)]):
        lp[uv_layer].uv = uv

    # Carbon-fiber leading-edge spars, spine spar & transverse spreader bar
    uv_carbon = (0.59, 0.65, 0.02, 0.48)
    for side in (-1.0, 1.0):
        le_pts = []
        for k in range(9):
            t = k / 8.0
            xv = side * half_span * t
            yv = y_nose - t * (y_nose - y_trail)
            zv = 0.14 * (t ** 1.35) - 0.012
            le_pts.append(Vector((xv, yv, zv)))
        add_tube_along_points(bm, uv_layer, le_pts, 0.012, 6, uv_carbon)

    # Center spine & transverse spreader rod
    add_tube_along_points(
        bm, uv_layer,
        [Vector((0.0, y_nose - 0.02, 0.0)), Vector((0.0, 0.14, 0.045)), Vector((0.0, y_trail + 0.16, -0.01))],
        0.012, 6, uv_carbon,
    )
    add_tube_along_points(
        bm, uv_layer,
        [Vector((-0.92, -0.14, 0.085)), Vector((0.0, -0.14, 0.025)), Vector((0.92, -0.14, 0.085))],
        0.010, 6, uv_carbon,
    )

    # Twin long flowing wingtip streamers (4.10 m each!) + vibrant orange center accent tail (2.4 m)
    uv_stream = (0.77, 0.85, 0.02, 0.48)
    for side in (-1.0, 1.0):
        s_pts = []
        s_w = []
        n_s = 24
        for i in range(n_s):
            t = i / float(n_s - 1)
            xv = side * (half_span * 0.88) + 0.22 * math.sin(t * 2.5 * math.pi + side * 0.9) * (0.15 + 0.85 * t)
            yv = y_trail - t * 4.10
            zv = 0.12 * (1.0 - t) - 0.22 * (t ** 1.2) + 0.08 * math.cos(t * 3.0 * math.pi + side) * t
            s_pts.append(Vector((xv, yv, zv)))
            s_w.append(0.11 * (1.0 - 0.55 * t))
        add_ribbon_strip(bm, uv_layer, s_pts, s_w, uv_stream, twist_fn=lambda t, sd=side: 0.4 * sd * math.sin(t * 3.8))

    # Central tapered orange accent streamer
    c_pts = []
    c_w = []
    for i in range(16):
        t = i / 15.0
        xv = 0.14 * math.sin(t * 2.2 * math.pi) * t
        yv = (y_trail + 0.14) - t * 2.45
        zv = -0.01 - 0.18 * t + 0.05 * math.sin(t * 3.4 * math.pi) * t
        c_pts.append(Vector((xv, yv, zv)))
        c_w.append(0.08 * (1.0 - 0.60 * t))
    add_ribbon_strip(bm, uv_layer, c_pts, c_w, (0.77, 0.85, 0.16, 0.34), twist_fn=lambda t: 0.25 * math.sin(t * 4.0))

    return finalize_bmesh_object(bm, "LHS_Kite_Delta", mat_kites)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    img_kites = generate_kite_atlas()
    mat_kites = make_atlas_material(
        "Mat_LHS_Kites", img_kites, roughness=0.44, metallic=0.02, sheen=0.06, double_sided=True
    )
    obj = build_kite_delta(mat_kites)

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
