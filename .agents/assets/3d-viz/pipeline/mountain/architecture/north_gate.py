#!/usr/bin/env python3
"""Build atomic LHS_North_Gate GLB asset (莲花山公园北门牌坊)."""

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
import numpy as np

from _common import (
    CJK_FONT_CANDIDATES,
    TASK_DIR,
    add_beam_between,
    add_box,
    add_curved_loft,
    add_cylinder_between,
    add_lathe,
    add_prism_ngon,
    apply_box_uv_faces,
    build_materials,
    clear_scene,
    ensure_uv_layer,
    export_glb,
    finish_mesh,
    generate_textures,
    parse_args,
)

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/architecture/north_gate.glb")


def add_hewn_granite_monolith(bm, center, radii, seed=10, flat_bottom_z=None, clamp_abs_y=None, subdiv=2):
    """
    Create a sculpted natural-hewn Lingnan granite landscape boulder/monolith
    with crisp chiseled cleavage planes (not a blobby potato!).
    """
    rng = np.random.default_rng(seed)
    cx, cy, cz = center
    rx, ry, rz = radii
    res = bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    verts = res["verts"]

    # Deterministic rock cleavage planes & layered strata offsets
    planes = []
    for _ in range(9):
        d = rng.normal(0.0, 1.0, size=3)
        d /= max(np.linalg.norm(d), 1e-6)
        cutoff = rng.uniform(0.68, 0.94)
        planes.append((Vector(d), cutoff))

    for v in verts:
        p = v.co.copy()
        # Apply chiseled planar facets
        for n_pl, cut in planes:
            proj = p.dot(n_pl)
            if proj > cut:
                p -= n_pl * (proj - cut) * 0.72
        # Subtle multi-frequency natural strata relief
        strata = (
            0.055 * math.sin(p.z * 7.5 + p.x * 2.4 + seed)
            + 0.045 * math.cos(p.x * 5.2 - p.y * 4.6 + seed * 1.7)
            + 0.030 * math.sin(p.y * 8.1 + p.z * 3.8)
        )
        p *= (1.0 + strata)
        # Scale to monolith proportions & translate
        co = Vector((cx + p.x * rx, cy + p.y * ry, cz + p.z * rz))
        if flat_bottom_z is not None and co.z < flat_bottom_z:
            co.z = flat_bottom_z
        if clamp_abs_y is not None:
            if co.y > clamp_abs_y:
                co.y = clamp_abs_y
            elif co.y < -clamp_abs_y:
                co.y = -clamp_abs_y
        v.co = co
    return verts


def add_stone_lantern(bm_gran, bm_glow, bm_gold, base_pos):
    """Add an authentic carved Lingnan hexagonal stone lantern (height 1.72 m)."""
    bx, by, bz = base_pos
    # Hexagonal stepped base plinth
    add_prism_ngon(bm_gran, (bx, by), bz, bz + 0.14, 0.34, 0.31, sides=6, phase_rad=0.0)
    add_prism_ngon(bm_gran, (bx, by), bz + 0.14, bz + 0.24, 0.27, 0.22, sides=6, phase_rad=0.0)
    # Tapered hexagonal stone shaft
    add_prism_ngon(bm_gran, (bx, by), bz + 0.24, bz + 0.88, 0.145, 0.115, sides=6, phase_rad=0.0)
    # Flared carved lotus tray (中台)
    add_prism_ngon(bm_gran, (bx, by), bz + 0.88, bz + 1.00, 0.15, 0.31, sides=6, phase_rad=0.0)
    add_prism_ngon(bm_gran, (bx, by), bz + 1.00, bz + 1.06, 0.31, 0.29, sides=6, phase_rad=0.0)
    # Open-windowed firebox: 6 slender corner stone pillars + warm glowing frosted lantern core
    for k in range(6):
        ang = k * (math.pi / 3.0)
        px = bx + math.cos(ang) * 0.21
        py = by + math.sin(ang) * 0.21
        add_cylinder_between(bm_gran, (px, py, bz + 1.06), (px, py, bz + 1.40), 0.026, 0.024, segments=6)
    add_prism_ngon(bm_glow, (bx, by), bz + 1.07, bz + 1.39, 0.165, 0.165, sides=6, phase_rad=0.0)
    # Swept upturned hexagonal stone roof cap (笠盖)
    add_prism_ngon(bm_gran, (bx, by), bz + 1.38, bz + 1.48, 0.44, 0.34, sides=6, phase_rad=0.0)
    add_prism_ngon(bm_gran, (bx, by), bz + 1.48, bz + 1.62, 0.34, 0.09, sides=6, phase_rad=0.0)
    # Golden lotus bud finial (宝珠)
    add_lathe(
        bm_gold,
        (bx, by),
        [(0.075, bz + 1.61), (0.092, bz + 1.67), (0.055, bz + 1.72), (0.015, bz + 1.77)],
        sides=10,
    )


