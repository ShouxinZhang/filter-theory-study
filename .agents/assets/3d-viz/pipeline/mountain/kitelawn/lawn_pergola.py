#!/usr/bin/env python3
"""Build atomic LHS_Lawn_Pergola GLB asset (勒杜鹃拱形花架)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/kitelawn/lawn_pergola.glb")


def add_leaf_blade(bm, uv_layer, origin, fwd, right, up, length, width, uv_rect):
    """Sculpted 3D slightly cupped heart-shaped emerald vine leaf (4 tris, crisp & solid)."""
    u0, u1, v0, v1 = uv_rect
    um = 0.5 * (u0 + u1)
    vm = 0.5 * (v0 + v1)
    p0 = origin
    p_l = origin + fwd * (length * 0.42) - right * (width * 0.50) + up * (width * 0.12)
    p_m = origin + fwd * (length * 0.50) - up * (width * 0.05)
    p_r = origin + fwd * (length * 0.42) + right * (width * 0.50) + up * (width * 0.12)
    p_t = origin + fwd * length + up * (width * 0.04)
    v0_ = bm.verts.new(p0)
    vl = bm.verts.new(p_l)
    vm_ = bm.verts.new(p_m)
    vr = bm.verts.new(p_r)
    vt = bm.verts.new(p_t)
    tris = [
        ((v0_, vm_, vl), [(um, v0), (um, vm), (u0, vm)]),
        ((v0_, vr, vm_), [(um, v0), (u1, vm), (um, vm)]),
        ((vl, vm_, vt), [(u0, vm), (um, vm), (um, v1)]),
        ((vm_, vr, vt), [(um, vm), (u1, vm), (um, v1)]),
    ]
    for verts, uvs in tris:
        f = bm.faces.new(verts)
        f.smooth = True
        for lp, uv in zip(f.loops, uvs):
            lp[uv_layer].uv = uv


def add_bougainvillea_blossom(bm, uv_layer, center, normal, radius, rng, uv_rect):
    """
    Sculpted 3-bract Shenzhen bougainvillea blossom cup (6 tris) — zero alpha-cutout
    fringes, vibrant backlit papery petals radiating around a creamy-gold eye!
    """
    u0, u1, v0, v1 = uv_rect
    n = normal.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    t1 = n.cross(ref).normalized()
    t2 = n.cross(t1).normalized()
    yaw0 = rng.uniform(0.0, 2.0 * math.pi)
    u_pick = rng.uniform(u0 + 0.04, u1 - 0.04)
    c_v = bm.verts.new(center)

    for k in range(3):
        ang = yaw0 + k * (2.0 * math.pi / 3.0) + rng.uniform(-0.18, 0.18)
        d = (t1 * math.cos(ang) + t2 * math.sin(ang)).normalized()
        s = n.cross(d).normalized()
        br_len = radius * rng.uniform(0.92, 1.18)
        br_w = br_len * 0.56
        cup_lift = br_len * rng.uniform(0.24, 0.42)
        p_l = center + d * (br_len * 0.52) - s * br_w + n * (cup_lift * 0.65)
        p_r = center + d * (br_len * 0.52) + s * br_w + n * (cup_lift * 0.65)
        p_t = center + d * br_len + n * cup_lift
        vl = bm.verts.new(p_l)
        vr = bm.verts.new(p_r)
        vt = bm.verts.new(p_t)
        f = bm.faces.new((c_v, vl, vt, vr))
        f.smooth = True
        u_lo = max(u0 + 0.01, u_pick - 0.06)
        u_hi = min(u1 - 0.01, u_pick + 0.06)
        for lp, uv in zip(f.loops, [(u_pick, v0 + 0.02), (u_lo, v0 + 0.52 * (v1 - v0)),
                                    (u_pick, v1 - 0.02), (u_hi, v0 + 0.52 * (v1 - v0))]):
            lp[uv_layer].uv = uv


def build_lawn_pergola(mat_pergola):
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    rng = random.Random(2026)

    # UV atlas quadrants for Pergola:
    uv_cedar = (0.02, 0.48, 0.52, 0.98)
    uv_granite = (0.52, 0.98, 0.77, 0.98)
    uv_steel = (0.52, 0.73, 0.52, 0.73)
    uv_bark = (0.77, 0.98, 0.52, 0.73)
    uv_leaf = (0.02, 0.48, 0.02, 0.48)
    uv_flower = (0.52, 0.98, 0.02, 0.48)

    # Graceful 8.0 m arched timber-and-steel gateway:
    #   Arch span: x in [-3.75, +3.75] (total width incl. stone planters ~8.0 m)
    #   Depth: front & rear twin arches at y = +-1.35 m (purlins extend to y = +-1.68 m)
    #   Clear arch height: ~3.65 m, arch crown z = 4.18 m
    #   Base granite footings extend strictly down to z = -0.80 m!
    arch_rx = 3.68
    arch_y_pair = (-1.32, 1.32)
    z_foot = -0.80
    z_plinth_top = 0.52
    z_spring = 1.65  # arch transitions smoothly from vertical column into sweeping curve
    z_crown = 4.18

    def eval_arch_pt(u_t):
        """u_t in [-1, +1]: smooth vertical-leg to elliptical-catenary arch centerline."""
        # Map [-1, +1] to angle theta in [-pi/2, +pi/2] with vertical spring legs below
        s = abs(u_t)
        sign = -1.0 if u_t < 0 else 1.0
        if s >= 0.76:
            # Vertical timber post from plinth top (0.52) up to springline (1.65)
            f = (1.0 - s) / 0.24
            x = sign * arch_rx
            z = z_plinth_top + f * (z_spring - z_plinth_top)
        else:
            # Sweeping graceful arch curve
            ang = (u_t / 0.76) * (0.5 * math.pi)
            x = arch_rx * math.sin(ang)
            z = z_spring + (z_crown - z_spring) * (math.cos(ang) ** 0.88)
        return x, z

    # 1. Sculpted granite column plinths & side stone planter curbs (extending down to z = -0.80 m!)
    for side in (-1.0, 1.0):
        px = side * arch_rx
        # Continuous buried foundation beam + stone planter curb linking front & rear posts (z: -0.80 .. +0.34 m)
        add_box_uv(
            bm, uv_layer,
            Vector((px, 0.0, 0.5 * (z_foot + 0.34))),
            (0.68, 3.32, 0.34 - z_foot),
            uv_granite, bevel=0.025, uv_scale=0.35,
        )
        # Raised chamfered granite pedestal caps at each of the 4 legs (z: +0.30 .. +0.54 m)
        for py in arch_y_pair:
            add_box_uv(
                bm, uv_layer,
                Vector((px, py, 0.42)),
                (0.56, 0.56, 0.26),
                uv_granite, bevel=0.022, uv_scale=0.45,
            )
            # Dark architectural powder-coated steel shoe bracket gripping timber post
            add_box_uv(
                bm, uv_layer,
                Vector((px, py, 0.64)),
                (0.32, 0.32, 0.26),
                uv_steel, bevel=0.012, uv_scale=0.6,
            )

    # 2. Pair of sweeping glulam cedar timber arch ribs (front y = -1.32, rear y = +1.32)
    n_arch = 24
    arch_samples = [eval_arch_pt((i / float(n_arch)) * 2.0 - 1.0) for i in range(n_arch + 1)]

    def build_curved_beam(y_pos, half_w_y, half_thick_r, uv_r):
        rings = []
        for i, (ax, az) in enumerate(arch_samples):
            if i == 0:
                tx, tz = arch_samples[1][0] - ax, arch_samples[1][1] - az
            elif i == len(arch_samples) - 1:
                tx, tz = ax - arch_samples[-2][0], az - arch_samples[-2][1]
            else:
                tx, tz = arch_samples[i + 1][0] - arch_samples[i - 1][0], arch_samples[i + 1][1] - arch_samples[i - 1][1]
            tl = max(math.hypot(tx, tz), 1e-6)
            tx /= tl
            tz /= tl
            # Outward radial normal in XZ plane
            nx, nz = -tz, tx
            c = Vector((ax, y_pos, az))
            n_vec = Vector((nx, 0.0, nz)) * half_thick_r
            y_vec = Vector((0.0, half_w_y, 0.0))
            rings.append([
                bm.verts.new(c - n_vec - y_vec),
                bm.verts.new(c + n_vec - y_vec),
                bm.verts.new(c + n_vec + y_vec),
                bm.verts.new(c - n_vec + y_vec),
            ])
        for i in range(len(rings) - 1):
            r0, r1 = rings[i], rings[i + 1]
            t0, t1 = i / float(len(rings) - 1), (i + 1) / float(len(rings) - 1)
            va = uv_r[2] + t0 * (uv_r[3] - uv_r[2])
            vb = uv_r[2] + t1 * (uv_r[3] - uv_r[2])
            for k in range(4):
                kn = (k + 1) % 4
                f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
                f.smooth = False
                ua = uv_r[0] + (k / 4.0) * (uv_r[1] - uv_r[0])
                ub = uv_r[0] + ((k + 1) / 4.0) * (uv_r[1] - uv_r[0])
                for lp, uv in zip(f.loops, [(ua, va), (ub, va), (ub, vb), (ua, vb)]):
                    lp[uv_layer].uv = uv

    for py in arch_y_pair:
        # Main warm glulam cedar arch rib (0.24 m deep x 0.28 m radial thickness)
        build_curved_beam(py, 0.115, 0.135, uv_cedar)
        # Sleek inner charcoal-steel arch tension flange accent
        inner_pts = []
        for ax, az in arch_samples[3:-3]:
            inner_pts.append(Vector((ax * 0.945, py, az - 0.165)))
        add_tube_along_points(bm, uv_layer, inner_pts, 0.026, 6, uv_steel)

    # 3. 15 transverse cedar sun-shade purlins + sleek side steel cross-braces
    for k in range(15):
        u_t = -0.82 + (k / 14.0) * 1.64
        ax, az = eval_arch_pt(u_t)
        # Estimate tangent angle so purlin aligns smoothly with arch slope
        ax2, az2 = eval_arch_pt(min(1.0, u_t + 0.03))
        ax1, az1 = eval_arch_pt(max(-1.0, u_t - 0.03))
        pitch = math.atan2(az2 - az1, ax2 - ax1)
        nx, nz = -math.sin(pitch), math.cos(pitch)
        center = Vector((ax + nx * 0.17, 0.0, az + nz * 0.17))
        add_box_uv(
            bm, uv_layer,
            center, (0.095, 3.38, 0.12),
            uv_cedar, rot_euler=(0.0, -pitch, 0.0), bevel=0.01, uv_scale=0.32,
        )

    # Side horizontal cedar trellis bars + diagonal charcoal steel X-bracing on both arch piers
    for side in (-1.0, 1.0):
        px = side * arch_rx
        for zb in (1.05, 1.55, 2.05):
            add_box_uv(bm, uv_layer, Vector((px, 0.0, zb)), (0.07, 2.64, 0.07), uv_steel, uv_scale=0.5)
        add_tube_along_points(
            bm, uv_layer,
            [Vector((px, -1.25, 0.65)), Vector((px, 1.25, 2.00))], 0.022, 5, uv_steel,
        )
        add_tube_along_points(
            bm, uv_layer,
            [Vector((px, 1.25, 0.65)), Vector((px, -1.25, 2.00))], 0.022, 5, uv_steel,
        )

    # 4. Twisting woody bougainvillea climber vine stems wrapping up piers & across crown
    for side in (-1.0, 1.0):
        for py_s in (-1.0, 1.0):
            v_pts = []
            v_rad = []
            for i in range(18):
                t = i / 17.0
                u_t = side * (0.98 - t * 1.12)
                ax, az = eval_arch_pt(u_t)
                wiggle_y = py_s * 1.22 * (1.0 - 0.55 * t) + 0.24 * math.sin(t * 5.2 + side)
                wiggle_x = 0.14 * math.cos(t * 6.0 + py_s)
                v_pts.append(Vector((ax + wiggle_x, wiggle_y, max(0.35, az + 0.18 * math.sin(t * 3.0)))))
                v_rad.append(0.048 * (1.0 - 0.62 * t))
            add_tube_along_points(bm, uv_layer, v_pts, v_rad, 5, uv_bark)

    # 5. Lush emerald foliage leaves & lavish cascading Shenzhen magenta bougainvillea garlands!
    #    Cover the upper shoulders, full arch crown, and hanging floral curtains along front & back eaves!
    # (a) Dense canopy clusters draping across arch crown & shoulders (u_t in [-0.94, +0.94])
    for i in range(48):
        u_t = -0.94 + (i / 47.0) * 1.88
        ax, az = eval_arch_pt(u_t)
        # Heavier, richer cascade over crown & upper shoulders; natural climbing vines on lower piers
        is_crown = abs(u_t) < 0.74
        n_leaves = 12 if is_crown else 7
        n_flowers = 18 if is_crown else 8

        for _ in range(n_leaves):
            ly = rng.uniform(-1.76, 1.76)
            lx = ax + rng.uniform(-0.36, 0.36)
            lz = az + rng.uniform(-0.08, 0.48)
            # Push foliage slightly outward from arch centerline so timber beams remain crisply readable
            out_dir = Vector((ax * 0.22 + rng.uniform(-0.5, 0.5), ly * 0.35 + rng.uniform(-0.5, 0.5),
                              rng.uniform(0.15, 0.85))).normalized()
            ref = Vector((0.0, 0.0, 1.0)) if abs(out_dir.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            right = out_dir.cross(ref).normalized()
            up = right.cross(out_dir).normalized()
            add_leaf_blade(
                bm, uv_layer,
                Vector((lx, ly, lz)), out_dir, right, up,
                length=rng.uniform(0.25, 0.40),
                width=rng.uniform(0.16, 0.25),
                uv_rect=uv_leaf,
            )

        for _ in range(n_flowers):
            ly = rng.uniform(-1.82, 1.82)
            lx = ax + rng.uniform(-0.42, 0.42)
            lz = az + rng.uniform(0.02, 0.58)
            nrm = Vector((rng.uniform(-0.6, 0.6), ly * 0.45 + rng.uniform(-0.5, 0.5),
                          rng.uniform(0.25, 1.0))).normalized()
            add_bougainvillea_blossom(
                bm, uv_layer,
                Vector((lx, ly, lz)), nrm,
                radius=rng.uniform(0.12, 0.20),
                rng=rng, uv_rect=uv_flower,
            )

    # (b) 22 graceful hanging bougainvillea floral curtains draping 0.65..1.25 m down from front & back eaves!
    for hang_idx in range(22):
        u_t = -0.80 + (hang_idx / 21.0) * 1.60
        ax, az = eval_arch_pt(u_t)
        side_y = 1.62 if (hang_idx % 2 == 0) else -1.62
        drop_len = rng.uniform(0.65, 1.25)
        # Thin hanging vine tendril
        stem_pts = [
            Vector((ax, side_y, az + 0.14)),
            Vector((ax + rng.uniform(-0.10, 0.10), side_y * 1.04, az + 0.14 - drop_len * 0.5)),
            Vector((ax + rng.uniform(-0.14, 0.14), side_y * 1.06, az + 0.14 - drop_len)),
        ]
        add_tube_along_points(bm, uv_layer, stem_pts, 0.012, 4, uv_bark)
        # Cascading blossoms & emerald leaves along each hanging curtain
        for step in range(9):
            f = step / 8.0
            p = stem_pts[0].lerp(stem_pts[2], f) + Vector((rng.uniform(-0.13, 0.13), rng.uniform(-0.10, 0.10), 0.0))
            nrm = Vector((rng.uniform(-0.5, 0.5), side_y * 0.75 + rng.uniform(-0.3, 0.3), rng.uniform(-0.2, 0.5))).normalized()
            add_bougainvillea_blossom(
                bm, uv_layer, p, nrm,
                radius=rng.uniform(0.11, 0.18) * (1.0 - 0.22 * f),
                rng=rng, uv_rect=uv_flower,
            )
            if step % 2 == 0:
                fwd = Vector((rng.uniform(-0.4, 0.4), side_y * 0.35, -0.85)).normalized()
                rgt = fwd.cross(Vector((1.0, 0.0, 0.0))).normalized()
                add_leaf_blade(bm, uv_layer, p, fwd, rgt, rgt.cross(fwd), 0.24, 0.15, uv_leaf)

    return finalize_bmesh_object(bm, "LHS_Lawn_Pergola", mat_pergola)


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    img_perg_alb, img_perg_rgh = generate_pergola_atlases()
    mat_pergola = make_atlas_material(
        "Mat_LHS_Pergola", img_perg_alb, img_rough=img_perg_rgh, metallic=0.06, double_sided=True
    )
    obj = build_lawn_pergola(mat_pergola)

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
