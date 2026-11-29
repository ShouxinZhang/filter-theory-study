#!/usr/bin/env python3
"""Atomic Blender pipeline for campus.river.reed (UT_River_Reed)."""

import math
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

from _common import (
    TASK_DIR,
    clear_scene,
    generate_textures,
    build_materials,
    finish_mesh,
    add_box,
    add_cylinder_between,
    export_glb,
    report_root_stats,
    parse_cli_args,
    render_single_asset_showcase,
)

DEFAULT_GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/campus/river/reed.glb")
DEFAULT_RENDER_OUT = os.path.join(TASK_DIR, "outputs/renders/campus/river_reed_showcase.png")

def add_organic_boulder(bm, center, radii, seed=1):
    rng = random.Random(seed)
    res = bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    verts = res["verts"]
    cx, cy, cz = center
    rx, ry, rz = radii

    # Random smooth harmonic lobes for natural river-worn granite shape
    lobes = [(Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))).normalized(),
              rng.uniform(0.10, 0.22), rng.uniform(1.6, 2.8)) for _ in range(5)]

    uv_layer = bm.loops.layers.uv.verify()
    for v in verts:
        d = v.co.normalized()
        disp = 1.0
        for axis, amp, freq in lobes:
            disp += amp * math.sin(d.dot(axis) * freq)
        # Slightly flatten underside so boulder embeds solidly
        z_local = v.co.z * rz * disp
        if z_local < -0.18 * rz:
            z_local = -0.18 * rz + (z_local + 0.18 * rz) * 0.35
        v.co = Vector((cx + v.co.x * rx * disp, cy + v.co.y * ry * disp, cz + z_local))

    faces = list({f for v in verts for f in v.link_faces})
    for f in faces:
        for loop in f.loops:
            co = loop.vert.co
            # Map v-coordinate vertically so mossy top of boulder maps to v -> 1.0
            u = (math.atan2(co.y - cy, co.x - cx) / (2.0 * math.pi)) + 0.5
            v_uv = max(0.0, min(1.0, (co.z - (cz - rz)) / (2.0 * rz)))
            loop[uv_layer].uv = (u, v_uv)


def add_reed_blade(bm, base_pos, yaw, lean_dist, height, base_w, n_seg=5):
    """Curving tapered aquatic reed blade with vertical V-UV [0..1]."""
    uv_layer = bm.loops.layers.uv.verify()
    dir_xy = Vector((math.cos(yaw), math.sin(yaw), 0.0))
    side_xy = Vector((-math.sin(yaw), math.cos(yaw), 0.0))
    base = Vector(base_pos)

    rows = []
    for k in range(n_seg + 1):
        t = k / float(n_seg)
        # Graceful parabolic outward arch
        arch_xy = lean_dist * (t ** 1.75)
        z = height * (t - 0.12 * (t ** 3))
        center = base + dir_xy * arch_xy + Vector((0.0, 0.0, z))
        # Taper smoothly to sharp tip
        w = base_w * ((1.0 - t) ** 0.72)
        if k == n_seg:
            v_tip = bm.verts.new(center)
            rows.append([v_tip])
        else:
            # Subtle V-fold ridge along center of reed leaf
            vL = bm.verts.new(center - side_xy * w)
            vR = bm.verts.new(center + side_xy * w)
            rows.append([vL, vR])

    for k in range(n_seg):
        t0 = k / float(n_seg)
        t1 = (k + 1) / float(n_seg)
        if k < n_seg - 1:
            f = bm.faces.new([rows[k][0], rows[k][1], rows[k + 1][1], rows[k + 1][0]])
            f.loops[0][uv_layer].uv = (0.0, t0)
            f.loops[1][uv_layer].uv = (1.0, t0)
            f.loops[2][uv_layer].uv = (1.0, t1)
            f.loops[3][uv_layer].uv = (0.0, t1)
        else:
            f = bm.faces.new([rows[k][0], rows[k][1], rows[k + 1][0]])
            f.loops[0][uv_layer].uv = (0.0, t0)
            f.loops[1][uv_layer].uv = (1.0, t0)
            f.loops[2][uv_layer].uv = (0.5, 1.0)