def create_3d_sign_text_mesh(text_str, font_path, size_m, extrude_m, center_pos, face_sign=1.0):
    """
    Create a crisp low-poly 3D extruded mesh from system CJK/Latin font for the brushed-bronze plaque.
    Returns a Blender mesh object or None on failure.
    """
    try:
        curve = bpy.data.curves.new(name=f"Txt_{text_str[:6]}", type="FONT")
        curve.body = text_str
        curve.size = size_m
        curve.extrude = extrude_m
        curve.bevel_depth = 0.0
        curve.bevel_resolution = 0
        curve.resolution_u = 2
        curve.align_x = "CENTER"
        curve.align_y = "CENTER"
        if font_path and os.path.exists(font_path):
            fnt = bpy.data.fonts.load(font_path, check_existing=True)
            curve.font = fnt
        obj = bpy.data.objects.new(f"TxtObj_{text_str[:6]}", curve)
        bpy.context.scene.collection.objects.link(obj)
        # Rotate upright to face +Y (face_sign = +1) or -Y (face_sign = -1)
        obj.location = Vector(center_pos)
        if face_sign > 0:
            obj.rotation_euler = (math.pi * 0.5, 0.0, math.pi)
        else:
            obj.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
        bpy.context.view_layer.update()
        # Convert curve to mesh using evaluated depsgraph
        deps = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(deps)
        tmp_mesh = bpy.data.meshes.new_from_object(eval_obj)
        # Bake world transform into mesh vertices
        tmp_mesh.transform(obj.matrix_world)
        # Remove temporary curve object
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.curves.remove(curve, do_unlink=True)
        return tmp_mesh
    except Exception as exc:
        print(f"[WARN] 3D text generation failed for '{text_str}': {exc}")
        return None


