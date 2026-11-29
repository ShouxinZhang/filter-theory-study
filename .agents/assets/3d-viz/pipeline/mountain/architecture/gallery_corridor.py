#!/usr/bin/env python3
"""Build atomic LHS_Gallery_Corridor GLB asset (山腰杉木曲廊)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/architecture/gallery_corridor.glb")


def build_lhs_gallery_corridor(mats):
    root = bpy.data.objects.new("LHS_Gallery_Corridor", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_gran = bmesh.new()
    bm_metal = bmesh.new()
    bm_wood = bmesh.new()
    bm_glass = bmesh.new()
    bm_foliage = bmesh.new()

    # Graceful curved mountain-slope spine: total envelope = 11.0 m x 3.4 m, height = 4.20 m!
    L_HALF = 4.92
    BOW_Y = 0.34
    DECK_HALF_W = 1.32  # deck width 2.64 m, roof overhang depth ~3.36 m!
    DECK_Z = 0.36

    def spine_pos(s):
        """s in [-1, 1] -> (x, y) along corridor centerline + unit tangent & outward (+Y) normal."""
        x = s * L_HALF
        y = BOW_Y * (1.0 - s * s) - BOW_Y * 0.45
        dx = L_HALF
        dy = -2.0 * BOW_Y * s
        t = Vector((dx, dy, 0.0)).normalized()
        n = Vector((-t.y, t.x, 0.0)).normalized()  # points toward +Y scenic overlook!
        return Vector((x, y, 0.0)), t, n

    # 1. Deep Curved Granite Retaining Foundation Skirt (z = -2.85 m .. +0.38 m)
    n_seg = 16
    rings_plinth = []
    rings_coping = []
    for i in range(n_seg + 1):
        s = -1.0 + 2.0 * (i / float(n_seg))
        c, _, n = spine_pos(s)
        # Slight architectural batter outward at z = -2.85 m so foundation grips steep slopes
        p_bot_b = c - n * (DECK_HALF_W + 0.24) + Vector((0, 0, -2.85))
        p_bot_f = c + n * (DECK_HALF_W + 0.24) + Vector((0, 0, -2.85))
        p_top_f = c + n * (DECK_HALF_W + 0.02) + Vector((0, 0, DECK_Z - 0.06))
        p_top_b = c - n * (DECK_HALF_W + 0.02) + Vector((0, 0, DECK_Z - 0.06))
        rings_plinth.append([p_bot_b, p_bot_f, p_top_f, p_top_b])

        # Cantilevered beveled granite terrace deck slab (z = 0.30 .. 0.38 m)
        c_b0 = c - n * (DECK_HALF_W + 0.08) + Vector((0, 0, DECK_Z - 0.08))
        c_f0 = c + n * (DECK_HALF_W + 0.08) + Vector((0, 0, DECK_Z - 0.08))
        c_f1 = c + n * (DECK_HALF_W + 0.06) + Vector((0, 0, DECK_Z))
        c_b1 = c - n * (DECK_HALF_W + 0.06) + Vector((0, 0, DECK_Z))
        rings_coping.append([c_b0, c_f0, c_f1, c_b1])

    add_curved_loft(bm_gran, rings_plinth, closed_profile=True)
    add_curved_loft(bm_gran, rings_coping, closed_profile=True)
    # Cap both ends of plinth & coping cleanly
    for end_ring, rev in ((rings_plinth[0], True), (rings_plinth[-1], False), (rings_coping[0], True), (rings_coping[-1], False)):
        vs = [bm_gran.verts.new(pt) for pt in (reversed(end_ring) if rev else end_ring)]
        bm_gran.faces.new(vs)

    # Low front granite safety kerb along overlook edge + 2-step entry stairs at both +-X ends
    kerb_rings = []
    for i in range(n_seg + 1):
        s = -1.0 + 2.0 * (i / float(n_seg))
        c, _, n = spine_pos(s)
        k0 = c + n * (DECK_HALF_W - 0.14) + Vector((0, 0, DECK_Z))
        k1 = c + n * (DECK_HALF_W + 0.04) + Vector((0, 0, DECK_Z))
        k2 = c + n * (DECK_HALF_W + 0.04) + Vector((0, 0, DECK_Z + 0.14))
        k3 = c + n * (DECK_HALF_W - 0.14) + Vector((0, 0, DECK_Z + 0.14))
        kerb_rings.append([k0, k1, k2, k3])
    add_curved_loft(bm_gran, kerb_rings, closed_profile=True)
    for end_r, rev in ((kerb_rings[0], True), (kerb_rings[-1], False)):
        bm_gran.faces.new([bm_gran.verts.new(p) for p in (reversed(end_r) if rev else end_r)])

    # 2-Step Granite Entry Steps at both +-X ends
    for s_end in (-1.0, 1.0):
        c, t, n = spine_pos(s_end)
        out_t = t * s_end
        ang_z = math.atan2(out_t.y, out_t.x)
        # Step 1 (upper) & Step 2 (lower)
        add_box(bm_gran, c + out_t * 0.22 + Vector((0, 0, 0.11)), (0.38, 1.80, 0.22), rot_euler=(0, 0, ang_z), bevel=0.015)
        add_box(bm_gran, c + out_t * 0.56 + Vector((0, 0, 0.05)), (0.34, 1.80, 0.10), rot_euler=(0, 0, ang_z), bevel=0.012)
        # Deep solid step footing skirt down to -1.5 m
        add_box(bm_gran, c + out_t * 0.36 + Vector((0, 0, -0.78)), (0.76, 1.88, 1.56), rot_euler=(0, 0, ang_z))

    # Terminal Granite Planter Boxes flanking the rear corners (with lush trimmed shrubs)
    for s_end in (-0.90, 0.90):
        c, t, n = spine_pos(s_end)
        ang_z = math.atan2(t.y, t.x)
        p_ctr = c - n * 1.12 + Vector((0, 0, DECK_Z + 0.28))
        add_box(bm_gran, p_ctr, (0.95, 0.62, 0.56), rot_euler=(0, 0, ang_z), bevel=0.02)
        # Sculpted evergreen shrub mounds sitting cleanly in planter bed
        for sub_x in (-0.22, 0.22):
            sp_c = p_ctr + t * sub_x + Vector((0, 0, 0.34))
            res = bmesh.ops.create_icosphere(bm_foliage, subdivisions=2, radius=0.26, matrix=Matrix.Translation(sp_c))
            for v in res["verts"]:
                d = v.co - sp_c
                v.co = sp_c + Vector((d.x * 1.15, d.y * 0.92, d.z * 0.72))

    # 2. 5 Pairs of Slender Slate-Brown Columns + Angled Lingnan Knee-Braces
    col_s = [-0.88, -0.44, 0.0, 0.44, 0.88]
    COL_Y_FRONT = 1.08
    COL_Y_REAR = -1.08
    # Butterfly-lifted modern Lingnan roof pitch: rear beam z = 3.55 m -> front overhang ridge z = 4.02 m (fascia peaks at 4.20 m)
    Z_COL_REAR = 3.56
    Z_COL_FRONT = 3.92

    front_col_tops = []
    rear_col_tops = []
    for s in col_s:
        c, t, n = spine_pos(s)
        ang_z = math.atan2(t.y, t.x)

        pf_base = c + n * COL_Y_FRONT + Vector((0, 0, DECK_Z))
        pf_top = c + n * COL_Y_FRONT + Vector((0, 0, Z_COL_FRONT))
        pr_base = c + n * COL_Y_REAR + Vector((0, 0, DECK_Z))
        pr_top = c + n * COL_Y_REAR + Vector((0, 0, Z_COL_REAR))
        front_col_tops.append(pf_top)
        rear_col_tops.append(pr_top)

        # Granite plinth shoes + slender chamfered slate-brown steel/timber columns
        for pb, pt in ((pf_base, pf_top), (pr_base, pr_top)):
            add_box(bm_metal, pb + Vector((0, 0, 0.05)), (0.24, 0.24, 0.10), rot_euler=(0, 0, ang_z), bevel=0.01)
            add_beam_between(bm_metal, pb + Vector((0, 0, 0.08)), pt, 0.14, 0.14)

        # Transverse cantilevered roof rafters spanning beyond columns (-1.52 m rear to +1.56 m front => 3.40 m curved depth!)
        r_back = c - n * 1.50 + Vector((0, 0, 3.44))
        r_front = c + n * 1.56 + Vector((0, 0, 3.98))
        add_beam_between(bm_metal, r_back, r_front, 0.10, 0.14)

        # Delicate angled Lingnan diagonal knee-braces (斜撑) under transverse beams
        add_beam_between(bm_metal, pf_top - Vector((0, 0, 0.52)), pf_top - n * 0.44 - Vector((0, 0, 0.06)), 0.072, 0.072)
        add_beam_between(bm_metal, pr_top - Vector((0, 0, 0.48)), pr_top + n * 0.44 + Vector((0, 0, 0.08)), 0.072, 0.072)
        # Longitudinal knee braces along corridor spine
        for d_s in (-1.0, 1.0):
            if (s < -0.8 and d_s < 0) or (s > 0.8 and d_s > 0):
                continue
            add_beam_between(bm_metal, pf_top - Vector((0, 0, 0.44)), pf_top + t * (0.38 * d_s) - Vector((0, 0, 0.04)), 0.068, 0.068)
            add_beam_between(bm_metal, pr_top - Vector((0, 0, 0.42)), pr_top + t * (0.38 * d_s) - Vector((0, 0, 0.04)), 0.068, 0.068)

    # 3. Curved Longitudinal Slate-Brown Roof Beams & Crisp Upturned Fascia (height peaks cleanly at 4.20 m!)
    beam_lines = [
        (-1.50, 3.44, 0.09, 0.16),  # rear fascia beam
        (-1.04, 3.56, 0.12, 0.18),  # rear main girder
        (0.00, 3.74, 0.09, 0.14),   # central purlin
        (1.04, 3.90, 0.12, 0.18),   # front main girder
        (1.56, 4.02, 0.10, 0.18),   # front sweeping fascia (top = 4.18..4.20 m!)
    ]
    for y_off, z_b, bw, bh in beam_lines:
        prev_pt = None
        for i in range(n_seg + 1):
            s = -1.03 + 2.06 * (i / float(n_seg))  # spans ~10.2 m roof eaves
            c, _, n = spine_pos(s)
            # Subtle Lingnan upward lift (+0.07 m) at the two roof eaves termini for graceful silhouette!
            end_lift = 0.07 * (s ** 4)
            pt = c + n * y_off + Vector((0, 0, z_b + end_lift))
            if prev_pt is not None:
                add_beam_between(bm_metal, prev_pt, pt, bw, bh)
            prev_pt = pt

    # 4. 40 Warm Slatted Cedar Sun-Louver Roof Blades (遮阳雪松木格栅屋顶, prominent honey-cedar underside rhythm!)
    n_louvers = 40
    for i in range(n_louvers):
        s = -0.99 + 1.98 * (i / float(n_louvers - 1))
        c, _, n = spine_pos(s)
        end_lift = 0.07 * (s ** 4)
        p_back = c - n * 1.46 + Vector((0, 0, 3.48 + end_lift))
        p_front = c + n * 1.54 + Vector((0, 0, 4.04 + end_lift))
        add_beam_between(bm_wood, p_back, p_front, 0.068, 0.145)
    # Warm cedar underside edge trim strip along front & rear roof fascia so wood warmth pops in daylight!
    for y_trim, z_trim in ((-1.46, 3.38), (1.52, 3.95)):
        prev_pt = None
        for i in range(n_seg + 1):
            s = -1.02 + 2.04 * (i / float(n_seg))
            c, _, n = spine_pos(s)
            pt = c + n * y_trim + Vector((0, 0, z_trim + 0.07 * (s ** 4)))
            if prev_pt is not None:
                add_beam_between(bm_wood, prev_pt, pt, 0.065, 0.075)
            prev_pt = pt

    # Sleek bronze-tinted translucent rain-canopy glass strip over central walkway
    glass_rings = []
    for i in range(n_seg + 1):
        s = -1.0 + 2.0 * (i / float(n_seg))
        c, _, n = spine_pos(s)
        end_lift = 0.07 * (s ** 4)
        g_b = c - n * 1.12 + Vector((0, 0, 3.64 + end_lift))
        g_f = c + n * 1.16 + Vector((0, 0, 4.04 + end_lift))
        glass_rings.append([g_b, g_f])
    add_curved_loft(bm_glass, glass_rings, closed_profile=False)

    # 5. Rear Architectural Cedar Vertical Breeze-Screen Slats (on outer bays 0 & 3, leaving center bays airy)
    for s0, s1 in ((-0.84, -0.48), (0.48, 0.84)):
        n_slats = 9
        for k in range(n_slats):
            s = s0 + (s1 - s0) * (k / float(n_slats - 1))
            c, _, n = spine_pos(s)
            p_lo = c + n * (COL_Y_REAR - 0.03) + Vector((0, 0, DECK_Z + 0.05))
            p_hi = c + n * (COL_Y_REAR - 0.03) + Vector((0, 0, Z_COL_REAR - 0.12))
            add_beam_between(bm_wood, p_lo, p_hi, 0.048, 0.075)

    # 6. Warm Curved Slatted Cedar Viewing Benches along Rear Spine (all 4 bays)
    for bay in range(4):
        s_a = col_s[bay] + 0.055
        s_b = col_s[bay + 1] - 0.055
        # 3 slate-brown steel U-frame supports per bench bay
        for frac in (0.12, 0.50, 0.88):
            s = s_a + (s_b - s_a) * frac
            c, _, n = spine_pos(s)
            p_leg_r = c + n * (COL_Y_REAR + 0.08) + Vector((0, 0, DECK_Z))
            p_leg_f = c + n * (COL_Y_REAR + 0.54) + Vector((0, 0, DECK_Z))
            p_seat_r = p_leg_r + Vector((0, 0, 0.44))
            p_seat_f = p_leg_f + Vector((0, 0, 0.45))
            p_back_t = p_leg_r - n * 0.09 + Vector((0, 0, 0.88))
            add_beam_between(bm_metal, p_leg_r, p_seat_r, 0.06, 0.06)
            add_beam_between(bm_metal, p_leg_f, p_seat_f, 0.06, 0.06)
            add_beam_between(bm_metal, p_seat_r, p_seat_f, 0.06, 0.06)
            add_beam_between(bm_metal, p_seat_r, p_back_t, 0.055, 0.055)

        # 5 Curved oiled cedar seat slats + 3 backrest slats
        seat_offsets = [(0.11, 0.46), (0.21, 0.465), (0.31, 0.47), (0.41, 0.475), (0.51, 0.48)]
        back_offsets = [(0.05, 0.62), (0.01, 0.75), (-0.03, 0.87)]
        for y_rel, z_rel in seat_offsets:
            pts = []
            for j in range(5):
                s = s_a + (s_b - s_a) * (j / 4.0)
                c, _, n = spine_pos(s)
                pts.append(c + n * (COL_Y_REAR + y_rel) + Vector((0, 0, DECK_Z + z_rel)))
            for j in range(4):
                add_beam_between(bm_wood, pts[j], pts[j + 1], 0.075, 0.038)
        for y_rel, z_rel in back_offsets:
            pts = []
            for j in range(5):
                s = s_a + (s_b - s_a) * (j / 4.0)
                c, _, n = spine_pos(s)
                pts.append(c + n * (COL_Y_REAR + y_rel) + Vector((0, 0, DECK_Z + z_rel)))
            for j in range(4):
                add_beam_between(bm_wood, pts[j], pts[j + 1], 0.040, 0.088)

    # Low front overlook timber safety railing on outer bays (leaving center 2 bays open for entry/views)
    for bay in (0, 3):
        s_a = col_s[bay] + 0.04
        s_b = col_s[bay + 1] - 0.04
        for z_r, bm_t, rw, rh in ((DECK_Z + 0.96, bm_wood, 0.085, 0.055), (DECK_Z + 0.56, bm_metal, 0.036, 0.036)):
            pts = []
            for j in range(5):
                s = s_a + (s_b - s_a) * (j / 4.0)
                c, _, n = spine_pos(s)
                pts.append(c + n * COL_Y_FRONT + Vector((0, 0, z_r)))
            for j in range(4):
                add_beam_between(bm_t, pts[j], pts[j + 1], rw, rh)
        for frac in (0.25, 0.50, 0.75):
            s = s_a + (s_b - s_a) * frac
            c, _, n = spine_pos(s)
            add_beam_between(bm_metal, c + n * COL_Y_FRONT + Vector((0, 0, DECK_Z + 0.14)), c + n * COL_Y_FRONT + Vector((0, 0, DECK_Z + 0.95)), 0.036, 0.036)

    finish_mesh(bm_gran, "LHS_Gal_Granite", mats["granite_light"], parent=root, uv_box_scale=0.30, smooth=False)
    finish_mesh(bm_metal, "LHS_Gal_SlateMetal", mats["slate_metal"], parent=root, uv_box_scale=0.50, smooth=False)
    finish_mesh(bm_wood, "LHS_Gal_CedarWood", mats["cedar_wood"], parent=root, uv_box_scale=0.55, smooth=False)
    finish_mesh(bm_glass, "LHS_Gal_TintedGlass", mats["tinted_glass"], parent=root, uv_box_scale=0.40, smooth=False)
    finish_mesh(bm_foliage, "LHS_Gal_Foliage", mats["foliage_green"], parent=root, uv_box_scale=0.80, smooth=True)
    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    root = build_lhs_gallery_corridor(mats)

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
