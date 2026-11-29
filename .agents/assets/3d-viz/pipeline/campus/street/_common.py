#!/usr/bin/env python3
"""Shared street furniture PBR textures, pixel font, geometry primitives, and GLB export for campus.street.*"""

import math
import os
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

TASK_DIR = str(Path(__file__).resolve().parents[3])


def parse_cli_args(default_glb_out, default_render_out=None):
    """Parse optional --out <path>, --render, and --render-out <path> from sys.argv."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    glb_out = default_glb_out
    do_render = "--render" in argv
    render_out = default_render_out
    if "--out" in argv:
        idx = argv.index("--out")
        if idx + 1 < len(argv):
            glb_out = argv[idx + 1]
    if "--render-out" in argv:
        idx = argv.index("--render-out")
        if idx + 1 < len(argv):
            render_out = argv[idx + 1]
    return glb_out, do_render, render_out


def render_single_asset_showcase(objs, render_out, samples=64):
    """Optional sunlit Cycles OPTIX studio preview for a single atomic asset (only when --render is passed)."""
    if not render_out:
        return
    os.makedirs(os.path.dirname(render_out), exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPTIX"
    except Exception:
        pass
    scene.cycles.max_bounces = 8
    scene.cycles.transparent_max_bounces = 24
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.55

    # Gather world-space bounding box of all mesh objects in objs (and their children)
    mesh_objs = []
    for o in objs:
        if o.type == "MESH":
            mesh_objs.append(o)
        for ch in o.children_recursive:
            if ch.type == "MESH":
                mesh_objs.append(ch)
    pts = [o.matrix_world @ Vector(b) for o in mesh_objs for b in o.bound_box]
    if not pts:
        return
    min_v = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    max_v = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = 0.5 * (min_v + max_v)
    extent = max((max_v - min_v).length, 0.5)

    world = bpy.data.worlds.new("AtomicShowcaseWorld")
    scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    w_bg = wnt.nodes.new("ShaderNodeBackground")
    w_bg.inputs["Strength"].default_value = 0.25
    sky = wnt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_disc = True
    sky.sun_elevation = math.radians(34.0)
    sky.sun_rotation = math.radians(-135.0)
    wnt.links.new(sky.outputs["Color"], w_bg.inputs["Color"])
    wnt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    cam_data = bpy.data.cameras.new("AtomicShowcaseCam")
    cam_data.lens = 40.0
    cam_obj = bpy.data.objects.new("AtomicShowcaseCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = center + Vector((extent * 0.65, -extent * 1.45, extent * 0.42))
    cam_obj.rotation_euler = (center - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = render_out
    bpy.ops.render.render(write_still=True)
    print(f"[SHOWCASE RENDERED] {render_out}")



def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def make_packed_image(name, rgb_float, colorspace="sRGB"):
    """Create a packed Blender image from an (H, W, 3) float32 array in [0, 1].
    Note: NumPy row 0 is top of image; Blender image pixels start at bottom-left.
    IMPORTANT in Blender 5.x: set colorspace BEFORE foreach_set pixels and pack!
    """
    h, w, c = rgb_float.shape
    assert c == 3
    flipped = np.flipud(np.clip(rgb_float, 0.0, 1.0))
    rgba = np.ones((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = flipped
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=False, float_buffer=False)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.pack()
    assert img.packed_file is not None and len(img.packed_file.data) > 0, f"Failed to pack {name}"
    return img


def build_pbr_material(name, base_rgb, orm_rgb, emissive_rgb=None, emission_strength=2.2):
    """Single Principled BSDF material backed by packed PNGs:
    - base_rgb: sRGB Albedo
    - orm_rgb: Non-Color (R=AO, G=Roughness, B=Metallic) -> auto-packed by glTF!
    - emissive_rgb: optional sRGB Emission map
    """
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Base Color
    img_base = make_packed_image(f"{name}_BaseColor", base_rgb, "sRGB")
    tex_base = nt.nodes.new("ShaderNodeTexImage")
    tex_base.image = img_base
    tex_base.location = (-360, 220)
    nt.links.new(tex_base.outputs["Color"], bsdf.inputs["Base Color"])

    # ORM (R=AO, G=Roughness, B=Metallic)
    img_orm = make_packed_image(f"{name}_ORM", orm_rgb, "Non-Color")
    tex_orm = nt.nodes.new("ShaderNodeTexImage")
    tex_orm.image = img_orm
    tex_orm.location = (-360, -80)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.location = (-60, -80)
    nt.links.new(tex_orm.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    # Optional Emissive
    if emissive_rgb is not None:
        img_em = make_packed_image(f"{name}_Emissive", emissive_rgb, "sRGB")
        tex_em = nt.nodes.new("ShaderNodeTexImage")
        tex_em.image = img_em
        tex_em.location = (-360, -360)
        nt.links.new(tex_em.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


def fill_rect(arr, u0, v0, u1, v1, color):
    """Fill UV rectangle [u0..u1, v0..v1] where v=0 is bottom, v=1 is top."""
    h, w, _ = arr.shape
    x0 = max(0, int(round(u0 * w)))
    x1 = min(w, int(round(u1 * w)))
    y0 = max(0, int(round((1.0 - v1) * h)))
    y1 = min(h, int(round((1.0 - v0) * h)))
    arr[y0:y1, x0:x1] = color


def add_brushed_metal_region(base, orm, u0, v0, u1, v1, color, rough=0.25, metal=0.90, vertical=True, seed=1):
    h, w, _ = base.shape
    x0, x1 = max(0, int(round(u0 * w))), min(w, int(round(u1 * w)))
    y0, y1 = max(0, int(round((1.0 - v1) * h))), min(h, int(round((1.0 - v0) * h)))
    rh, rw = y1 - y0, x1 - x0
    rng = np.random.default_rng(seed)
    if vertical:
        streak = rng.normal(0.0, 0.032, (1, rw)) + rng.normal(0.0, 0.012, (rh, rw))
    else:
        streak = rng.normal(0.0, 0.032, (rh, 1)) + rng.normal(0.0, 0.012, (rh, rw))
    col = np.array(color, dtype=np.float32)[None, None, :]
    base[y0:y1, x0:x1] = np.clip(col + streak[:, :, None], 0.02, 0.98)
    orm[y0:y1, x0:x1, 0] = 1.0
    orm[y0:y1, x0:x1, 1] = np.clip(rough + streak * 1.4, 0.08, 0.92)
    orm[y0:y1, x0:x1, 2] = metal


def add_wood_region(base, orm, u0, v0, u1, v1, base_col=(0.56, 0.34, 0.17), grain_axis="x", seed=42):
    h, w, _ = base.shape
    x0, x1 = max(0, int(round(u0 * w))), min(w, int(round(u1 * w)))
    y0, y1 = max(0, int(round((1.0 - v1) * h))), min(h, int(round((1.0 - v0) * h)))
    rh, rw = y1 - y0, x1 - x0
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    if grain_axis == "x":
        coord_long = xx / max(1, rw)
        coord_cross = yy / max(1, rh)
    else:
        coord_long = yy / max(1, rh)
        coord_cross = xx / max(1, rw)
    wave = (
        np.sin(coord_cross * 44.0 + np.sin(coord_long * 9.0) * 1.6) * 0.5
        + np.sin(coord_cross * 115.0 + coord_long * 4.0) * 0.3
        + np.sin(coord_cross * 260.0) * 0.2
    )
    fine = rng.normal(0.0, 0.022, (rh, rw))
    # Subtle plank variation stripes
    band = np.sin(np.floor(coord_cross * 7.0) * 2.13) * 0.045
    val = wave * 0.055 + fine + band
    c = np.array(base_col, dtype=np.float32)[None, None, :]
    # Warm teak tint shift
    rgb = np.empty((rh, rw, 3), dtype=np.float32)
    rgb[:, :, 0] = np.clip(c[:, :, 0] + val * 1.10, 0.05, 0.95)
    rgb[:, :, 1] = np.clip(c[:, :, 1] + val * 0.85, 0.04, 0.90)
    rgb[:, :, 2] = np.clip(c[:, :, 2] + val * 0.55, 0.02, 0.85)
    base[y0:y1, x0:x1] = rgb
    orm[y0:y1, x0:x1, 0] = 1.0
    orm[y0:y1, x0:x1, 1] = np.clip(0.54 - wave * 0.08 + fine, 0.32, 0.78)
    orm[y0:y1, x0:x1, 2] = 0.0


def add_granite_region(base, orm, u0, v0, u1, v1, base_col=(0.76, 0.75, 0.72), seed=7):
    h, w, _ = base.shape
    x0, x1 = max(0, int(round(u0 * w))), min(w, int(round(u1 * w)))
    y0, y1 = max(0, int(round((1.0 - v1) * h))), min(h, int(round((1.0 - v0) * h)))
    rh, rw = y1 - y0, x1 - x0
    rng = np.random.default_rng(seed)
    # Multi-scale quartz, feldspar, biotite speckles
    coarse = rng.normal(0.0, 0.035, (max(1, rh // 4), max(1, rw // 4)))
    coarse = np.repeat(np.repeat(coarse, 4, axis=0), 4, axis=1)[:rh, :rw]
    fine = rng.normal(0.0, 0.042, (rh, rw))
    biotite = (rng.random((rh, rw)) < 0.075).astype(np.float32) * (-0.34)
    quartz = (rng.random((rh, rw)) < 0.065).astype(np.float32) * (+0.14)
    delta = coarse + fine + biotite + quartz
    c = np.array(base_col, dtype=np.float32)[None, None, :]
    base[y0:y1, x0:x1] = np.clip(c + delta[:, :, None], 0.12, 0.96)
    orm[y0:y1, x0:x1, 0] = 1.0
    orm[y0:y1, x0:x1, 1] = np.clip(0.64 - quartz * 1.4 - biotite * 0.4 + fine * 0.5, 0.38, 0.86)
    orm[y0:y1, x0:x1, 2] = 0.0


# Minimal crisp 5x7 pixel font for wayfinding monolith graphics
FONT_5X7 = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
    ">": ["10000", "01000", "00100", "00010", "00100", "01000", "10000"],
    "<": ["00001", "00010", "00100", "01000", "00100", "00010", "00001"],
    "0": ["01110", "10011", "10101", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
}


def draw_text(arr, text, x_px, y_px, scale, color):
    """Draw crisp pixel text at (x_px, y_px) where y_px=0 is top."""
    h, w, _ = arr.shape
    cx = x_px
    for ch in text.upper():
        glyph = FONT_5X7.get(ch, FONT_5X7[" "])
        for r, row in enumerate(glyph):
            for c, bit in enumerate(row):
                if bit == "1":
                    px0 = cx + c * scale
                    py0 = y_px + r * scale
                    px1 = min(w, px0 + scale)
                    py1 = min(h, py0 + scale)
                    if px0 >= 0 and py0 >= 0 and px1 > px0 and py1 > py0:
                        arr[py0:py1, px0:px1] = color
        cx += 6 * scale


def draw_thick_line(arr, p0, p1, thickness, color):
    h, w, _ = arr.shape
    x0, y0 = p0
    x1, y1 = p1
    dist = max(1, int(math.hypot(x1 - x0, y1 - y0) * 1.5))
    r = max(1, int(thickness * 0.5))
    for i in range(dist + 1):
        t = i / dist
        px = int(round(x0 + (x1 - x0) * t))
        py = int(round(y0 + (y1 - y0) * t))
        arr[max(0, py - r):min(h, py + r + 1), max(0, px - r):min(w, px + r + 1)] = color


def draw_circle(arr, cx, cy, rad, color):
    h, w, _ = arr.shape
    y0, y1 = max(0, int(cy - rad - 1)), min(h, int(cy + rad + 2))
    x0, x1 = max(0, int(cx - rad - 1)), min(w, int(cx + rad + 2))
    yy, xx = np.mgrid[y0:y1, x0:x1]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= rad ** 2
    arr[y0:y1, x0:x1][mask] = color


# ==============================================================================
# BMesh Geometry & UV Box-Region Helpers
# ==============================================================================
def assign_uv_box(faces, uv_layer, u0, v0, u1, v1, scale=1.0):
    """Tri-planar / box-project faces into a clean UV sub-rectangle [u0..u1, v0..v1]."""
    du = u1 - u0
    dv = v1 - v0
    # Compute bounding range in projected axes for tight mapping
    for f in faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                pu, pv = co.x, co.y
            elif ax >= ay and ax >= az:
                pu, pv = co.y, co.z
            else:
                pu, pv = co.x, co.z
            u_local = (pu * scale) % 1.0
            v_local = (pv * scale) % 1.0
            # Keep slight inset to avoid bleeding across atlas borders
            pad_u = du * 0.02
            pad_v = dv * 0.02
            loop[uv_layer].uv = (u0 + pad_u + u_local * (du - 2 * pad_u),
                                 v0 + pad_v + v_local * (dv - 2 * pad_v))


def assign_uv_planar_y(faces, uv_layer, x_min, x_max, z_min, z_max, u0, v0, u1, v1, flip_x=False):
    """Exact planar UV mapping onto X-Z plane (for sign panels & bin front fascia)."""
    dx = max(1e-6, x_max - x_min)
    dz = max(1e-6, z_max - z_min)
    for f in faces:
        for loop in f.loops:
            co = loop.vert.co
            tx = (co.x - x_min) / dx
            if flip_x:
                tx = 1.0 - tx
            tz = (co.z - z_min) / dz
            tx = max(0.0, min(1.0, tx))
            tz = max(0.0, min(1.0, tz))
            loop[uv_layer].uv = (u0 + tx * (u1 - u0), v0 + tz * (v1 - v0))


def add_beveled_box(bm, size, center=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, segments=2):
    """Create a box with optional crisp chamfer bevel and return its newly created faces."""
    existing = set(bm.faces)
    mat = Matrix.Translation(center) @ Matrix.Rotation(rot[2], 4, "Z") @ Matrix.Rotation(rot[1], 4, "Y") @ Matrix.Rotation(rot[0], 4, "X")
    ret = bmesh.ops.create_cube(bm, size=1.0)
    verts = ret["verts"]
    scale_m = Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    bmesh.ops.transform(bm, matrix=mat @ scale_m, verts=verts)
    if bevel > 0.0:
        edges = list({e for v in verts for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, offset_type="OFFSET", segments=segments, profile=0.5, affect="EDGES")
    return [f for f in bm.faces if f not in existing]


def add_cylinder(bm, r1, r2, depth, segs=16, center=(0, 0, 0), rot=(0, 0, 0), cap_ends=True, smooth=True):
    existing = set(bm.faces)
    mat = Matrix.Translation(center) @ Matrix.Rotation(rot[2], 4, "Z") @ Matrix.Rotation(rot[1], 4, "Y") @ Matrix.Rotation(rot[0], 4, "X")
    bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segs,
        radius1=r1,
        radius2=r2,
        depth=depth,
        matrix=mat,
    )
    new_faces = [f for f in bm.faces if f not in existing]
    if smooth:
        for f in new_faces:
            # Keep end-caps flat for razor-sharp crisp rim reflections!
            if abs(f.normal.dot((mat.to_3x3() @ Vector((0, 0, 1))).normalized())) < 0.85:
                f.smooth = True
    return new_faces


def add_swept_tube(bm, points, radii_xy, segs=12, smooth=True):
    """Sweep an elliptical cross-section along 3D centerline points."""
    existing = set(bm.faces)
    rings = []
    n_pts = len(points)
    for i, p in enumerate(points):
        p = Vector(p)
        if i == 0:
            tangent = (Vector(points[1]) - p).normalized()
        elif i == n_pts - 1:
            tangent = (p - Vector(points[i - 1])).normalized()
        else:
            tangent = (Vector(points[i + 1]) - Vector(points[i - 1])).normalized()
        # Local X is world X for Y-Z planar sweeps
        side = Vector((1.0, 0.0, 0.0))
        if abs(tangent.dot(side)) > 0.95:
            side = Vector((0.0, 1.0, 0.0))
        up = tangent.cross(side).normalized()
        side = up.cross(tangent).normalized()

        rx, ry = radii_xy[i]
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            offset = side * (math.cos(ang) * rx) + up * (math.sin(ang) * ry)
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.smooth = smooth
    # Cap both ends
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if f not in existing])
    return [f for f in bm.faces if f not in existing]


def add_extruded_profile_x(bm, profile_yz, x_center, thickness_x, smooth_rim=False):
    """Extrude a closed 2D (y, z) polygon along X centered at x_center."""
    existing = set(bm.faces)
    hx = thickness_x * 0.5
    v_left = [bm.verts.new((x_center - hx, y, z)) for (y, z) in profile_yz]
    v_right = [bm.verts.new((x_center + hx, y, z)) for (y, z) in profile_yz]
    n = len(profile_yz)
    bm.faces.new(list(reversed(v_left)))
    bm.faces.new(v_right)
    for i in range(n):
        ni = (i + 1) % n
        f = bm.faces.new((v_left[i], v_left[ni], v_right[ni], v_right[i]))
        f.smooth = smooth_rim
    new_faces = [f for f in bm.faces if f not in existing]
    bmesh.ops.recalc_face_normals(bm, faces=new_faces)
    return new_faces


def finalize_mesh_obj(name, bm, mat):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    return obj



def export_props_glb(prop_objs, glb_out):
    os.makedirs(os.path.dirname(glb_out), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in prop_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = prop_objs[0]

    print("=== UTSZ Street Prop Pre-Export Audit ===")
    for obj in prop_objs:
        xs = [v.co.x for v in obj.data.vertices]
        ys = [v.co.y for v in obj.data.vertices]
        zs = [v.co.z for v in obj.data.vertices]
        tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
        print(
            f"  {obj.name:16s} | verts={len(obj.data.vertices):4d} tris={tris:4d} "
            f"| X=[{min(xs):+.3f},{max(xs):+.3f}] Y=[{min(ys):+.3f},{max(ys):+.3f}] Z=[{min(zs):+.3f},{max(zs):+.3f}]"
        )

    bpy.ops.export_scene.gltf(
        filepath=glb_out,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_image_quality=88,
        export_texcoords=True,
        export_normals=True,
    )
    size_kb = os.path.getsize(glb_out) / 1024.0
    print(f"Exported {glb_out} ({size_kb:.1f} KB / {size_kb/1024.0:.3f} MB)")
