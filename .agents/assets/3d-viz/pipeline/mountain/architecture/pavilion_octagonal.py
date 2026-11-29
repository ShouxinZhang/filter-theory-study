#!/usr/bin/env python3
"""Build atomic LHS_Pavilion_Octagonal GLB asset (岭南翠瓦八角凉亭)."""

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

GLB_OUT = os.path.join(TASK_DIR, "outputs/web/assets/mountain/architecture/pavilion_octagonal.glb")


def build_octagonal_swept_roof(
    bm_tile,
    bm_gold,
    bm_wood,
    r_inner,
    z_inner,
    r_outer,
    z_outer,
    corner_lift=0.34,
    sag=0.22,
    n_rad=9,
    n_sub=10,
    rib_count_per_face=7,
    is_upper=False,
):
    """
    Build an authentic sweeping upturned Lingnan octagonal ceramic-tile roof with:
      - Catenary concave slope (举折) + dramatic upturned flying corner eaves (飞檐翘角)
      - Proper radial tile UVs (aligned along slope & across facets)
      - Solid soffit underside + timber rafters
      - 3D barrel-tile ridge flutes along each facet + wadang circular eave end-caps
      - 8 bold hip ridges (垂脊) with upturned Lingnan corner curl finials
    """
    uv_tile = ensure_uv_layer(bm_tile)
    phase = math.pi / 8.0  # vertices at 22.5 + k*45 deg => flat faces align with +-X, +-Y!
    thickness = 0.095 if not is_upper else 0.088

    def eval_roof_pt(k_face, s, t):
        """
        k_face in 0..7, s in [0,1] along face edge (0 and 1 are octagonal corners),
        t in [0,1] from inner neck (0) to outer eave edge (1).
        """
        a0 = phase + k_face * (math.pi / 4.0)
        a1 = phase + (k_face + 1) * (math.pi / 4.0)
        # Corner vertices on unit octagon
        c0 = Vector((math.cos(a0), math.sin(a0), 0.0))
        c1 = Vector((math.cos(a1), math.sin(a1), 0.0))
        dir_xy = c0 * (1.0 - s) + c1 * s

        # Slight flare outward at the flying eave corners
        corner_prox = abs(2.0 * s - 1.0)  # 0 at face center, 1 at octagonal corners
        corner_flare = (corner_prox ** 2.6) * (t ** 2.2) * (0.24 if not is_upper else 0.19)
        r = r_inner + (r_outer - r_inner) * t + corner_flare

        # Authentic concave catenary slope + soaring upturned corner eaves!
        # Linear z drop - concave sag + upward corner curl near outer eave
        z_lin = z_inner + (z_outer - z_inner) * t
        z_curve = -sag * math.sin(math.pi * t) * (1.0 - 0.35 * corner_prox)
        # Extra upward swoop of the entire eave edge near t -> 1, strongest at corners
        z_eave_curl = corner_lift * (t ** 2.6) * (0.18 + 0.82 * (corner_prox ** 2.2))
        z = z_lin + z_curve + z_eave_curl

        return Vector((dir_xy.x * r, dir_xy.y * r, z))

    # Build top glazed tile surface + solid dark soffit underside + fascia rim for all 8 facets
    for k in range(8):
        top_grid = []
        bot_grid = []
        for it in range(n_rad + 1):
            t = it / float(n_rad)
            row_t = []
            row_b = []
            for js in range(n_sub + 1):
                s = js / float(n_sub)
                pt = eval_roof_pt(k, s, t)
                row_t.append(bm_tile.verts.new(pt))
                row_b.append(bm_wood.verts.new(pt - Vector((0.0, 0.0, thickness))))
            top_grid.append(row_t)
            bot_grid.append(row_b)

        u_reps = 1.65 if not is_upper else 1.20
        v_reps = 1.40 if not is_upper else 1.15
        for it in range(n_rad):
            v0 = (it / float(n_rad)) * v_reps
            v1 = ((it + 1) / float(n_rad)) * v_reps
            for js in range(n_sub):
                u0 = (js / float(n_sub)) * u_reps
                u1 = ((js + 1) / float(n_sub)) * u_reps
                # Top tile face
                ft = bm_tile.faces.new((
                    top_grid[it][js],
                    top_grid[it + 1][js],
                    top_grid[it + 1][js + 1],
                    top_grid[it][js + 1],
                ))
                for loop, uv in zip(ft.loops, [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]):
                    loop[uv_tile].uv = uv
                # Underside wooden soffit face (reversed winding)
                bm_wood.faces.new((
                    bot_grid[it][js],
                    bot_grid[it][js + 1],
                    bot_grid[it + 1][js + 1],
                    bot_grid[it + 1][js],
                ))

        # Fascia rim closing outer eave edge (t = 1)
        for js in range(n_sub):
            p_t0 = eval_roof_pt(k, js / float(n_sub), 1.0)
            p_t1 = eval_roof_pt(k, (js + 1) / float(n_sub), 1.0)
            p_b0 = p_t0 - Vector((0.0, 0.0, thickness))
            p_b1 = p_t1 - Vector((0.0, 0.0, thickness))
            fv = [
                bm_wood.verts.new(p_t0),
                bm_wood.verts.new(p_b0),
                bm_wood.verts.new(p_b1),
                bm_wood.verts.new(p_t1),
            ]
            bm_wood.faces.new(fv)

        # 3D Barrel-Tile Ridge Flutes (筒瓦) + Wadang circular eave caps + underside rafters
        for ri in range(1, rib_count_per_face):
            s = ri / float(rib_count_per_face)
            pts = [eval_roof_pt(k, s, it / 4.0) + Vector((0.0, 0.0, 0.032)) for it in range(5)]
            rad_rib = 0.035 if not is_upper else 0.028
            for seg in range(len(pts) - 1):
                add_cylinder_between(bm_tile, pts[seg], pts[seg + 1], rad_rib, rad_rib, segments=5, cap_ends=(seg == len(pts) - 2))
            # Circular gold-accented wadang (瓦当) medallion at eave drip tip!
            p_end = pts[-1]
            p_dir = (pts[-1] - pts[-2]).normalized()
            add_cylinder_between(
                bm_gold,
                p_end - p_dir * 0.02,
                p_end + p_dir * 0.028,
                rad_rib * 1.18,
                rad_rib * 1.05,
                segments=6,
                cap_ends=True,
            )

        # Exposed carved wooden ceiling rafters (椽子) cleanly tucked under the soffit
        n_rafters = 5 if not is_upper else 4
        for rf in range(1, n_rafters):
            s = rf / float(n_rafters)
            p_in = eval_roof_pt(k, s, 0.14) - Vector((0.0, 0.0, thickness + 0.045))
            p_out = eval_roof_pt(k, s, 0.94) - Vector((0.0, 0.0, thickness + 0.045))
            add_beam_between(bm_wood, p_in, p_out, 0.045, 0.052)

    # 8 Bold Sweeping Hip Ridges (垂脊) + Upturned Lingnan Flying Corner Finials (翘角吻兽)
    for k in range(8):
        ridge_pts = []
        n_rseg = 6
        for it in range(n_rseg + 1):
            t = it / float(n_rseg)
            pt = eval_roof_pt(k, 0.0, t) + Vector((0.0, 0.0, 0.075 if not is_upper else 0.065))
            ridge_pts.append(pt)
        w_r = 0.115 if not is_upper else 0.095
        h_r = 0.135 if not is_upper else 0.115
        for it in range(n_rseg):
            add_beam_between(bm_tile, ridge_pts[it], ridge_pts[it + 1], w_r, h_r)
        # Golden ridge crest bead running along top of hip ridge
        for it in range(n_rseg):
            add_cylinder_between(
                bm_gold,
                ridge_pts[it] + Vector((0.0, 0.0, h_r * 0.52)),
                ridge_pts[it + 1] + Vector((0.0, 0.0, h_r * 0.52)),
                0.022,
                0.022,
                segments=5,
                cap_ends=False,
            )
        # Dramatic upturned Lingnan corner curl-finial (飞檐翘角) soaring at outer corner tip!
        p_tip = ridge_pts[-1]
        a0 = phase + k * (math.pi / 4.0)
        out_dir = Vector((math.cos(a0), math.sin(a0), 0.0))
        p_c1 = p_tip + out_dir * (0.19 if not is_upper else 0.15) + Vector((0.0, 0.0, 0.15 if not is_upper else 0.12))
        p_c2 = p_c1 + out_dir * (0.09 if not is_upper else 0.07) + Vector((0.0, 0.0, 0.20 if not is_upper else 0.16))
        p_c3 = p_c2 - out_dir * 0.05 + Vector((0.0, 0.0, 0.10 if not is_upper else 0.08))
        add_cylinder_between(bm_tile, p_tip, p_c1, 0.066, 0.050, segments=6, cap_ends=True)
        add_cylinder_between(bm_tile, p_c1, p_c2, 0.048, 0.030, segments=6, cap_ends=True)
        add_cylinder_between(bm_gold, p_c2, p_c3, 0.032, 0.012, segments=6, cap_ends=True)


