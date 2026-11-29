#!/usr/bin/env python3
"""Build atomic LHS_Kite_Swallow GLB asset (沙燕传统风筝)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/kitelawn/kite_swallow.glb")


def build_kite_swallow(mat_kites):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # Classic Beijing Sand-Swallow (沙燕/彩蝶) curved silhouette: wingspan 2.10 m (x in [-1.05, +1.05])
    half_span = 1.05

    def swallow_y_bounds(ax):
        """
        Return (y_back, y_front) for normalized lateral coordinate ax = |x| / half_span in [0, 1].
        Produces rounded swallow head at center, sweeping crescent wings, pinched waist, and forked tail!
        """
        # Front leading edge: rounded head bump at center + graceful arched crescent wing sweep
        head_bump = 0.26 * math.exp(-((ax / 0.20) ** 2.2))
        wing_le = 0.52 * math.cos(ax * 0.44 * math.pi) + 0.16 * math.sin(ax * math.pi)
        y_front = wing_le + head_bump

        # Rear trailing edge: forked swallowtail near ax=0.22, deeply scalloped inner waist, swept wingtip
        tail_fork = -0.78 * math.exp(-(((ax - 0.23) / 0.16) ** 2)) - 0.48 * math.exp(-((ax / 0.14) ** 2))
        wing_te = -0.14 - 0.18 * math.sin(ax * math.pi) + 0.26 * (ax ** 2.1)
        y_back = min(wing_te, tail_fork) if ax < 0.45 else wing_te
        # Smoothly pinch wingtip together at ax -> 1.0
        tip_blend = max(0.0, (ax - 0.82) / 0.18) ** 1.6
        tip_y = 0.14
        y_front = y_front * (1.0 - tip_blend) + tip_y * tip_blend
        y_back = y_back * (1.0 - tip_blend) + tip_y * tip_blend
        return y_back, y_front

    nu, nv = 22, 10
    grid = []
    for iv in range(nv + 1):
        tv = iv / float(nv)
        row = []
        for iu in range(nu + 1):
            tu = (iu / float(nu)) * 2.0 - 1.0  # -1..+1
            ax = abs(tu)
            yb, yf = swallow_y_bounds(ax)
            xv = tu * half_span
            yv = yb + tv * (yf - yb)
            # Sculpted swallow wing camber: arched upward across span + slight gull lift at tips
            zv = (
                0.13 * math.sin(ax * 0.85 * math.pi)
                + 0.055 * math.sin(tv * math.pi) * (1.0 - 0.35 * ax)
                - 0.03 * (1.0 - tv) * math.exp(-((ax / 0.35) ** 2))
            )
            row.append((bm.verts.new((xv, yv, zv)), xv, yv))
        grid.append(row)

    # Map Swallow sail cleanly into Q2 (u in [0.02, 0.48], v in [0.02, 0.48])
    def sw_uv(xv, yv):
        un = (xv / half_span) * 0.5 + 0.5
        vn = max(0.0, min(1.0, (yv + 0.82) / 1.62))
        return (0.02 + un * 0.46, 0.02 + vn * 0.46)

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
                        lp[uv_layer].uv = sw_uv(xv, yv)
                except ValueError:
                    pass

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)

    # Bamboo structural frame (curved leading-edge arch + twin cross-ribs + spine + bridle)
    uv_bamboo = (0.51, 0.57, 0.02, 0.48)
    uv_gold_lash = (0.955, 0.992, 0.05, 0.45)

    le_rib = []
    for k in range(17):
        tu = (k / 16.0) * 2.0 - 1.0
        ax = abs(tu)
        _, yf = swallow_y_bounds(ax)
        xv = tu * half_span
        zv = 0.13 * math.sin(ax * 0.85 * math.pi) - 0.012
        le_rib.append(Vector((xv, yf - 0.02, zv)))
    add_tube_along_points(bm, uv_layer, le_rib, 0.011, 6, uv_bamboo)

    # Lower wing diagonal bamboo spars
    for side in (-1.0, 1.0):
        add_tube_along_points(
            bm, uv_layer,
            [
                Vector((0.0, 0.25, 0.02)),
                Vector((side * 0.55, 0.05, 0.11)),
                Vector((side * 1.02, 0.14, 0.045)),
            ],
            0.009, 5, uv_bamboo,
        )
    # Central spine & bridle
    add_tube_along_points(
        bm, uv_layer,
        [Vector((0.0, 0.74, -0.005)), Vector((0.0, 0.15, 0.03)), Vector((0.0, -0.52, -0.025))],
        0.010, 5, uv_bamboo,
    )
    add_tube_along_points(
        bm, uv_layer,
        [Vector((-0.26, 0.34, 0.04)), Vector((0.0, 0.08, -0.24)), Vector((0.26, 0.34, 0.04))],
        0.005, 5, uv_gold_lash,
    )

    # Twin waving forked swallow ribbon tails (3.85 m each, starting from x = +-0.24, y = -0.76)
    uv_sw_rib = (0.865, 0.945, 0.02, 0.48)
    for side in (-1.0, 1.0):
        t_pts = []
        t_w = []
        n_t = 24
        for i in range(n_t):
            t = i / float(n_t - 1)
            xv = side * (0.24 + 0.20 * t) + 0.22 * math.sin(t * 2.6 * math.pi + side * 0.7) * (0.15 + 0.85 * t)
            yv = -0.76 - t * 3.85
            zv = -0.02 - 0.22 * (t ** 1.2) + 0.085 * math.sin(t * 3.2 * math.pi + side * 1.2) * t
            t_pts.append(Vector((xv, yv, zv)))
            t_w.append(0.090 * (1.0 - 0.42 * t))
        add_ribbon_strip(bm, uv_layer, t_pts, t_w, uv_sw_rib, twist_fn=lambda t, sd=side: 0.36 * sd * math.sin(t * 4.0))

        # 4 delicate gold/emerald butterfly bow tufts on each swallow tail
        for b_idx in range(4):
            frac = (b_idx + 1) / 5.0
            idx = min(n_t - 2, max(1, int(frac * (n_t - 1))))
            p = t_pts[idx]
            tang = (t_pts[idx + 1] - t_pts[idx - 1]).normalized()
            right = tang.cross(Vector((0.0, 0.0, 1.0))).normalized()
            nrm = right.cross(tang).normalized()
            v_sl = 0.05 + (b_idx % 3) * 0.14
            add_bow_tuft(
                bm, uv_layer, p, right, tang, nrm,
                span=0.18 - 0.04 * frac,
                chord=0.11 - 0.02 * frac,
                uv_rect=(0.87, 0.94, v_sl, v_sl + 0.11),
            )

    return finalize_bmesh_object(bm, "LHS_Kite_Swallow", mat_kites)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    img_kites = generate_kite_atlas()
    mat_kites = make_atlas_material(
        "Mat_LHS_Kites", img_kites, roughness=0.44, metallic=0.02, sheen=0.06, double_sided=True
    )
    obj = build_kite_swallow(mat_kites)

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
