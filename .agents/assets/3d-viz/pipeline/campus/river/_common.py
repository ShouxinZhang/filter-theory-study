#!/usr/bin/env python3
"""Shared Dasha River procedural materials, architectural geometry helpers, and GLB export for campus.river.*"""

import math
import os
import random
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector, Matrix, Euler
import numpy as np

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


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def set_smooth(obj, angle_deg=38.0):
    mesh = obj.data
    if not mesh.polygons:
        return
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def make_image_from_rgba(name, rgba_float):
    """Create and pack a Blender image from H x W x 4 float32 array in [0, 1]."""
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
        # Periodic bilinear sampling for seamless tiling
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
        val = (c00 * (1 - sx) + c10 * sx) * (1 - sy) + (c01 * (1 - sx) + c11 * sx) * sy
        acc += val * wt
        wsum += wt
    return acc / max(wsum, 1e-6)


def generate_textures():
    tex = {}

    # 1. Warm oiled architectural teak wood (512x512)
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H
    n1 = fbm_2d(H, W, [6, 14, 32, 64], [0.45, 0.3, 0.15, 0.1], seed=101)
    n2 = fbm_2d(H, W, [4, 16, 48], [0.5, 0.3, 0.2], seed=202)
    grain = np.sin((v * 26.0 + n1 * 2.2) * math.pi * 2.0) * 0.5 + 0.5
    fine = fbm_2d(H, W, [12, 64, 128], [0.25, 0.45, 0.3], seed=303)
    plank_idx = np.floor(v * 8.0).astype(np.int32)
    rng = np.random.default_rng(77)
    plank_tone = rng.uniform(0.82, 1.15, size=8).astype(np.float32)[plank_idx]
    seam = np.abs((v * 8.0) - np.round(v * 8.0))
    seam_mask = np.clip((seam - 0.012) / 0.02, 0.42, 1.0)

    t = np.clip(0.55 * grain + 0.30 * fine + 0.15 * n2, 0.0, 1.0)
    # Rich oiled Burmese teak palette (deep warm amber-honey under sunlit AgX)
    r = (0.24 + 0.28 * t) * plank_tone * seam_mask
    g = (0.12 + 0.17 * t) * plank_tone * seam_mask
    b = (0.045 + 0.075 * t) * plank_tone * seam_mask
    rgba = np.stack([r, g, b, np.ones_like(r)], axis=-1)
    tex["teak_albedo"] = make_image_from_rgba("UT_Teak_Albedo", rgba)

    # 2. Light architectural bush-hammered granite (512x512)
    H, W = 512, 512
    base_n = fbm_2d(H, W, [8, 24, 64, 128], [0.32, 0.30, 0.22, 0.16], seed=404)
    rng = np.random.default_rng(505)
    speckle = rng.normal(0.0, 0.085, size=(H, W)).astype(np.float32)
    biotite = (rng.random((H, W)) < 0.09).astype(np.float32) * (-0.26)
    quartz = (rng.random((H, W)) < 0.09).astype(np.float32) * 0.11
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = yy / H
    u = xx / W
    course = np.floor(v * 6.0).astype(np.int32)
    u_off = (u + (course % 2) * 0.25) % 1.0
    block_tone = rng.uniform(0.92, 1.07, size=(6, 3)).astype(np.float32)[
        course % 6, (np.floor(u_off * 3.0).astype(np.int32)) % 3
    ]
    h_joint = np.abs((v * 6.0) - np.round(v * 6.0))
    v_joint = np.abs((u_off * 3.0) - np.round(u_off * 3.0))
    joint = np.minimum(
        np.clip((h_joint - 0.010) / 0.018, 0.50, 1.0),
        np.clip((v_joint - 0.008) / 0.015, 0.54, 1.0),
    )
    lum = np.clip((0.58 + 0.14 * (base_n - 0.5) + speckle + biotite + quartz) * block_tone * joint, 0.18, 0.86)
    rgba_g = np.stack([lum * 1.01, lum * 1.00, lum * 0.97, np.ones_like(lum)], axis=-1)
    tex["granite_albedo"] = make_image_from_rgba("UT_Granite_Albedo", rgba_g)

    # 3. Mossy river granite boulder (256x256)
    H, W = 256, 256
    rock_n = fbm_2d(H, W, [6, 16, 40, 80], [0.35, 0.3, 0.2, 0.15], seed=606)
    moss_n = fbm_2d(H, W, [4, 12, 28], [0.5, 0.3, 0.2], seed=707)
    yy, _ = np.mgrid[0:H, 0:W].astype(np.float32)
    v = yy / H
    moss_mask = np.clip((moss_n * 0.72 + v * 0.68 - 0.70) * 3.2, 0.0, 1.0)
    rock_r = 0.20 + 0.15 * rock_n
    rock_g = 0.19 + 0.14 * rock_n
    rock_b = 0.17 + 0.12 * rock_n
    moss_r = 0.08 + 0.08 * rock_n
    moss_g = 0.20 + 0.14 * rock_n
    moss_b = 0.05 + 0.04 * rock_n
    r = rock_r * (1 - moss_mask) + moss_r * moss_mask
    g = rock_g * (1 - moss_mask) + moss_g * moss_mask
    b = rock_b * (1 - moss_mask) + moss_b * moss_mask
    rgba_b = np.stack([r, g, b, np.ones_like(r)], axis=-1)
    tex["boulder_albedo"] = make_image_from_rgba("UT_Boulder_Moss_Albedo", rgba_b)

    # 4. Aquatic reed blade gradient (128x256)
    H, W = 256, 128
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = yy / H
    u = xx / W
    veins = np.sin(u * 14.0 * math.pi * 2.0) * 0.025
    r = np.clip(0.06 + 0.20 * (v ** 1.35) + veins, 0.03, 0.42)
    g = np.clip(0.14 + 0.30 * (v ** 0.90) + veins * 1.1, 0.06, 0.56)
    b = np.clip(0.03 + 0.06 * v + veins * 0.3, 0.02, 0.18)
    rgba_r = np.stack([r, g, b, np.ones_like(r)], axis=-1)
    tex["reed_albedo"] = make_image_from_rgba("UT_Reed_Albedo", rgba_r)

    return tex