def build_ut_river_reed(mats):
    root = bpy.data.objects.new("UT_River_Reed", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_boulder = bmesh.new()
    bm_blades = bmesh.new()
    bm_cattails = bmesh.new()

    # 1. 4 Sculpted Mossy Granite Boulders
    add_organic_boulder(bm_boulder, (-0.36, 0.14, 0.14), (0.60, 0.48, 0.36), seed=11)
    add_organic_boulder(bm_boulder, (0.42, -0.18, 0.08), (0.48, 0.40, 0.28), seed=22)
    add_organic_boulder(bm_boulder, (0.08, 0.42, 0.02), (0.38, 0.32, 0.22), seed=33)
    add_organic_boulder(bm_boulder, (-0.52, -0.34, -0.02), (0.32, 0.26, 0.18), seed=44)

    # 2. 44 Curving Aquatic Reed Blades fanning organically from boulder crevices
    rng = random.Random(2026)
    for i in range(44):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        rad = rng.uniform(0.05, 0.72)
        bx = math.cos(ang) * rad
        by = math.sin(ang) * rad * 0.82
        bz = -0.18
        yaw = ang + rng.uniform(-0.65, 0.65)
        h = rng.uniform(1.10, 1.80)
        lean = rng.uniform(0.30, 0.78)
        bw = rng.uniform(0.032, 0.052)
        add_reed_blade(bm_blades, (bx, by, bz), yaw, lean, h, bw, n_seg=5)

    # 3. 12 Tall Cattail Spikes (stalks in reed material, velvety dark brown heads in cattail material)
    for i in range(12):
        ang = (i / 12.0) * 2.0 * math.pi + rng.uniform(-0.22, 0.22)
        rad = rng.uniform(0.06, 0.46)
        bx = math.cos(ang) * rad
        by = math.sin(ang) * rad * 0.80
        lean_x = math.cos(ang) * rng.uniform(0.08, 0.26)
        lean_y = math.sin(ang) * rng.uniform(0.08, 0.26)
        h_total = rng.uniform(1.42, 1.88)

        p0 = Vector((bx, by, -0.18))
        p_mid = Vector((bx + lean_x * 0.45, by + lean_y * 0.45, h_total * 0.55))
        p_head_bot = Vector((bx + lean_x * 0.85, by + lean_y * 0.85, h_total - 0.28))
        p_head_top = Vector((bx + lean_x, by + lean_y, h_total - 0.06))
        p_tip = Vector((bx + lean_x * 1.06, by + lean_y * 1.06, h_total + 0.08))

        # Slender green stalk
        add_cylinder_between(bm_blades, p0, p_mid, 0.011, 0.009, segments=6, cap_ends=False)
        add_cylinder_between(bm_blades, p_mid, p_head_bot, 0.009, 0.008, segments=6, cap_ends=False)
        add_cylinder_between(bm_blades, p_head_top, p_tip, 0.005, 0.002, segments=5, cap_ends=True)

        # Velvety cylindrical cattail head with tapered ends
        v_dir = (p_head_top - p_head_bot)
        p_b1 = p_head_bot + v_dir * 0.12
        p_t1 = p_head_bot + v_dir * 0.88
        add_cylinder_between(bm_cattails, p_head_bot, p_b1, 0.009, 0.026, segments=8, cap_ends=True)
        add_cylinder_between(bm_cattails, p_b1, p_t1, 0.026, 0.025, segments=8, cap_ends=False)
        add_cylinder_between(bm_cattails, p_t1, p_head_top, 0.025, 0.007, segments=8, cap_ends=True)

    finish_mesh(bm_boulder, "UT_River_Reed_Boulders", mats["boulder"], parent=root, uv_box_scale=0.0, smooth=True)
    finish_mesh(bm_blades, "UT_River_Reed_Blades", mats["reed"], parent=root, uv_box_scale=0.0, smooth=True)
    finish_mesh(bm_cattails, "UT_River_Reed_Cattails", mats["cattail"], parent=root, uv_box_scale=0.5, smooth=True)
    return root


def main():
    glb_out, do_render, render_out = parse_cli_args(DEFAULT_GLB_OUT, DEFAULT_RENDER_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    reed_root = build_ut_river_reed(mats)
    report_root_stats(reed_root)
    export_glb(glb_out)

    if do_render:
        render_single_asset_showcase([reed_root], render_out)


if __name__ == "__main__":
    main()
