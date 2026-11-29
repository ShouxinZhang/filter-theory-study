#!/usr/bin/env python3
"""Build atomic LHS_Kite_Diamond GLB asset (经典菱形风筝)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/kitelawn/kite_diamond.glb")


def build_kite_diamond(mat_kites):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # Sail parameters: span = 1.80 m (x in [-0.90, +0.90]), nose = +0.95 m, tail = -1.22 m, crossbar y = +0.22 m
    half_span = 0.90
    y_nose = 0.95
    y_cross = 0.22
    y_tail = -1.22

    # Build sculpted 3D cambered diamond sail grid (subdivided so dihedral bow & wind belly look real!)
    nu, nv = 8, 10
    grid = []
    for iv in range(nv + 1):
        tv = iv / float(nv)  # 0 at tail, 1 at nose
        # Local y from tail to nose
        y_val = y_tail + tv * (y_nose - y_tail)
        # Diamond half-width at this y
        if y_val >= y_cross:
            w_frac = max(0.0, (y_nose - y_val) / (y_nose - y_cross))
        else:
            w_frac = max(0.0, (y_val - y_tail) / (y_cross - y_tail))
        row = []
        for iu in range(nu + 1):
            tu = (iu / float(nu)) * 2.0 - 1.0  # -1..+1
            x_val = tu * half_span * w_frac
            # Authentic aerodynamic dihedral bow: wings curve slightly back & up toward tips, gentle belly camber
            dihedral_z = 0.11 * (abs(x_val) / half_span) ** 1.35 + 0.045 * (1.0 - tu * tu) * w_frac
            # Slight nose/tail flex
            spine_z = -0.04 * ((y_val - y_cross) / 1.44) ** 2
            z_val = dihedral_z + spine_z
            row.append((bm.verts.new((x_val, y_val, z_val)), x_val, y_val))
        grid.append(row)

    # Map Diamond sail cleanly into Q0 (u in [0.02, 0.48], v in [0.52, 0.98])
    def sail_uv(x_v, y_v):
        u_n = (x_v / half_span) * 0.5 + 0.5
        v_n = (y_v - y_tail) / (y_nose - y_tail)
        return (0.02 + u_n * 0.46, 0.52 + v_n * 0.46)

    for iv in range(nv):
        for iu in range(nu):
            v00, x00, y00 = grid[iv][iu]
            v10, x10, y10 = grid[iv][iu + 1]
            v11, x11, y11 = grid[iv + 1][iu + 1]
            v01, x01, y01 = grid[iv + 1][iu]
            # Collapse degenerate triangles cleanly at exact nose & tail tips
            pts_idx = []
            for vtx, xv, yv in [(v00, x00, y00), (v10, x10, y10), (v11, x11, y11), (v01, x01, y01)]:
                if not pts_idx or (vtx.co - pts_idx[-1][0].co).length > 1e-4:
                    pts_idx.append((vtx, xv, yv))
            if len(pts_idx) >= 3:
                if (pts_idx[0][0].co - pts_idx[-1][0].co).length < 1e-4:
                    pts_idx.pop()
            if len(pts_idx) >= 3:
                try:
                    f = bm.faces.new([p[0] for p in pts_idx])
                    f.smooth = True
                    for lp, (_, xv, yv) in zip(f.loops, pts_idx):
                        lp[uv_layer].uv = sail_uv(xv, yv)
                except ValueError:
                    pass

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)

    # Bamboo spine spar (underside/dorsal center) & bowed bamboo cross-spar
    uv_bamboo = (0.51, 0.57, 0.02, 0.48)
    uv_gold_lash = (0.955, 0.992, 0.05, 0.45)

    spine_pts = []
    for k in range(11):
        t = k / 10.0
        yv = y_tail + t * (y_nose - y_tail)
        zv = -0.04 * ((yv - y_cross) / 1.44) ** 2 + 0.032 - 0.018
        spine_pts.append(Vector((0.0, yv, zv)))
    add_tube_along_points(bm, uv_layer, spine_pts, 0.013, 6, uv_bamboo)

    cross_pts = []
    for k in range(13):
        tu = (k / 12.0) * 2.0 - 1.0
        xv = tu * half_span
        zv = 0.11 * (abs(xv) / half_span) ** 1.35 + 0.045 * (1.0 - tu * tu) - 0.014
        cross_pts.append(Vector((xv, y_cross, zv)))
    add_tube_along_points(bm, uv_layer, cross_pts, 0.012, 6, uv_bamboo)

    # Perimeter taut framing edge cords
    perim_corners = [
        Vector((0.0, y_nose, -0.012)),
        Vector((half_span, y_cross, 0.11)),
        Vector((0.0, y_tail, -0.032)),
        Vector((-half_span, y_cross, 0.11)),
        Vector((0.0, y_nose, -0.012)),
    ]
    add_tube_along_points(bm, uv_layer, perim_corners, 0.006, 5, uv_gold_lash)

    # Decorative gold silk lashing cross-joint & underside tow bridle V-loop
    add_box_uv(bm, uv_layer, Vector((0.0, y_cross, 0.022)), (0.055, 0.055, 0.042), uv_gold_lash)
    bridle_pts = [
        Vector((0.0, y_nose - 0.20, 0.01)),
        Vector((0.0, 0.12, -0.28)),
        Vector((0.0, y_tail + 0.45, -0.01)),
    ]
    add_tube_along_points(bm, uv_layer, bridle_pts, 0.0055, 5, uv_gold_lash)

    # Flowing 4.20 m colorful ribbon tail (y: -1.22 .. -5.42) with graceful rest S-wave + 7 pleated bow tufts!
    uv_rib = (0.67, 0.75, 0.02, 0.48)
    tail_len = 4.20
    n_tail = 26
    tail_pts = []
    tail_w = []
    for i in range(n_tail):
        t = i / float(n_tail - 1)
        yv = y_tail - t * tail_len
        # Graceful rest-pose S-curve (looks alive in static Cycles showcase; GPU shader adds dynamic wave!)
        xv = 0.24 * math.sin(t * 2.35 * math.pi) * (0.20 + 0.80 * t)
        zv = -0.03 - 0.26 * (t ** 1.25) + 0.09 * math.sin(t * 3.1 * math.pi + 0.5) * t
        tail_pts.append(Vector((xv, yv, zv)))
        tail_w.append(0.095 * (1.0 - 0.35 * t))
    add_ribbon_strip(bm, uv_layer, tail_pts, tail_w, uv_rib, twist_fn=lambda t: 0.35 * math.sin(t * 4.2))

    # 7 festive butterfly bow-tufts along the tail
    for b_idx in range(7):
        frac = (b_idx + 1) / 8.0
        idx = min(n_tail - 2, max(1, int(frac * (n_tail - 1))))
        p = tail_pts[idx]
        tang = (tail_pts[idx + 1] - tail_pts[idx - 1]).normalized()
        up = Vector((0.0, 0.0, 1.0))
        right = tang.cross(up).normalized()
        nrm = right.cross(tang).normalized()
        # Alternate bow color slice within Diamond ribbon strip
        v_slice = 0.04 + (b_idx % 3) * 0.14
        add_bow_tuft(
            bm, uv_layer, p, right, tang, nrm,
            span=0.22 - 0.05 * frac,
            chord=0.14 - 0.03 * frac,
            uv_rect=(0.675, 0.745, v_slice, v_slice + 0.11),
        )

    return finalize_bmesh_object(bm, "LHS_Kite_Diamond", mat_kites)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    img_kites = generate_kite_atlas()
    mat_kites = make_atlas_material(
        "Mat_LHS_Kites", img_kites, roughness=0.44, metallic=0.02, sheen=0.06, double_sided=True
    )
    obj = build_kite_diamond(mat_kites)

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