def build_lhs_pavilion_octagonal(mats):
    root = bpy.data.objects.new("LHS_Pavilion_Octagonal", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (0.0, 0.0, 0.0)

    bm_gran = bmesh.new()
    bm_red = bmesh.new()
    bm_wood = bmesh.new()
    bm_tile = bmesh.new()
    bm_plaster = bmesh.new()
    bm_gold = bmesh.new()

    phase = math.pi / 8.0  # Flat edges at +-X, +-Y, +-45 deg

    # 1. Deep Mountain-Slope Octagonal Granite Plinth Skirt (z = -2.85 m .. 0.00 m)
    # Slight architectural batter outward towards base so it anchors like a cliff bastion!
    add_prism_ngon(bm_gran, (0.0, 0.0), -2.85, -0.02, 3.60, 3.34, sides=8, phase_rad=phase)
    # Decorative recessed masonry belt courses along the retaining skirt
    for z_belt in (-1.95, -1.05):
        add_prism_ngon(bm_gran, (0.0, 0.0), z_belt - 0.06, z_belt + 0.06, 3.55, 3.55, sides=8, phase_rad=phase)

    # 2. Tiered Octagonal Granite Foundation Platform (z = 0.00 m .. 0.68 m)
    add_prism_ngon(bm_gran, (0.0, 0.0), -0.02, 0.32, 3.36, 3.34, sides=8, phase_rad=phase)
    add_prism_ngon(bm_gran, (0.0, 0.0), 0.30, 0.37, 3.42, 3.40, sides=8, phase_rad=phase)  # lower coping lip
    add_prism_ngon(bm_gran, (0.0, 0.0), 0.36, 0.66, 3.04, 3.00, sides=8, phase_rad=phase)
    add_prism_ngon(bm_gran, (0.0, 0.0), 0.64, 0.70, 3.08, 3.06, sides=8, phase_rad=phase)  # upper terrace deck lip
    # Central octagonal stone floor medallion inlay
    add_prism_ngon(bm_gran, (0.0, 0.0), 0.70, 0.725, 1.35, 1.32, sides=8, phase_rad=phase)

    # 3. 3-Step Entry Stairs + Stepped Granite Cheek Walls on Front (+Y) and Rear (-Y)
    # Flat face apothem of upper platform (r=3.06) is 3.06 * cos(22.5 deg) = 2.827 m
    for sign_y in (1.0, -1.0):
        stair_w = 1.62
        # Deep solid stair foundation block down to z = -1.6 m so stairs never float on slope
        add_box(bm_gran, (0.0, sign_y * 3.22, -0.78), (stair_w + 0.44, 1.25, 1.64), bevel=0.02)
        # 3 crisp beveled granite risers climbing from z = 0.00 to z = 0.68 m
        step_specs = [
            (0.11, 0.22, 3.58, 0.38),
            (0.22, 0.45, 3.26, 0.38),
            (0.34, 0.68, 2.94, 0.42),
        ]
        for z_mid_dummy, z_top, y_c, depth in step_specs:
            h_s = z_top
            add_box(bm_gran, (0.0, sign_y * y_c, h_s * 0.5), (stair_w, depth, h_s), bevel=0.015)
        # Flanking carved granite cheek walls (垂带石)
        for sign_x in (-1.0, 1.0):
            cx = sign_x * (stair_w * 0.5 + 0.13)
            add_box(bm_gran, (cx, sign_y * 3.00, 0.42), (0.24, 0.55, 0.84), bevel=0.02)
            add_box(bm_gran, (cx, sign_y * 3.45, 0.26), (0.24, 0.48, 0.52), bevel=0.02)
            add_box(bm_gran, (cx, sign_y * 3.74, 0.15), (0.24, 0.22, 0.30), bevel=0.02)

    # 4. 8 Carved Granite Drum Column Bases (柱础) + 8 Cinnabar-Red Lacquered Columns
    r_col = 2.40
    col_pts = []
    for k in range(8):
        ang = phase + k * (math.pi / 4.0)
        cx, cy = math.cos(ang) * r_col, math.sin(ang) * r_col
        col_pts.append(Vector((cx, cy, 0.0)))

        # Octagonal plinth + lathe-turned carved granite lotus drum base (z = 0.70 .. 0.96 m)
        add_prism_ngon(bm_gran, (cx, cy), 0.69, 0.78, 0.24, 0.22, sides=8, phase_rad=phase)
        add_lathe(
            bm_gran,
            (cx, cy),
            [(0.19, 0.78), (0.215, 0.84), (0.205, 0.90), (0.165, 0.95), (0.155, 0.96)],
            sides=14,
        )
        # Gilded bronze collar ring at column foot
        add_lathe(bm_gold, (cx, cy), [(0.158, 0.955), (0.164, 0.98), (0.152, 1.00)], sides=14)

        # Cinnabar-red cylindrical lacquered column (z = 0.96 .. 3.86 m) with subtle entasis
        add_lathe(
            bm_red,
            (cx, cy),
            [(0.148, 0.96), (0.146, 2.20), (0.138, 3.45), (0.132, 3.86)],
            sides=16,
        )
        # Column top gilded collar + capital block
        add_lathe(bm_gold, (cx, cy), [(0.142, 3.54), (0.150, 3.57), (0.142, 3.60)], sides=14)

    # 5. Traditional Wooden Meirenkao (美人靠) Curved Perimeter Bench Railings on 6 non-stair sides
    # Note: phase = 22.5 deg => face k connects vertex k to k+1:
    # k=0: 22.5 -> 67.5 (NE), k=1: 67.5 -> 112.5 (+Y NORTH STAIR!), k=5: 247.5 -> 292.5 (-Y SOUTH STAIR!)
    for k in range(8):
        p0 = col_pts[k]
        p1 = col_pts[(k + 1) % 8]
        mid = (p0 + p1) * 0.5
        edge_vec = (p1 - p0)
        edge_len = edge_vec.length
        t_dir = edge_vec / edge_len
        out_dir = Vector((mid.x, mid.y, 0.0)).normalized()

        # Upper lintel tie beams (额枋) + hanging carved fretwork (挂落) on ALL 8 sides
        add_beam_between(bm_red, p0 + Vector((0, 0, 3.58)), p1 + Vector((0, 0, 3.58)), 0.14, 0.22)
        add_beam_between(bm_red, p0 + Vector((0, 0, 3.82)), p1 + Vector((0, 0, 3.82)), 0.16, 0.18)
        # Cream-white Lingnan frieze panel between upper & lower lintels
        add_beam_between(bm_plaster, p0 + Vector((0, 0, 3.70)), p1 + Vector((0, 0, 3.70)), 0.10, 0.14)
        # Carved Queti (雀替) ornamental corner brackets flanking each column top
        for end_p, dir_s in ((p0, t_dir), (p1, -t_dir)):
            q_a = end_p + dir_s * 0.12 + Vector((0, 0, 3.44))
            q_b = end_p + dir_s * 0.48 + Vector((0, 0, 3.44))
            q_c = end_p + dir_s * 0.12 + Vector((0, 0, 3.16))
            add_beam_between(bm_wood, q_a, q_b, 0.08, 0.12)
            add_beam_between(bm_gold, q_c, q_b - Vector((0, 0, 0.05)), 0.05, 0.08)

        # Skip bench railings on the two stair entry bays (k=1 is +Y, k=5 is -Y)
        if k in (1, 5):
            continue

        # Inset start/end slightly from columns
        a0 = p0 + t_dir * 0.15
        a1 = p1 - t_dir * 0.15

        # Bench Seat (z = 1.12 m, 4 warm oiled cedar slats spanning bay)
        for s_off in (-0.16, -0.05, 0.06, 0.17):
            s_p0 = a0 + out_dir * s_off + Vector((0, 0, 1.12))
            s_p1 = a1 + out_dir * s_off + Vector((0, 0, 1.12))
            add_beam_between(bm_wood, s_p0, s_p1, 0.085, 0.042)
        # Front seat fascia apron & under-seat supports
        add_beam_between(bm_red, a0 - out_dir * 0.19 + Vector((0, 0, 1.07)), a1 - out_dir * 0.19 + Vector((0, 0, 1.07)), 0.05, 0.09)
        for frac in (0.08, 0.50, 0.92):
            base_pt = a0.lerp(a1, frac)
            add_beam_between(bm_red, base_pt - out_dir * 0.15 + Vector((0, 0, 0.70)), base_pt - out_dir * 0.15 + Vector((0, 0, 1.08)), 0.07, 0.07)
            add_beam_between(bm_red, base_pt + out_dir * 0.15 + Vector((0, 0, 0.70)), base_pt + out_dir * 0.15 + Vector((0, 0, 1.08)), 0.07, 0.07)
            add_beam_between(bm_wood, base_pt - out_dir * 0.16 + Vector((0, 0, 1.06)), base_pt + out_dir * 0.20 + Vector((0, 0, 1.06)), 0.06, 0.07)

        # Lower decorative Lingnan geometric fretwork panel beneath seat (z = 0.76 .. 1.04 m)
        add_beam_between(bm_wood, a0 + out_dir * 0.14 + Vector((0, 0, 0.78)), a1 + out_dir * 0.14 + Vector((0, 0, 0.78)), 0.04, 0.05)
        for gi in range(1, 5):
            gp = a0.lerp(a1, gi / 5.0) + out_dir * 0.14
            add_beam_between(bm_wood, gp + Vector((0, 0, 0.78)), gp + Vector((0, 0, 1.06)), 0.036, 0.036)

        # Graceful S-Curved Outward-Leaning Gooseneck Meirenkao Backrest (鹅颈美人靠)
        # Outward curve: starts at seat outer edge (+0.20 m, z=1.12) -> curves out (+0.38 m, z=1.36) -> returns slightly (+0.34 m, z=1.58)
        curve_pts_off = [
            (0.20, 1.12),
            (0.32, 1.24),
            (0.40, 1.38),
            (0.38, 1.50),
            (0.33, 1.59),
        ]
        n_ribs = 7
        for ri in range(n_ribs):
            frac = 0.05 + 0.90 * (ri / float(n_ribs - 1))
            bp = a0.lerp(a1, frac)
            for ci in range(len(curve_pts_off) - 1):
                o0, z0 = curve_pts_off[ci]
                o1, z1 = curve_pts_off[ci + 1]
                add_beam_between(
                    bm_wood,
                    bp + out_dir * o0 + Vector((0, 0, z0)),
                    bp + out_dir * o1 + Vector((0, 0, z1)),
                    0.044,
                    0.038,
                )
        # Continuous curved top handrail & middle rail along the backrest
        for o_rail, z_rail, rw, rh in ((0.39, 1.38, 0.055, 0.045), (0.33, 1.60, 0.095, 0.055)):
            r_p0 = p0 + t_dir * 0.06 + out_dir * o_rail + Vector((0, 0, z_rail))
            r_p1 = p1 - t_dir * 0.06 + out_dir * o_rail + Vector((0, 0, z_rail))
            add_beam_between(bm_red if z_rail > 1.5 else bm_wood, r_p0, r_p1, rw, rh)

    # 6. Sculpted Lower Dougong (斗拱) Bracket-Set Eaves Silhouette (z = 3.68 .. 4.10 m)
    def add_dougong_cluster(bm_r, bm_g, pos_xy, out_v, z_base, scale=1.0):
        out_v = out_v.normalized()
        lat_v = Vector((-out_v.y, out_v.x, 0.0))
        p = Vector((pos_xy[0], pos_xy[1], z_base))
        # Base Dou block (坐斗)
        add_beam_between(bm_r, p - lat_v * 0.10 * scale, p + lat_v * 0.10 * scale, 0.16 * scale, 0.10 * scale)
        # Stepped protruding Hua-Gong (华拱) arms (3 tiers stepping outward!)
        for tier, (reach, dz, w_lat) in enumerate([(0.24, 0.10, 0.28), (0.42, 0.20, 0.36), (0.58, 0.30, 0.44)]):
            c_t = p + out_v * (reach * 0.45 * scale) + Vector((0, 0, dz * scale))
            # Outward cantilever arm
            add_beam_between(bm_r, p + Vector((0, 0, dz * scale)), p + out_v * (reach * scale) + Vector((0, 0, dz * scale)), 0.075 * scale, 0.075 * scale)
            # Cross bracket (横拱)
            add_beam_between(
                bm_r if tier < 2 else bm_g,
                c_t - lat_v * (w_lat * 0.5 * scale),
                c_t + lat_v * (w_lat * 0.5 * scale),
                0.068 * scale,
                0.068 * scale,
            )

    # Place 8 corner dougong + 24 intermediate face dougong (32 total on lower story!)
    for k in range(8):
        p0 = col_pts[k]
        p1 = col_pts[(k + 1) % 8]
        # Corner cluster aligned along octagon diagonal
        diag_out = Vector((p0.x, p0.y, 0.0)).normalized()
        add_dougong_cluster(bm_red, bm_gold, (p0.x, p0.y), diag_out, 3.74, scale=1.08)
        # 3 face clusters along each bay
        face_out = Vector(((p0.x + p1.x) * 0.5, (p0.y + p1.y) * 0.5, 0.0)).normalized()
        for frac in (0.25, 0.50, 0.75):
            mp = p0.lerp(p1, frac)
            add_dougong_cluster(bm_red, bm_gold, (mp.x, mp.y), face_out, 3.76, scale=0.88)

    # Interior coffered wooden octagonal ceiling ring at z = 3.92 m
    add_prism_ngon(bm_wood, (0.0, 0.0), 3.88, 3.96, 2.38, 2.38, sides=8, phase_rad=phase)
    add_prism_ngon(bm_gold, (0.0, 0.0), 3.84, 3.89, 0.65, 0.65, sides=8, phase_rad=phase)

    # 7. Lower Sweeping Upturned Octagonal Glazed Emerald-Jade Roof (z = 3.96 .. 5.42 m, outer tip diam ~7.62 m!)
    build_octagonal_swept_roof(
        bm_tile,
        bm_gold,
        bm_wood,
        r_inner=1.58,
        z_inner=5.42,
        r_outer=3.56,
        z_outer=4.00,
        corner_lift=0.38,
        sag=0.22,
        n_rad=7,
        n_sub=7,
        rib_count_per_face=6,
        is_upper=False,
    )

    # 8. Upper Clerestory Story (重檐平坐腰墙: z = 5.32 .. 6.26 m)
    r_up = 1.56
    # Cream-white Lingnan carved plaster wall core
    add_prism_ngon(bm_plaster, (0.0, 0.0), 5.30, 6.22, r_up, r_up, sides=8, phase_rad=phase)
    # Recessed wooden lattice clerestory window frames + 8 red corner posts + 16 upper dougong
    up_pts = []
    for k in range(8):
        ang = phase + k * (math.pi / 4.0)
        ux, uy = math.cos(ang) * (r_up + 0.04), math.sin(ang) * (r_up + 0.04)
        up_pts.append(Vector((ux, uy, 0.0)))
        add_cylinder_between(bm_red, (ux, uy, 5.34), (ux, uy, 6.24), 0.075, 0.072, segments=10)
        add_dougong_cluster(bm_red, bm_gold, (ux, uy), Vector((ux, uy, 0.0)), 6.06, scale=0.72)
    for k in range(8):
        u0, u1 = up_pts[k], up_pts[(k + 1) % 8]
        mid = (u0 + u1) * 0.5
        fout = Vector((mid.x, mid.y, 0.0)).normalized()
        add_beam_between(bm_red, u0 + Vector((0, 0, 5.42)), u1 + Vector((0, 0, 5.42)), 0.09, 0.11)
        add_beam_between(bm_red, u0 + Vector((0, 0, 6.16)), u1 + Vector((0, 0, 6.16)), 0.10, 0.12)
        # Mid-face upper dougong
        add_dougong_cluster(bm_red, bm_gold, (mid.x, mid.y), fout, 6.08, scale=0.62)
        # Carved wooden window lattice bars across upper clerestory panel
        for z_bar in (5.64, 5.90):
            add_beam_between(bm_wood, u0 + Vector((0, 0, z_bar)), u1 + Vector((0, 0, z_bar)), 0.055, 0.045)
        for frac in (0.28, 0.50, 0.72):
            wp = u0.lerp(u1, frac)
            add_beam_between(bm_wood, wp + Vector((0, 0, 5.46)), wp + Vector((0, 0, 6.10)), 0.042, 0.042)

    # 9. Upper Sweeping Upturned Octagonal Glazed Emerald-Jade Roof (z = 6.18 .. 7.94 m, r_outer ~ 2.46 m)
    build_octagonal_swept_roof(
        bm_tile,
        bm_gold,
        bm_wood,
        r_inner=0.18,
        z_inner=7.94,
        r_outer=2.40,
        z_outer=6.20,
        corner_lift=0.34,
        sag=0.25,
        n_rad=7,
        n_sub=7,
        rib_count_per_face=5,
        is_upper=True,
    )

    # 10. Golden Lotus Finial Spire (金顶莲花宝顶: z = 7.88 .. 8.80 m)
    # Sculpted octagonal lotus petal collar + lathe-turned gilded gourd-urn spire peaking at exact z = 8.80 m
    add_prism_ngon(bm_tile, (0.0, 0.0), 7.82, 7.98, 0.34, 0.24, sides=8, phase_rad=phase)
    add_lathe(
        bm_gold,
        (0.0, 0.0),
        [
            (0.26, 7.94),
            (0.32, 8.02),  # lotus petal lip
            (0.20, 8.10),
            (0.24, 8.18),  # lower jewel bead
            (0.13, 8.26),  # waist neck
            (0.21, 8.38),  # gourd belly
            (0.17, 8.48),
            (0.07, 8.56),
            (0.10, 8.61),  # upper jewel
            (0.035, 8.67),
            (0.014, 8.75),
            (0.004, 8.80),  # exact 8.80 m finial tip!
        ],
        sides=16,
    )

    finish_mesh(bm_gran, "LHS_Pav_Granite", mats["granite_light"], parent=root, uv_box_scale=0.32, smooth=False)
    finish_mesh(bm_red, "LHS_Pav_LacquerRed", mats["lacquer_red"], parent=root, uv_box_scale=0.45, smooth=True)
    finish_mesh(bm_wood, "LHS_Pav_CedarWood", mats["cedar_wood"], parent=root, uv_box_scale=0.55, smooth=False)
    finish_mesh(bm_tile, "LHS_Pav_JadeTile", mats["jade_tile"], parent=root, uv_box_scale=0.0, smooth=True)
    finish_mesh(bm_plaster, "LHS_Pav_PlasterWhite", mats["plaster_white"], parent=root, uv_box_scale=0.35, smooth=False)
    finish_mesh(bm_gold, "LHS_Pav_GoldGilt", mats["gold_gilt"], parent=root, uv_box_scale=0.50, smooth=True)
    return root


def main():
    args = parse_args(GLB_OUT)
    clear_scene()
    tex = generate_textures()
    mats = build_materials(tex)

    root = build_lhs_pavilion_octagonal(mats)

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