def build_materials(tex):
    mats = {}

    def make_pbr(name, base_color=(0.8, 0.8, 0.8, 1.0), metallic=0.0, roughness=0.5,
                 image=None, coat=0.0, alpha=1.0, emission=None, emission_strength=0.0,
                 bump_strength=0.0, transmission=0.0):
        mat = bpy.data.materials.new(name=name)
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (400, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (100, 0)
        bsdf.inputs["Base Color"].default_value = base_color
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
        if "Transmission Weight" in bsdf.inputs and transmission > 0.0:
            bsdf.inputs["Transmission Weight"].default_value = transmission
        bsdf.inputs["Alpha"].default_value = alpha
        if emission is not None and emission_strength > 0.0:
            bsdf.inputs["Emission Color"].default_value = emission
            bsdf.inputs["Emission Strength"].default_value = emission_strength

        if image is not None:
            tex_node = nt.nodes.new("ShaderNodeTexImage")
            tex_node.location = (-280, 80)
            tex_node.image = image
            nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
            if bump_strength > 0.0:
                bump = nt.nodes.new("ShaderNodeBump")
                bump.location = (-80, -140)
                bump.inputs["Strength"].default_value = bump_strength
                bump.inputs["Distance"].default_value = 0.015
                nt.links.new(tex_node.outputs["Color"], bump.inputs["Height"])
                nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        if alpha < 0.99:
            mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else "BLEND"
        return mat

    # Architectural pearl-white / satin silver painted structural steel
    mats["arch_steel"] = make_pbr(
        "UT_Mat_ArchSteel",
        base_color=(0.82, 0.85, 0.88, 1.0),
        metallic=0.28,
        roughness=0.24,
        coat=0.40,
    )
    # Dark charcoal structural steel (under-deck joists / bollard housings)
    mats["dark_steel"] = make_pbr(
        "UT_Mat_DarkSteel",
        base_color=(0.11, 0.13, 0.16, 1.0),
        metallic=0.72,
        roughness=0.32,
    )
    # Brushed stainless steel (suspender cables, turnbuckles, posts, handrails)
    mats["stainless"] = make_pbr(
        "UT_Mat_Stainless",
        base_color=(0.80, 0.84, 0.88, 1.0),
        metallic=0.92,
        roughness=0.20,
    )
    # Warm oiled slatted teak timber
    mats["teak"] = make_pbr(
        "UT_Mat_Teak",
        base_color=(0.45, 0.26, 0.12, 1.0),
        metallic=0.0,
        roughness=0.44,
        image=tex["teak_albedo"],
        coat=0.14,
        bump_strength=0.12,
    )
    # Architectural light granite (abutments, steps, piers)
    mats["granite"] = make_pbr(
        "UT_Mat_Granite",
        base_color=(0.64, 0.64, 0.61, 1.0),
        metallic=0.0,
        roughness=0.70,
        image=tex["granite_albedo"],
        bump_strength=0.16,
    )
    # Cast architectural concrete (boardwalk piers)
    mats["concrete"] = make_pbr(
        "UT_Mat_Concrete",
        base_color=(0.56, 0.57, 0.55, 1.0),
        metallic=0.0,
        roughness=0.78,
        image=tex["granite_albedo"],
        bump_strength=0.10,
    )
    # Tempered architectural blue-teal tinted balustrade glass (crisp & see-through!)
    mats["glass"] = make_pbr(
        "UT_Mat_BalustradeGlass",
        base_color=(0.16, 0.36, 0.44, 1.0),
        metallic=0.10,
        roughness=0.04,
        coat=0.85,
        alpha=0.22,
    )
    # Warm 3000K architectural LED bollard strip
    mats["led_warm"] = make_pbr(
        "UT_Mat_LEDWarm",
        base_color=(1.0, 0.90, 0.66, 1.0),
        metallic=0.0,
        roughness=0.15,
        emission=(1.0, 0.78, 0.42, 1.0),
        emission_strength=6.5,
    )
    # Mossy river granite boulders
    mats["boulder"] = make_pbr(
        "UT_Mat_MossyBoulder",
        base_color=(0.28, 0.30, 0.25, 1.0),
        metallic=0.0,
        roughness=0.78,
        image=tex["boulder_albedo"],
        bump_strength=0.26,
    )
    # Aquatic reed blades
    mats["reed"] = make_pbr(
        "UT_Mat_ReedLeaf",
        base_color=(0.18, 0.36, 0.12, 1.0),
        metallic=0.0,
        roughness=0.48,
        image=tex["reed_albedo"],
    )
    # Velvety cattail heads
    mats["cattail"] = make_pbr(
        "UT_Mat_Cattail",
        base_color=(0.18, 0.09, 0.045, 1.0),
        metallic=0.0,
        roughness=0.88,
    )

    return mats


# ---------------------------------------------------------------------------
# BMesh Geometry Helpers
# ---------------------------------------------------------------------------

def finish_mesh(bm, name, material, parent=None, uv_box_scale=0.0, smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.verify()
    if uv_box_scale > 0.0:
        for f in bm.faces:
            n = f.normal
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            for loop in f.loops:
                co = loop.vert.co
                if az >= ax and az >= ay:
                    loop[uv_layer].uv = (co.x * uv_box_scale, co.y * uv_box_scale)
                elif ax >= ay:
                    loop[uv_layer].uv = (co.y * uv_box_scale, co.z * uv_box_scale)
                else:
                    loop[uv_layer].uv = (co.x * uv_box_scale, co.z * uv_box_scale)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    if parent is not None:
        obj.parent = parent
    if smooth:
        set_smooth(obj)
    return obj


def add_box(bm, center, size, rot_euler=(0.0, 0.0, 0.0), bevel_width=0.0, uv_offset=(0.0, 0.0), uv_scale=0.5):
    """Add an oriented box with optional bevel and clean box UVs."""
    sx, sy, sz = size
    mat = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    res = bmesh.ops.create_cube(bm, size=1.0)
    verts = res["verts"]
    for v in verts:
        v.co.x *= sx
        v.co.y *= sy
        v.co.z *= sz
        v.co = mat @ v.co

    orig_faces = list({f for v in verts for f in v.link_faces})
    edges = list({e for v in verts for e in v.link_edges})
    extra_faces = []
    if bevel_width > 0.0:
        bev = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=bevel_width,
            segments=1,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        extra_faces = bev.get("faces", [])

    uv_layer = bm.loops.layers.uv.verify()
    faces = list({f for f in (orig_faces + extra_faces) if f.is_valid})
    ox, oy = uv_offset
    for f in faces:
        f.normal_update()
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * uv_scale + ox, co.y * uv_scale + oy)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y * uv_scale + ox, co.z * uv_scale + oy)
            else:
                loop[uv_layer].uv = (co.x * uv_scale + ox, co.z * uv_scale + oy)


