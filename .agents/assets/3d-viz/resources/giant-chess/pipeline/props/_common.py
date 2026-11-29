#!/usr/bin/env python3
"""Shared procedural PBR textures, materials, geometry helpers, GLB export, and studio showcase renderer for chess props."""

import argparse
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler
import numpy as np


TASK_DIR = "/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim"


# ---------------------------------------------------------------------------
# Scene Cleanup & Procedural PBR Texture Synthesis (NumPy)
# ---------------------------------------------------------------------------

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def make_image_from_rgba(name, rgba_float):
    h, w, _ = rgba_float.shape
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False)
    flat = np.clip(rgba_float, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


def fbm_2d(h, w, freqs, weights, seed=42):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx /= float(w)
    yy /= float(h)
    acc = np.zeros((h, w), dtype=np.float32)
    wsum = 0.0
    for f, wt in zip(freqs, weights):
        gx = int(max(2, f))
        gy = int(max(2, f))
        grid = rng.random((gy, gx), dtype=np.float32)
        u = (xx * gx) % gx
        v = (yy * gy) % gy
        x0 = np.floor(u).astype(np.int32)
        y0 = np.floor(v).astype(np.int32)
        x1 = (x0 + 1) % gx
        y1 = (y0 + 1) % gy
        fx = u - x0
        fy = v - y0
        sx = fx * fx * (3.0 - 2.0 * fx)
        sy = fy * fy * (3.0 - 2.0 * fy)
        c00 = grid[y0, x0]
        c10 = grid[y0, x1]
        c01 = grid[y1, x0]
        c11 = grid[y1, x1]
        val = (c00 * (1.0 - sx) + c10 * sx) * (1.0 - sy) + (c01 * (1.0 - sx) + c11 * sx) * sy
        acc += val * wt
        wsum += wt
    return acc / max(wsum, 1e-6)


def generate_textures():
    """Generate compact 512x512 procedural PBR textures for Walnut, Mahogany, Brass, Marble."""
    tex = {}
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H

    # 1. American Black Walnut Wood
    n1 = fbm_2d(H, W, [4, 12, 32, 80], [0.42, 0.30, 0.18, 0.10], seed=701)
    n2 = fbm_2d(H, W, [8, 36, 96], [0.30, 0.45, 0.25], seed=702)
    rings = np.sin((u * 16.0 + n1 * 3.2) * math.pi * 2.0) * 0.5 + 0.5
    pores = np.clip(fbm_2d(H, W, [16, 64, 160], [0.25, 0.40, 0.35], seed=703), 0.0, 1.0)
    t_w = np.clip(0.55 * rings + 0.30 * n1 + 0.15 * n2, 0.0, 1.0)
    pore_dark = 1.0 - 0.18 * (pores < 0.30).astype(np.float32)
    rw = np.clip((0.11 + 0.17 * t_w) * pore_dark, 0.0, 1.0)
    gw = np.clip((0.055 + 0.095 * t_w) * pore_dark, 0.0, 1.0)
    bw = np.clip((0.028 + 0.045 * t_w) * pore_dark, 0.0, 1.0)
    tex["walnut"] = make_image_from_rgba(
        "CHESS_Walnut_Albedo", np.stack([rw, gw, bw, np.ones_like(rw)], axis=-1)
    )

    # 2. Rich Victorian Mahogany Wood
    m1 = fbm_2d(H, W, [3, 10, 28, 72], [0.45, 0.28, 0.17, 0.10], seed=711)
    m2 = fbm_2d(H, W, [6, 24, 84], [0.35, 0.40, 0.25], seed=712)
    m_grain = np.sin((u * 14.0 + m1 * 2.6 + v * 0.6) * math.pi * 2.0) * 0.5 + 0.5
    tm = np.clip(0.50 * m_grain + 0.35 * m1 + 0.15 * m2, 0.0, 1.0)
    rm = np.clip(0.16 + 0.22 * tm, 0.0, 1.0)
    gm = np.clip(0.036 + 0.068 * tm, 0.0, 1.0)
    bm = np.clip(0.022 + 0.035 * tm, 0.0, 1.0)
    tex["mahogany"] = make_image_from_rgba(
        "CHESS_Mahogany_Albedo", np.stack([rm, gm, bm, np.ones_like(rm)], axis=-1)
    )

    # 3. Brushed Antique Brass
    b_low = fbm_2d(H, W, [4, 14, 36], [0.45, 0.35, 0.20], seed=721)
    # Fine horizontal brush streaks
    rng_b = np.random.default_rng(722)
    row_streak = rng_b.normal(0.0, 0.055, size=(H, 1)).astype(np.float32)
    brush = np.clip(0.5 + row_streak + 0.18 * (b_low - 0.5), 0.0, 1.0)
    rb = np.clip(0.72 + 0.20 * brush, 0.0, 1.0)
    gb = np.clip(0.53 + 0.18 * brush, 0.0, 1.0)
    bb = np.clip(0.20 + 0.10 * brush, 0.0, 1.0)
    tex["brass_brushed"] = make_image_from_rgba(
        "CHESS_BrassBrushed_Albedo", np.stack([rb, gb, bb, np.ones_like(rb)], axis=-1)
    )

    # 4. Carrara Marble
    c1 = fbm_2d(H, W, [3, 8, 22, 56], [0.40, 0.30, 0.20, 0.10], seed=731)
    c2 = fbm_2d(H, W, [5, 16, 44], [0.45, 0.35, 0.20], seed=732)
    vein_raw = np.abs(np.sin((u * 3.5 + v * 2.2 + c1 * 2.8) * math.pi))
    vein = np.power(np.clip(vein_raw, 0.0, 1.0), 0.28)
    vein2 = np.power(np.clip(np.abs(np.sin((u * 6.0 - v * 3.0 + c2 * 2.2) * math.pi)), 0.0, 1.0), 0.20)
    v_comb = np.clip(0.70 * vein + 0.30 * vein2, 0.0, 1.0)
    rc = np.clip(0.64 + 0.31 * v_comb, 0.0, 1.0)
    gc = np.clip(0.64 + 0.30 * v_comb, 0.0, 1.0)
    bc = np.clip(0.66 + 0.27 * v_comb, 0.0, 1.0)
    tex["carrara_marble"] = make_image_from_rgba(
        "CHESS_CarraraMarble_Albedo", np.stack([rc, gc, bc, np.ones_like(rc)], axis=-1)
    )

    return tex


def _srgb_hex_to_linear(hex_str):
    h = hex_str.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(h[i : i + 2], 16) / 255.0
        vals.append(((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92)
    return (*vals, 1.0)


def _make_textured_mat(name, img, metallic=0.0, roughness=0.35, coat=0.0):
    m = bpy.data.materials.new(name=name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = img
    nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.12
    return m


def _make_solid_mat(name, hex_color, metallic=0.0, roughness=0.35, coat=0.0, emission_strength=0.0):
    m = bpy.data.materials.new(name=name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    col = _srgb_hex_to_linear(hex_color)
    bsdf.inputs["Base Color"].default_value = col
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.10
    if emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = col
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return m


def build_materials(tex):
    mats = {}
    mats["walnut"] = _make_textured_mat("CHESS_Walnut", tex["walnut"], metallic=0.0, roughness=0.30, coat=0.35)
    mats["mahogany"] = _make_textured_mat("CHESS_Mahogany", tex["mahogany"], metallic=0.0, roughness=0.24, coat=0.45)
    mats["brass_brushed"] = _make_textured_mat("CHESS_Brass_Brushed", tex["brass_brushed"], metallic=0.92, roughness=0.25)
    mats["carrara_marble"] = _make_textured_mat("CHESS_Carrara_Marble", tex["carrara_marble"], metallic=0.0, roughness=0.18, coat=0.25)

    mats["brass_polished"] = _make_solid_mat("CHESS_Brass_Polished", "#e6bc60", metallic=0.96, roughness=0.14)
    mats["brass_dark"] = _make_solid_mat("CHESS_Brass_Dark", "#7a5b28", metallic=0.88, roughness=0.36)
    mats["rubber_dark"] = _make_solid_mat("CHESS_Rubber_Dark", "#1c1d22", metallic=0.02, roughness=0.72)
    mats["steel_dark"] = _make_solid_mat("CHESS_Steel_Dark", "#252932", metallic=0.82, roughness=0.32)

    # X Blue (#1d9bf0) glowing jump pad materials (tuned for rich vivid #1d9bf0 under AgX)
    mats["x_blue_glow"] = _make_solid_mat(
        "CHESS_XBlue_Glow", "#1d9bf0", metallic=0.05, roughness=0.15, emission_strength=2.2
    )
    mats["x_blue_core"] = _make_solid_mat(
        "CHESS_XBlue_Core", "#1d9bf0", metallic=0.0, roughness=0.12, emission_strength=3.0
    )
    mats["x_blue_trim"] = _make_solid_mat(
        "CHESS_XBlue_Trim", "#0e4d7a", metallic=0.65, roughness=0.28, emission_strength=0.35
    )

    # Chess clock dial materials
    mats["clock_dial"] = _make_solid_mat("CHESS_Clock_Dial", "#f6f1e3", metallic=0.0, roughness=0.18, coat=0.20)
    mats["clock_dial_inner"] = _make_solid_mat("CHESS_Clock_Dial_Inner", "#ebe3ce", metallic=0.0, roughness=0.24)
    mats["clock_hand_black"] = _make_solid_mat("CHESS_Clock_Hand_Black", "#12151e", metallic=0.65, roughness=0.24)
    mats["flag_red"] = _make_solid_mat("CHESS_Clock_Flag_Red", "#d92027", metallic=0.05, roughness=0.26, coat=0.30)
    return mats


# ---------------------------------------------------------------------------
# BMesh Geometry Builders (with clean UVs & normals)
# ---------------------------------------------------------------------------

def make_mesh_object(name, bm, material, parent=None, smooth=True, uv_scale=1.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.verify()
    # Clean tri-planar box UV projection so wood/marble/brass textures map uniformly
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * uv_scale, co.y * uv_scale
            elif ax >= ay and ax >= az:
                u, v = co.y * uv_scale, co.z * uv_scale
            else:
                u, v = co.x * uv_scale, co.z * uv_scale
            loop[uv_layer].uv = (u, v)

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()

    if smooth and len(me.polygons) > 0:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(material)
    me.update()

    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def add_box(bm, center, size, rot_euler=(0.0, 0.0, 0.0), bevel=0.0, bevel_segs=2):
    """Add a box (optionally beveled) to bm."""
    sx, sy, sz = size
    m_rot = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    m_loc = Matrix.Translation(Vector(center))
    m_scale = Matrix.Diagonal((sx, sy, sz, 1.0))
    if bevel > 0.0:
        # Build in a temporary bmesh to bevel cleanly in local space before transforming
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0, matrix=m_scale)
        b = min(bevel, sx * 0.42, sy * 0.42, sz * 0.42)
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=b,
            offset_type="OFFSET",
            segments=bevel_segs,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        bmesh.ops.transform(tmp, matrix=m_loc @ m_rot, verts=tmp.verts)
        # Copy into bm
        v_map = [bm.verts.new(v.co) for v in tmp.verts]
        for f in tmp.faces:
            try:
                bm.faces.new([v_map[v.index] for v in f.verts])
            except ValueError:
                pass
        tmp.free()
    else:
        mat = m_loc @ m_rot @ m_scale
        bmesh.ops.create_cube(bm, size=1.0, matrix=mat)


def add_lathe(bm, profile_zr, center_xy=(0.0, 0.0), sides=24, phase_rad=0.0, cap_bot=True, cap_top=True):
    """Revolve [(z, r), ...] around vertical axis at center_xy."""
    cx, cy = center_xy
    rings = []
    for z, r in profile_zr:
        rr = max(r, 1e-4)
        ring = []
        for i in range(sides):
            ang = phase_rad + (2.0 * math.pi * i) / sides
            ring.append(bm.verts.new((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr, z)))
        rings.append(ring)
    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    if cap_bot and rings:
        bm.faces.new(list(reversed(rings[0])))
    if cap_top and rings:
        bm.faces.new(rings[-1])


def add_cylinder_between(bm, p0, p1, r0, r1=None, segments=16, cap_ends=True):
    if r1 is None:
        r1 = r0
    p0 = Vector(p0)
    p1 = Vector(p1)
    axis = p1 - p0
    length = axis.length
    if length < 1e-5:
        return
    z_dir = axis / length
    up = Vector((0.0, 0.0, 1.0)) if abs(z_dir.z) < 0.95 else Vector((1.0, 0.0, 0.0))
    x_dir = up.cross(z_dir).normalized()
    y_dir = z_dir.cross(x_dir).normalized()

    v0, v1 = [], []
    for i in range(segments):
        ang = (2.0 * math.pi * i) / segments
        off = x_dir * math.cos(ang) + y_dir * math.sin(ang)
        v0.append(bm.verts.new(p0 + off * r0))
        v1.append(bm.verts.new(p1 + off * r1))
    for i in range(segments):
        j = (i + 1) % segments
        bm.faces.new((v0[i], v0[j], v1[j], v1[i]))
    if cap_ends:
        bm.faces.new(list(reversed(v0)))
        bm.faces.new(v1)


def add_curved_tube(bm, points, radius, segments=12, cap_start=True, cap_end=True):
    """Sweep a circular cross-section along a 3D polyline using parallel transport frames."""
    pts = [Vector(p) for p in points]
    n_pts = len(pts)
    if n_pts < 2:
        return
    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0, 0, 1)))

    # Initial frame
    t0 = tangents[0]
    ref = Vector((1.0, 0.0, 0.0)) if abs(t0.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    n_vec = t0.cross(ref).normalized()
    b_vec = t0.cross(n_vec).normalized()

    rings = []
    for i in range(n_pts):
        if i > 0:
            t_prev = tangents[i - 1]
            t_curr = tangents[i]
            axis = t_prev.cross(t_curr)
            if axis.length > 1e-6:
                ang = math.acos(max(-1.0, min(1.0, t_prev.dot(t_curr))))
                rot = Matrix.Rotation(ang, 3, axis.normalized())
                n_vec = (rot @ n_vec).normalized()
                b_vec = t_curr.cross(n_vec).normalized()
        rad = radius[i] if isinstance(radius, (list, tuple)) else radius
        ring = []
        for s in range(segments):
            ang = (2.0 * math.pi * s) / segments
            off = n_vec * math.cos(ang) + b_vec * math.sin(ang)
            ring.append(bm.verts.new(pts[i] + off * rad))
        rings.append(ring)

    for k in range(n_pts - 1):
        r0, r1 = rings[k], rings[k + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
    if cap_start:
        bm.faces.new(list(reversed(rings[0])))
    if cap_end:
        bm.faces.new(rings[-1])


def add_helix_spring(bm, center_xy, z0, z1, coil_radius, wire_radius, turns=4.5, steps_per_turn=18, wire_segs=8):
    """Build a genuine 3D coiled helical spring."""
    cx, cy = center_xy
    total_steps = int(round(turns * steps_per_turn))
    pts = []
    for i in range(total_steps + 1):
        t = i / float(total_steps)
        ang = t * turns * 2.0 * math.pi
        z = z0 + (z1 - z0) * t
        pts.append((cx + math.cos(ang) * coil_radius, cy + math.sin(ang) * coil_radius, z))
    add_curved_tube(bm, pts, wire_radius, segments=wire_segs, cap_start=True, cap_end=True)


def add_torus(bm, center, major_r, minor_r, major_segs=32, minor_segs=12, axis="Z"):
    """Add a torus centered at `center` aligned to X, Y, or Z."""
    cx, cy, cz = center
    rings = []
    for i in range(major_segs):
        theta = (2.0 * math.pi * i) / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segs):
            phi = (2.0 * math.pi * j) / minor_segs
            cp, sp = math.cos(phi), math.sin(phi)
            rr = major_r + minor_r * cp
            zz = minor_r * sp
            if axis == "Z":
                pt = (cx + rr * ct, cy + rr * st, cz + zz)
            elif axis == "Y":
                pt = (cx + rr * ct, cy + zz, cz + rr * st)
            else:
                pt = (cx + zz, cy + rr * ct, cz + rr * st)
            ring.append(bm.verts.new(pt))
        rings.append(ring)
    for i in range(major_segs):
        inext = (i + 1) % major_segs
        r0, r1 = rings[i], rings[inext]
        for j in range(minor_segs):
            jnext = (j + 1) % minor_segs
            bm.faces.new((r0[j], r1[j], r1[jnext], r0[jnext]))


def add_ring_annulus(bm, center_z, r_inner, r_outer, thickness, sides=48, center_xy=(0.0, 0.0)):
    """Add a flat annular disc/ring along Z from center_z - thickness/2 to center_z + thickness/2."""
    cx, cy = center_xy
    z0 = center_z - thickness * 0.5
    z1 = center_z + thickness * 0.5
    v_bi, v_bo, v_ti, v_to = [], [], [], []
    for i in range(sides):
        ang = (2.0 * math.pi * i) / sides
        ca, sa = math.cos(ang), math.sin(ang)
        v_bi.append(bm.verts.new((cx + ca * r_inner, cy + sa * r_inner, z0)))
        v_bo.append(bm.verts.new((cx + ca * r_outer, cy + sa * r_outer, z0)))
        v_ti.append(bm.verts.new((cx + ca * r_inner, cy + sa * r_inner, z1)))
        v_to.append(bm.verts.new((cx + ca * r_outer, cy + sa * r_outer, z1)))
    for i in range(sides):
        j = (i + 1) % sides
        # Top
        bm.faces.new((v_ti[i], v_to[i], v_to[j], v_ti[j]))
        # Bottom
        bm.faces.new((v_bi[j], v_bo[j], v_bo[i], v_bi[i]))
        # Outer wall
        bm.faces.new((v_bo[i], v_bo[j], v_to[j], v_to[i]))
        # Inner wall
        bm.faces.new((v_bi[j], v_bi[i], v_ti[i], v_ti[j]))


# ---------------------------------------------------------------------------
# Stats, Grounding, Blend/GLB Export & Cycles Studio Showcase Render
# ---------------------------------------------------------------------------

def compute_asset_stats(root):
    tris = 0
    min_v = Vector((float("inf"), float("inf"), float("inf")))
    max_v = Vector((float("-inf"), float("-inf"), float("-inf")))
    mesh_count = 0
    for obj in root.children_recursive:
        if obj.type != "MESH":
            continue
        mesh_count += 1
        obj.data.calc_loop_triangles()
        tris += len(obj.data.loop_triangles)
        mw = obj.matrix_world
        for v in obj.data.vertices:
            w = mw @ v.co
            min_v.x = min(min_v.x, w.x)
            min_v.y = min(min_v.y, w.y)
            min_v.z = min(min_v.z, w.z)
            max_v.x = max(max_v.x, w.x)
            max_v.y = max(max_v.y, w.y)
            max_v.z = max(max_v.z, w.z)
    return mesh_count, tris, min_v, max_v


def ground_and_center(root, snap_xy=True):
    """Ensure base is strictly at Z = 0.000 m and centered at X=0, Y=0."""
    bpy.context.view_layer.update()
    _, _, min_v, max_v = compute_asset_stats(root)
    dx = -0.5 * (min_v.x + max_v.x) if snap_xy else 0.0
    dy = -0.5 * (min_v.y + max_v.y) if snap_xy else 0.0
    dz = -min_v.z
    if abs(dx) > 1e-6 or abs(dy) > 1e-6 or abs(dz) > 1e-6:
        for obj in root.children_recursive:
            if obj.type == "MESH":
                obj.location.x += dx
                obj.location.y += dy
                obj.location.z += dz
    bpy.context.view_layer.update()


def export_glb(filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=82,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.3f} MB)")
    return sz_mb


def render_showcase(render_path, cam_pos, cam_target, lens=45.0, samples=48, res=(1280, 960)):
    """Set up warm architectural studio lighting & Cycles CPU render for visual QA."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.render.resolution_x = res[0]
    scene.render.resolution_y = res[1]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.25

    # Warm classical studio world
    world = bpy.data.worlds.new("ShowcaseWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.048, 0.058, 1.0)
        bg.inputs["Strength"].default_value = 0.55

    # Studio ground plane (subtle dark polished slate/marble checkerboard feel)
    dist = (Vector(cam_pos) - Vector(cam_target)).length
    floor_sz = max(18.0, dist * 4.5)
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=floor_sz)
    floor_mat = _make_solid_mat("StudioFloor", "#1d1f26", metallic=0.05, roughness=0.45)
    make_mesh_object("_StudioFloor", bm, floor_mat, smooth=False)

    # Three-point studio lighting scaled to subject distance
    def add_area_light(name, loc, target, energy, size, color):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        scene.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        direction = Vector(target) - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    scale2 = (dist / 8.0) ** 2
    t = Vector(cam_target)
    add_area_light(
        "_KeyLight",
        t + Vector((dist * 0.75, -dist * 0.85, dist * 0.85)),
        t,
        energy=1400.0 * scale2,
        size=dist * 0.45,
        color=(1.0, 0.94, 0.84),
    )
    add_area_light(
        "_FillLight",
        t + Vector((-dist * 0.90, -dist * 0.55, dist * 0.45)),
        t,
        energy=480.0 * scale2,
        size=dist * 0.65,
        color=(0.78, 0.88, 1.0),
    )
    add_area_light(
        "_RimLight",
        t + Vector((-dist * 0.35, dist * 0.95, dist * 0.75)),
        t,
        energy=750.0 * scale2,
        size=dist * 0.50,
        color=(1.0, 0.90, 0.72),
    )

    # Camera
    cam_data = bpy.data.cameras.new("_ShowcaseCam")
    cam_data.lens = lens
    cam_data.clip_start = 0.05
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("_ShowcaseCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = Vector(cam_pos)
    direction = Vector(cam_target) - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    os.makedirs(os.path.dirname(render_path), exist_ok=True)
    scene.render.filepath = render_path
    bpy.ops.render.render(write_still=True)
    print(f"[RENDER] Saved {render_path}")


def finalize_asset(root, blend_path, glb_path, render_path=None, do_render=False, cam_pos=None, cam_target=None, lens=45.0):
    ground_and_center(root, snap_xy=True)
    mesh_count, tris, min_v, max_v = compute_asset_stats(root)
    # Report exact glTF Y-up bbox (X=X, Y=Z, Z=-Y)
    gltf_min = (min_v.x, min_v.z, -max_v.y)
    gltf_max = (max_v.x, max_v.z, -min_v.y)
    print(
        f"[ASSET] {root.name}: {mesh_count} meshes, {tris:,} tris | "
        f"glTF Y-up X=[{gltf_min[0]:.3f}, {gltf_max[0]:.3f}] (W={gltf_max[0]-gltf_min[0]:.3f}m), "
        f"Y=[{gltf_min[1]:.3f}, {gltf_max[1]:.3f}] (H={gltf_max[1]-gltf_min[1]:.3f}m), "
        f"Z=[{gltf_min[2]:.3f}, {gltf_max[2]:.3f}] (D={gltf_max[2]-gltf_min[2]:.3f}m)"
    )

    os.makedirs(os.path.dirname(blend_path), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print(f"[BLEND] Saved {blend_path}")

    sz_mb = export_glb(glb_path)

    if do_render and render_path and cam_pos and cam_target:
        render_showcase(render_path, cam_pos, cam_target, lens=lens)

    return mesh_count, tris, sz_mb, gltf_min, gltf_max


def parse_args(default_out):
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=default_out, help="Output GLB file path")
    parser.add_argument("--render", action="store_true", help="Render Cycles showcase image")
    return parser.parse_args(argv)