def build_lhs_north_gate(mats):
    root = bpy.data.objects.new("LHS_North_Gate", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_mono = bmesh.new()
    bm_gran = bmesh.new()
    bm_bronze = bmesh.new()
    bm_gold = bmesh.new()
    bm_glow = bmesh.new()
    bm_foliage = bmesh.new()
    bm_flower = bmesh.new()

    # 1. Deep Continuous Granite & Boulder Foundation Skirt (z = -2.85 m .. 0.00 m, width = 10.50 m)
    # Main central threshold & pier footing
    add_box(bm_gran, (0.0, 0.0, -1.425), (10.48, 3.10, 2.85), bevel=0.04)
    # Dressed granite trailhead threshold paving pad (z = 0.00 .. 0.10 m) spanning portal opening
    add_box(bm_gran, (0.0, 0.0, 0.05), (4.60, 3.30, 0.10), bevel=0.02)
    # Threshold entry steps front & back
    for sy in (-1.0, 1.0):
        add_box(bm_gran, (0.0, sy * 1.72, 0.025), (4.20, 0.34, 0.05), bevel=0.01)

    # 2. Monumental Natural-Hewn Lingnan Granite Arch Piers & Cantilevered Boulder Crown (height 5.40 m!)
    # Clear portal opening: x in [-1.85, +1.85] (width 3.70 m), clear headroom z = 3.42 m
    # Left Pier (x ~ -2.55 m, sculpted towering cliff monolith rising to z = 4.35 m)
    add_hewn_granite_monolith(bm_mono, (-2.68, 0.0, 1.85), (1.02, 1.15, 2.38), seed=31, flat_bottom_z=-0.20)
    add_hewn_granite_monolith(bm_mono, (-2.38, -0.10, 3.15), (0.85, 0.96, 1.25), seed=32)
    add_hewn_granite_monolith(bm_mono, (-3.15, 0.15, 0.85), (0.72, 0.88, 1.05), seed=33, flat_bottom_z=-0.10)

    # Right Pier (x ~ +2.55 m, slightly asymmetric natural Lingnan balance rising to z = 4.55 m)
    add_hewn_granite_monolith(bm_mono, (2.68, 0.0, 1.95), (1.04, 1.16, 2.48), seed=41, flat_bottom_z=-0.20)
    add_hewn_granite_monolith(bm_mono, (2.40, 0.08, 3.25), (0.86, 0.95, 1.32), seed=42)
    add_hewn_granite_monolith(bm_mono, (3.18, -0.12, 0.92), (0.74, 0.86, 1.12), seed=43, flat_bottom_z=-0.10)

    # Dressed architectural granite inner portal jamb collars (clean modern-Lingnan craft contrast!)
    for sx in (-1.0, 1.0):
        add_box(bm_gran, (sx * 1.92, 0.0, 1.72), (0.36, 1.56, 3.44), bevel=0.03)
        add_box(bm_gran, (sx * 1.96, 0.0, 3.44), (0.56, 1.72, 0.18), bevel=0.025)
        # Architectural bronze cradle brackets supporting the monumental lintel arch
        add_box(bm_bronze, (sx * 1.90, 0.0, 3.55), (0.66, 1.82, 0.12), bevel=0.015)

    # Monumental Natural-Hewn Granite Lintel Arch Crown (spanning x in [-3.4, +3.4], peaking cleanly at z = 5.40 m!)
    # Clamp abs(y) <= 0.90 m on the lintel blocks so the brushed-bronze plaque & 3D gold letters sit 100% proud and unclipped!
    add_hewn_granite_monolith(bm_mono, (0.0, 0.0, 4.42), (2.55, 1.06, 0.92), seed=51, clamp_abs_y=0.90, subdiv=3)
    add_hewn_granite_monolith(bm_mono, (-1.85, -0.05, 4.20), (1.58, 0.98, 0.78), seed=52, clamp_abs_y=0.90, subdiv=2)
    add_hewn_granite_monolith(bm_mono, (1.88, 0.06, 4.24), (1.62, 1.00, 0.80), seed=53, clamp_abs_y=0.90, subdiv=2)
    # Clean dressed granite underside arch soffit lintel (z = 3.52 .. 3.74 m) so portal ceiling is crisp
    add_box(bm_gran, (0.0, 0.0, 3.62), (4.40, 1.58, 0.22), bevel=0.02)

    # 3. Brushed-Bronze Signage Plaque (mounted prominently on BOTH +Y front & -Y rear faces of lintel!)
    # Plaque dimensions: 3.46 m wide x 1.00 m tall, centered at z = 4.24 m
    uv_br = ensure_uv_layer(bm_bronze)
    for face_sign in (1.0, -1.0):
        py_base = face_sign * 0.98
        # Heavy bronze mounting frame box
        add_box(bm_bronze, (0.0, py_base, 4.24), (3.46, 0.18, 1.00), bevel=0.02)
        # Recessed UV-mapped front signage face plate (with golden double border texture)
        w_p, h_p = 1.66, 0.45
        y_face = py_base + face_sign * 0.095
        if face_sign > 0:
            v0 = bm_bronze.verts.new((w_p, y_face, 4.24 - h_p))
            v1 = bm_bronze.verts.new((-w_p, y_face, 4.24 - h_p))
            v2 = bm_bronze.verts.new((-w_p, y_face, 4.24 + h_p))
            v3 = bm_bronze.verts.new((w_p, y_face, 4.24 + h_p))
        else:
            v0 = bm_bronze.verts.new((-w_p, y_face, 4.24 - h_p))
            v1 = bm_bronze.verts.new((w_p, y_face, 4.24 - h_p))
            v2 = bm_bronze.verts.new((w_p, y_face, 4.24 + h_p))
            v3 = bm_bronze.verts.new((-w_p, y_face, 4.24 + h_p))
        fp = bm_bronze.faces.new((v0, v1, v2, v3))
        for loop, uv in zip(fp.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
            loop[uv_br].uv = uv

        # Gilded bronze top & bottom horizontal accent trim bars + 4 corner rivets
        add_box(bm_gold, (0.0, py_base + face_sign * 0.09, 4.24 + 0.48), (3.48, 0.05, 0.048), bevel=0.008)
        add_box(bm_gold, (0.0, py_base + face_sign * 0.09, 4.24 - 0.48), (3.48, 0.05, 0.048), bevel=0.008)
        for rx in (-1.56, 1.56):
            for rz in (3.86, 4.62):
                add_cylinder_between(
                    bm_gold,
                    (rx, py_base + face_sign * 0.08, rz),
                    (rx, py_base + face_sign * 0.128, rz),
                    0.032,
                    0.026,
                    segments=8,
                )

    # 3D Gilded-Bronze Extruded Lettering ("莲花山公园" & "LIANHUASHAN PARK") — bold, Simplified Chinese, 100% clear!
    cjk_font = next((p for p in CJK_FONT_CANDIDATES if os.path.exists(p)), None)
    for face_sign in (1.0, -1.0):
        y_txt = face_sign * 1.095
        m_cn = create_3d_sign_text_mesh("莲 花 山 公 园", cjk_font, 0.46, 0.020, (0.0, y_txt, 4.38), face_sign=face_sign)
        m_en = create_3d_sign_text_mesh("LIANHUASHAN PARK", cjk_font, 0.175, 0.015, (0.0, y_txt, 3.96), face_sign=face_sign)
        for tm in (m_cn, m_en):
            if tm is not None:
                bm_gold.from_mesh(tm)
                bpy.data.meshes.remove(tm, do_unlink=True)

    # 4. Flanking Two-Tier Terraced Granite Planter Walls (total gate width = 10.50 m: x in [-5.25, +5.25])
    rng_sh = np.random.default_rng(777)
    for sx in (-1.0, 1.0):
        # Inner tall planter wall tier (x in [2.95, 4.35], height 1.18 m)
        add_box(bm_gran, (sx * 3.65, 0.20, 0.58), (1.42, 1.95, 1.16), bevel=0.025)
        add_box(bm_gran, (sx * 3.65, 0.20, 1.18), (1.52, 2.05, 0.10), bevel=0.02)  # cantilevered granite cap
        # Outer stepped lower planter wall tier (x in [4.25, 5.20], height 0.78 m -> outer lip hits exact +-5.25 m!)
        add_box(bm_gran, (sx * 4.72, 0.35, 0.38), (0.98, 1.56, 0.76), bevel=0.025)
        add_box(bm_gran, (sx * 4.72, 0.35, 0.78), (1.06, 1.66, 0.09), bevel=0.018)
        # Front lantern pedestal pier projecting forward at (x = +-3.62, y = +1.16, z = 0.0 .. 1.24 m)
        add_box(bm_gran, (sx * 3.62, 1.16, 0.62), (0.86, 0.86, 1.24), bevel=0.025)
        add_box(bm_gran, (sx * 3.62, 1.16, 1.26), (0.94, 0.94, 0.08), bevel=0.018)

        # 5. Ornamental Carved Lingnan Stone Lanterns atop both front flanking piers!
        add_stone_lantern(bm_gran, bm_glow, bm_gold, (sx * 3.62, 1.16, 1.30))

        # Layered organic Lingnan subtropical planter shrubs + cascading bougainvillea blossoms!
        tuft_centers = [
            # Inner tier dense clipped evergreen shrubs
            (sx * 3.55, -0.18, 1.35, 0.36), (sx * 3.92, -0.25, 1.44, 0.34),
            (sx * 3.72, 0.18, 1.36, 0.32), (sx * 4.08, 0.12, 1.30, 0.30),
            (sx * 3.38, -0.45, 1.32, 0.28),
            # Outer tier cascading garden bed
            (sx * 4.55, 0.12, 0.94, 0.32), (sx * 4.86, 0.32, 0.98, 0.30),
            (sx * 4.66, 0.64, 0.92, 0.28), (sx * 4.92, 0.74, 0.88, 0.25),
            (sx * 4.44, 0.50, 0.90, 0.26), (sx * 4.80, -0.05, 0.96, 0.29),
        ]
        for bx, by, bz, rad in tuft_centers:
            res = bmesh.ops.create_icosphere(bm_foliage, subdivisions=1, radius=rad)
            for v in res["verts"]:
                p = v.co
                wob = 0.84 + 0.32 * float(rng_sh.random())
                v.co = Vector((bx + p.x * 1.15 * wob, by + p.y * 1.05 * wob, bz + p.z * 0.76 * wob))

        # Delicate multi-cluster Shenzhen magenta bougainvillea blooms crowning the greenery
        flower_pts = [
            (sx * 4.52, 0.72, 1.08, 0.13), (sx * 4.68, 0.82, 1.02, 0.11),
            (sx * 4.88, 0.50, 1.12, 0.14), (sx * 4.98, 0.32, 1.06, 0.12),
            (sx * 4.74, 0.24, 1.15, 0.13), (sx * 3.96, -0.15, 1.62, 0.14),
            (sx * 3.74, -0.35, 1.56, 0.13), (sx * 4.10, 0.05, 1.52, 0.12),
        ]
        for fx, fy, fz, fr in flower_pts:
            res = bmesh.ops.create_icosphere(bm_flower, subdivisions=1, radius=fr)
            for v in res["verts"]:
                p = v.co
                wob = 0.85 + 0.30 * float(rng_sh.random())
                v.co = Vector((fx + p.x * wob, fy + p.y * wob, fz + p.z * 0.75 * wob))

    finish_mesh(bm_mono, "LHS_Gate_Monolith", mats["granite_monolith"], parent=root, uv_box_scale=0.22, smooth=False)
    finish_mesh(bm_gran, "LHS_Gate_GraniteLight", mats["granite_light"], parent=root, uv_box_scale=0.34, smooth=False)
    finish_mesh(bm_bronze, "LHS_Gate_BronzePlaque", mats["bronze_plaque"], parent=root, uv_box_scale=0.0, smooth=False)
    finish_mesh(bm_gold, "LHS_Gate_GoldLetters", mats["gold_gilt"], parent=root, uv_box_scale=0.50, smooth=False)
    finish_mesh(bm_glow, "LHS_Gate_LanternGlow", mats["lantern_glow"], parent=root, uv_box_scale=0.50, smooth=False)
    finish_mesh(bm_foliage, "LHS_Gate_Foliage", mats["foliage_green"], parent=root, uv_box_scale=0.80, smooth=True)
    finish_mesh(bm_flower, "LHS_Gate_Bougainvillea", mats["bougainvillea"], parent=root, uv_box_scale=0.80, smooth=True)
    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    root = build_lhs_north_gate(mats)

    tris = 0
    min_v = Vector((float("inf"), float("inf"), float("inf")))
    max_v = Vector((float("-inf"), float("-inf"), float("-inf")))
    for ch in root.children:
        ch.data.calc_loop_triangles()
        tris += len(ch.data.loop_triangles)
        for v in ch.data.vertices:
            min_v.x = min(min_v.x, v.co.x)
            min_v.y = min(min_v.y, v.co.y)
            min_v.z = min(min_v.z, v.co.z)
            max_v.x = max(max_v.x, v.co.x)
            max_v.y = max(max_v.y, v.co.y)
            max_v.z = max(max_v.z, v.co.z)
    print(
        f"[ASSET] {root.name}: {len(root.children)} meshes, {tris:,} tris, "
        f"X=[{min_v.x:.2f},{max_v.x:.2f}] ({max_v.x - min_v.x:.2f}m), "
        f"Y=[{min_v.y:.2f},{max_v.y:.2f}] ({max_v.y - min_v.y:.2f}m), "
        f"Z=[{min_v.z:.2f},{max_v.z:.2f}] (H={max_v.z:.2f}m)"
    )

    export_glb(args.out)


if __name__ == "__main__":
    main()