def add_cylinder_between(bm, p0, p1, r0, r1=None, segments=10, cap_ends=True):
    """Add a cylinder/frustum connecting p0 -> p1."""
    if r1 is None:
        r1 = r0
    p0 = Vector(p0)
    p1 = Vector(p1)
    vec = p1 - p0
    length = vec.length
    if length < 1e-5:
        return
    z_axis = vec.normalized()
    up_ref = Vector((0, 0, 1)) if abs(z_axis.z) < 0.95 else Vector((1, 0, 0))
    x_axis = up_ref.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()

    ring0 = []
    ring1 = []
    for i in range(segments):
        ang = 2.0 * math.pi * i / segments
        ca, sa = math.cos(ang), math.sin(ang)
        d = x_axis * ca + y_axis * sa
        ring0.append(bm.verts.new(p0 + d * r0))
        ring1.append(bm.verts.new(p1 + d * r1))

    for i in range(segments):
        ni = (i + 1) % segments
        bm.faces.new([ring0[i], ring0[ni], ring1[ni], ring1[i]])

    if cap_ends:
        bm.faces.new(list(reversed(ring0)))
        bm.faces.new(ring1)


def add_swept_profile(bm, points, profiles, cap_ends=True):
    """
    Sweep a list of 2D cross-sections `profiles[k]` = [(u, v), ...] along 3D polyline `points`.
    Each cross section is oriented with local tangent T, local side S (horizontal-ish), and local up N.
    """
    n_pts = len(points)
    rings = []
    for k in range(n_pts):
        p = Vector(points[k])
        if k == 0:
            t = (Vector(points[1]) - p).normalized()
        elif k == n_pts - 1:
            t = (p - Vector(points[k - 1])).normalized()
        else:
            t = (Vector(points[k + 1]) - Vector(points[k - 1])).normalized()

        # Choose stable side vector aligned near world Y when curve moves in X-Z
        ref = Vector((0.0, 1.0, 0.0))
        if abs(t.dot(ref)) > 0.92:
            ref = Vector((0.0, 0.0, 1.0))
        normal_up = t.cross(ref).normalized()
        side = normal_up.cross(t).normalized()
        # Keep normal_up pointing +Z when moving in +X
        if normal_up.z < 0 and abs(t.z) < 0.95:
            normal_up = -normal_up
            side = -side

        ring = []
        for u, v in profiles[k]:
            ring.append(bm.verts.new(p + side * u + normal_up * v))
        rings.append(ring)

    m = len(profiles[0])
    for k in range(n_pts - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(m):
            ni = (i + 1) % m
            bm.faces.new([r0[i], r0[ni], r1[ni], r1[i]])

    if cap_ends:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])


def chamfered_rect_profile(w, h, c=0.04):
    hw, hh = w * 0.5, h * 0.5
    c = min(c, hw * 0.4, hh * 0.4)
    return [
        (-hw + c, -hh),
        (hw - c, -hh),
        (hw, -hh + c),
        (hw, hh - c),
        (hw - c, hh),
        (-hw + c, hh),
        (-hw, hh - c),
        (-hw, -hh + c),
    ]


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
        export_jpeg_quality=86,
        export_cameras=False,
        export_lights=False,
    )
    sz_mb = os.path.getsize(filepath) / (1024.0 * 1024.0)
    print(f"[GLB] Exported {filepath} ({sz_mb:.2f} MB)")
    return sz_mb



def report_root_stats(root):
    tris = 0
    min_z = float("inf")
    max_z = float("-inf")
    for ch in root.children:
        ch.data.calc_loop_triangles()
        tris += len(ch.data.loop_triangles)
        for v in ch.data.vertices:
            if v.co.z < min_z:
                min_z = v.co.z
            if v.co.z > max_z:
                max_z = v.co.z
    print(f"[ASSET] {root.name}: {len(root.children)} child meshes, {tris:,} tris, Z=[{min_z:.2f}, {max_z:.2f}] m")
