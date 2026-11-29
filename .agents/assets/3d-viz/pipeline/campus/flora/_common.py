#!/usr/bin/env python3
"""Shared botanical atlas painting, curve/card geometry, and GLB export for campus.flora.*"""

import json
import math
import os
import random
import struct
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector, Euler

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


def srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def col_srgb(r, g, b, a=1.0):
    return (
        srgb_to_linear(max(0.0, min(1.0, r))),
        srgb_to_linear(max(0.0, min(1.0, g))),
        srgb_to_linear(max(0.0, min(1.0, b))),
        a,
    )


def value_noise_tileable(w, h, scale_x, scale_y, seed=0):
    rng = np.random.default_rng(seed)
    grid = rng.random((scale_y, scale_x), dtype=np.float32)
    ys = np.linspace(0, scale_y, h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0, scale_x, w, endpoint=False, dtype=np.float32)
    x0 = np.floor(xs).astype(np.int32) % scale_x
    y0 = np.floor(ys).astype(np.int32) % scale_y
    x1 = (x0 + 1) % scale_x
    y1 = (y0 + 1) % scale_y
    fx = xs - np.floor(xs)
    fy = ys - np.floor(ys)
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    v00 = grid[np.ix_(y0, x0)]
    v10 = grid[np.ix_(y0, x1)]
    v01 = grid[np.ix_(y1, x0)]
    v11 = grid[np.ix_(y1, x1)]
    top = v00 * (1.0 - fx[None, :]) + v10 * fx[None, :]
    bot = v01 * (1.0 - fx[None, :]) + v11 * fx[None, :]
    return top * (1.0 - fy[:, None]) + bot * fy[:, None]


def fbm_tileable(w, h, base_x, base_y, octaves=4, seed=1):
    out = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        sx = max(2, base_x * (2 ** o))
        sy = max(2, base_y * (2 ** o))
        out += amp * value_noise_tileable(w, h, sx, sy, seed=seed + o * 97)
        norm += amp
        amp *= 0.5
    return out / max(norm, 1e-6)


def dilate_rgb_into_alpha(rgba, iterations=14):
    """
    Propagate valid RGB color outward into transparent (alpha < 0.48) pixels so
    WebGL mipmapping & bilinear filtering NEVER produce dark fringes around cutouts.
    Clamped at patch edges (no wrap-around) so adjacent atlas panels stay clean.
    """
    h, w, _ = rgba.shape
    rgb = rgba[:, :, :3].copy()
    mask = rgba[:, :, 3] >= 0.46
    for _ in range(iterations):
        if mask.all():
            break
        acc = np.zeros_like(rgb)
        cnt = np.zeros((h, w), dtype=np.float32)
        # Non-wrapping 4-neighbor shifts
        # up
        acc[1:, :] += rgb[:-1, :] * mask[:-1, :, None]
        cnt[1:, :] += mask[:-1, :].astype(np.float32)
        # down
        acc[:-1, :] += rgb[1:, :] * mask[1:, :, None]
        cnt[:-1, :] += mask[1:, :].astype(np.float32)
        # left
        acc[:, 1:] += rgb[:, :-1] * mask[:, :-1, None]
        cnt[:, 1:] += mask[:, :-1].astype(np.float32)
        # right
        acc[:, :-1] += rgb[:, 1:] * mask[:, 1:, None]
        cnt[:, :-1] += mask[:, 1:].astype(np.float32)

        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        rgb[fill] = acc[fill] / cnt[fill, None]
        mask[fill] = True

    out = rgba.copy()
    out[:, :, :3] = rgb
    return out


def height_to_normal_map(height, strength=2.0):
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    nx, ny, nz = -dx, -dy, np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgba = np.zeros((height.shape[0], height.shape[1], 4), dtype=np.float32)
    rgba[:, :, 0] = nx * inv * 0.5 + 0.5
    rgba[:, :, 1] = ny * inv * 0.5 + 0.5
    rgba[:, :, 2] = nz * inv * 0.5 + 0.5
    rgba[:, :, 3] = 1.0
    return rgba


def downsample_2x(rgba):
    h, w, c = rgba.shape
    return rgba.reshape(h // 2, 2, w // 2, 2, c).mean(axis=(1, 3)).astype(np.float32)


def make_packed_image(name, rgba_array, has_alpha=False, is_data=False):
    h, w, _ = rgba_array.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=has_alpha, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    flat = np.clip(rgba_array, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


# ---------------------------------------------------------------------------
# Vectorized 2D Botanical Canvas Painting Primitives (512x512 RGBA)
# ---------------------------------------------------------------------------

def composite_over(canvas, y0, y1, x0, x1, rgb, alpha):
    patch = canvas[y0:y1, x0:x1]
    a = np.clip(alpha, 0.0, 1.0)[:, :, None]
    out_a = a + patch[:, :, 3:4] * (1.0 - a)
    safe_a = np.maximum(out_a, 1e-6)
    out_rgb = (rgb * a + patch[:, :, :3] * patch[:, :, 3:4] * (1.0 - a)) / safe_a
    patch[:, :, :3] = out_rgb
    patch[:, :, 3:4] = out_a


def draw_segment(canvas, x0, y0, x1, y1, width, color):
    H, W, _ = canvas.shape
    pad = width + 0.012
    px0 = max(0, int((min(x0, x1) - pad) * W))
    px1 = min(W, int((max(x0, x1) + pad) * W) + 1)
    py0 = max(0, int((min(y0, y1) - pad) * H))
    py1 = min(H, int((max(y0, y1) + pad) * H) + 1)
    if px0 >= px1 or py0 >= py1:
        return
    xs = (np.arange(px0, px1, dtype=np.float32) + 0.5) / W
    ys = (np.arange(py0, py1, dtype=np.float32) + 0.5) / H
    gx, gy = np.meshgrid(xs, ys)
    dx, dy = x1 - x0, y1 - y0
    l2 = dx * dx + dy * dy + 1e-10
    t = np.clip(((gx - x0) * dx + (gy - y0) * dy) / l2, 0.0, 1.0)
    dist = np.hypot(gx - (x0 + t * dx), gy - (y0 + t * dy))
    # Subtle cylindrical shading across stem
    shade = 0.78 + 0.28 * np.clip(1.0 - dist / max(width, 1e-4), 0.0, 1.0)
    edge = np.clip((width - dist) / (1.8 / W), 0.0, 1.0)
    rgb = np.empty((py1 - py0, px1 - px0, 3), dtype=np.float32)
    rgb[:, :, 0] = np.clip(color[0] * shade, 0.0, 1.0)
    rgb[:, :, 1] = np.clip(color[1] * shade, 0.0, 1.0)
    rgb[:, :, 2] = np.clip(color[2] * shade, 0.0, 1.0)
    composite_over(canvas, py0, py1, px0, px1, rgb, edge)


def draw_leaf(canvas, x, y, length, width, angle_rad,
              color_base, color_tip, vein_boost=0.14,
              heart_shaped=False, serrated=False):
    """Draw a botanical leaf (ovate, heart-shaped/cordate, or serrated) with midrib & veins."""
    H, W, _ = canvas.shape
    rad = max(length, width) * 1.25 + 0.012
    px0 = max(0, int((x - rad) * W))
    px1 = min(W, int((x + rad) * W) + 1)
    py0 = max(0, int((y - rad) * H))
    py1 = min(H, int((y + rad) * H) + 1)
    if px0 >= px1 or py0 >= py1:
        return

    xs = (np.arange(px0, px1, dtype=np.float32) + 0.5) / W - x
    ys = (np.arange(py0, py1, dtype=np.float32) + 0.5) / H - y
    gx, gy = np.meshgrid(xs, ys)

    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    # u along leaf length [0..1], v across leaf width [-1..1]
    u = (gx * ca + gy * sa) / max(length, 1e-5)
    v = (-gx * sa + gy * ca) / max(width * 0.5, 1e-5)

    # Profile envelope
    u_c = np.clip(u, 0.0, 1.0)
    if heart_shaped:
        # Cordate / ovate-acuminate bougainvillea leaf: broad near base, pointed tip
        half_w = np.sin(np.pi * np.power(u_c, 0.68)) * (1.05 - 0.16 * u_c)
        # Subtle cordate dip at petiole base
        base_notch = np.where(u < 0.14, 0.09 * np.exp(-np.power(v / 0.42, 2.0)), 0.0)
        inside_u = (u >= base_notch - 0.02) & (u <= 1.0)
    else:
        half_w = np.sin(np.pi * np.power(u_c, 0.78))
        inside_u = (u >= 0.0) & (u <= 1.0)

    if serrated:
        tooth = 0.09 * np.sin(u_c * 24.0 * np.pi) * np.sin(np.pi * u_c)
        half_w = np.maximum(0.0, half_w + tooth)

    sdf = half_w - np.abs(v)
    alpha = np.where(inside_u, np.clip(sdf * (width * W * 0.45), 0.0, 1.0), 0.0)
    if alpha.max() < 1e-3:
        return

    # Midrib + arched lateral veins
    midrib = np.exp(-np.power(v / 0.085, 2.0)) * (1.0 - 0.45 * u_c)
    lat_phase = (u_c * 7.5 - np.abs(v) * 1.8) * np.pi
    lat_veins = np.power(np.maximum(0.0, np.cos(lat_phase)), 8.0) * 0.55 * (1.0 - np.abs(v) * 0.5)
    vein = np.clip(midrib + lat_veins, 0.0, 1.0)

    # Subtle glossy directional fold across midrib (one half slightly brighter)
    fold = 1.0 + 0.08 * np.tanh(v * 3.0)
    t_col = np.clip(u_c * 0.80 + (1.0 - np.abs(v)) * 0.20, 0.0, 1.0)

    rgb = np.empty((py1 - py0, px1 - px0, 3), dtype=np.float32)
    for c in range(3):
        base_c = color_base[c] * (1.0 - t_col) + color_tip[c] * t_col
        rgb[:, :, c] = np.clip(base_c * fold + vein_boost * vein * (0.45 if c == 2 else 1.0), 0.0, 1.0)

    composite_over(canvas, py0, py1, px0, px1, rgb, alpha)


def draw_bougainvillea_bract_cluster(canvas, cx, cy, radius, rot_rad,
                                     col_deep, col_mid, col_bright):
    """
    Draw a signature Shenzhen Bougainvillea 3-bract papery flower cluster:
    3 overlapping ovate-pointed vibrant magenta/rose/crimson papery bracts with
    delicate veins surrounding a tiny trio of creamy-white tubular center florets!
    """
    H, W, _ = canvas.shape
    rad = radius * 1.35 + 0.012
    px0 = max(0, int((cx - rad) * W))
    px1 = min(W, int((cx + rad) * W) + 1)
    py0 = max(0, int((cy - rad) * H))
    py1 = min(H, int((cy + rad) * H) + 1)
    if px0 >= px1 or py0 >= py1:
        return

    # 3 distinct papery bracts arranged at 120° intervals
    for k in range(3):
        ang = rot_rad + k * (2.0 * math.pi / 3.0) + (k - 1) * 0.08
        # Slight brightness variation between overlapping bracts for 3D depth
        br_mul = 0.90 + 0.09 * k
        c0 = tuple(min(1.0, c * br_mul) for c in col_deep)
        c1 = tuple(min(1.0, c * (0.95 + 0.06 * k)) for c in col_bright)
        draw_leaf(
            canvas,
            cx - math.cos(ang) * radius * 0.14,
            cy - math.sin(ang) * radius * 0.14,
            length=radius * 1.12,
            width=radius * 0.88,
            angle_rad=ang,
            color_base=c0,
            color_tip=c1,
            vein_boost=0.07,
            heart_shaped=True,
            serrated=False,
        )

    # Tiny ivory-cream central tubular flowers (delicate signature bougainvillea pinpoint!)
    xs = (np.arange(px0, px1, dtype=np.float32) + 0.5) / W - cx
    ys = (np.arange(py0, py1, dtype=np.float32) + 0.5) / H - cy
    gx, gy = np.meshgrid(xs, ys)
    r = np.hypot(gx, gy) / max(radius, 1e-5)
    ang = np.arctan2(gy, gx) - rot_rad
    star = 0.12 + 0.035 * np.cos(ang * 5.0)
    eye_a = np.clip((star - r) * (radius * W * 0.55), 0.0, 1.0)
    if eye_a.max() > 1e-3:
        rgb = np.empty((py1 - py0, px1 - px0, 3), dtype=np.float32)
        core = np.clip(r / 0.14, 0.0, 1.0)
        # Warm yellow-cream center -> ivory pinpoint
        rgb[:, :, 0] = 0.99
        rgb[:, :, 1] = 0.90 + 0.08 * core
        rgb[:, :, 2] = 0.50 + 0.40 * core
        composite_over(canvas, py0, py1, px0, px1, rgb, eye_a)


def draw_floret(canvas, cx, cy, radius, n_petals, rot_rad,
                col_center, col_mid, col_tip, eye_col=(0.98, 0.86, 0.22),
                eye_ratio=0.28, petal_sharpness=0.55):
    """Draw a crisp multi-petal flower (hydrangea 4-petal, marigold/lantana 5-6 petal, daisy 11-petal)."""
    H, W, _ = canvas.shape
    rad = radius * 1.25 + 0.01
    px0 = max(0, int((cx - rad) * W))
    px1 = min(W, int((cx + rad) * W) + 1)
    py0 = max(0, int((cy - rad) * H))
    py1 = min(H, int((cy + rad) * H) + 1)
    if px0 >= px1 or py0 >= py1:
        return

    xs = (np.arange(px0, px1, dtype=np.float32) + 0.5) / W - cx
    ys = (np.arange(py0, py1, dtype=np.float32) + 0.5) / H - cy
    gx, gy = np.meshgrid(xs, ys)

    r = np.hypot(gx, gy) / max(radius, 1e-5)
    theta = np.arctan2(gy, gx) - rot_rad
    lobe = np.abs(np.cos(0.5 * n_petals * theta))
    petal_r = 0.26 + 0.74 * np.power(lobe, petal_sharpness)
    alpha = np.clip((petal_r - r) * (radius * W * 0.50), 0.0, 1.0)
    if alpha.max() < 1e-3:
        return

    t = np.clip(r / np.maximum(petal_r, 0.15), 0.0, 1.0)
    # Soft radial shading + petal-crevice depth
    crevice = 0.84 + 0.16 * np.power(lobe, 0.35)
    rgb = np.empty((py1 - py0, px1 - px0, 3), dtype=np.float32)
    for c in range(3):
        c_inner = col_center[c] * (1.0 - np.clip(t * 2.0, 0.0, 1.0)) + col_mid[c] * np.clip(t * 2.0, 0.0, 1.0)
        c_outer = col_mid[c] * (1.0 - np.clip((t - 0.5) * 2.0, 0.0, 1.0)) + col_tip[c] * np.clip((t - 0.5) * 2.0, 0.0, 1.0)
        col_v = np.where(t < 0.5, c_inner, c_outer) * crevice
        rgb[:, :, c] = np.clip(col_v, 0.0, 1.0)

    # Golden/cream center eye
    if eye_ratio > 0.0:
        eye_m = np.clip((eye_ratio - r) / 0.08, 0.0, 1.0)
        for c in range(3):
            rgb[:, :, c] = rgb[:, :, c] * (1.0 - eye_m) + eye_col[c] * eye_m

    composite_over(canvas, py0, py1, px0, px1, rgb, alpha)


def create_flora_material(name, albedo_img, normal_img, rough_img,
                          alpha_cutoff=0.45, normal_strength=0.65,
                          sss_weight=0.22, specular_ior=0.48):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = False  # DoubleSide for botanical petals & leaves

    nt = mat.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (620, 0)

    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    bsdf.inputs["Metallic"].default_value = 0.0
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular_ior
    if sss_weight > 0.0 and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = sss_weight
        if "Subsurface Scale" in bsdf.inputs:
            bsdf.inputs["Subsurface Scale"].default_value = 0.035
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.location = (-440, 260)

    vcol = nodes.new("ShaderNodeVertexColor")
    vcol.layer_name = "Color"
    vcol.location = (-440, 20)

    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.location = (-80, 180)
    links.new(tex_alb.outputs["Color"], mix.inputs[6])
    links.new(vcol.outputs["Color"], mix.inputs[7])
    links.new(mix.outputs[2], bsdf.inputs["Base Color"])

    # GREATER_THAN exports cleanly as glTF 2.0 alphaMode="MASK" + exact alphaCutoff
    math_a = nodes.new("ShaderNodeMath")
    math_a.operation = "GREATER_THAN"
    math_a.inputs[1].default_value = alpha_cutoff
    math_a.location = (-80, -20)
    links.new(tex_alb.outputs["Alpha"], math_a.inputs[0])
    links.new(math_a.outputs["Value"], bsdf.inputs["Alpha"])

    tex_rough = nodes.new("ShaderNodeTexImage")
    tex_rough.image = rough_img
    tex_rough.location = (-440, -260)
    links.new(tex_rough.outputs["Color"], bsdf.inputs["Roughness"])

    tex_norm = nodes.new("ShaderNodeTexImage")
    tex_norm.image = normal_img
    tex_norm.location = (-440, -520)

    nmap = nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = normal_strength
    nmap.location = (-80, -460)
    links.new(tex_norm.outputs["Color"], nmap.inputs["Color"])
    links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


# ---------------------------------------------------------------------------
# 3D Botanical BMesh Builders
# ---------------------------------------------------------------------------

def ortho_frame(tangent):
    t = tangent.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(t.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    b = t.cross(ref).normalized()
    n = b.cross(t).normalized()
    return n, b


def eval_cubic_bezier(p0, p1, p2, p3, steps):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        pts.append((u**3) * p0 + 3 * (u**2) * t * p1 + 3 * u * (t**2) * p2 + (t**3) * p3)
    return pts


def add_woody_twig(bm, uv_layer, col_layer, pts, radii, sides=4, u_range=(0.01, 0.11)):
    """Add a slender curving woody stem mapped to the bark strip in the single-material atlas."""
    n_pts = len(pts)
    tangents = []
    for i in range(n_pts):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n_pts - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0, 0, 1)))

    n_vec, b_vec = ortho_frame(tangents[0])
    rings = []
    u0, u1 = u_range
    for i in range(n_pts):
        if i > 0:
            prev_t, cur_t = tangents[i - 1], tangents[i]
            axis = prev_t.cross(cur_t)
            if axis.length > 1e-6:
                ang = math.acos(max(-1.0, min(1.0, prev_t.dot(cur_t))))
                rot = Matrix.Rotation(ang, 3, axis.normalized())
                n_vec = (rot @ n_vec).normalized()
                b_vec = cur_t.cross(n_vec).normalized()
                n_vec = b_vec.cross(cur_t).normalized()
        ring = []
        r = radii[i]
        for s in range(sides):
            a = 2.0 * math.pi * s / sides
            ring.append(bm.verts.new(pts[i] + (math.cos(a) * n_vec + math.sin(a) * b_vec) * r))
        rings.append(ring)

    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        va, vb = i / (n_pts - 1), (i + 1) / (n_pts - 1)
        for s in range(sides):
            sn = (s + 1) % sides
            ua = u0 + (u1 - u0) * (s / sides)
            ub = u0 + (u1 - u0) * ((s + 1) / sides)
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            except ValueError:
                continue
            f.smooth = True
            for loop, uv in zip(f.loops, [(ua, va), (ub, va), (ub, vb), (ua, vb)]):
                loop[uv_layer].uv = uv
                ao = 0.56 + 0.36 * min(1.0, max(0.0, loop.vert.co.z / 0.85))
                loop[col_layer] = col_srgb(ao, ao * 0.96, ao * 0.92)


def add_curved_botanical_card(bm, uv_layer, col_layer, origin, right_vec, fwd_vec, up_vec,
                              width, length, arch_drop=0.14, cup_depth=0.07,
                              u_range=(0.01, 0.49), v_range=(0.01, 0.99),
                              ao_fn=None):
    """
    Create a 2x2 subdivided 3D curved/arched & cupped botanical spray card (4 quads = 8 tris).
    Grounded at `origin` along `fwd_vec` (length) and `right_vec` (width),
    arching along `up_vec` and gently cupping across width so it has lush 3D volume from every angle.
    """
    u0, u1 = u_range
    v0, v1 = v_range
    grid = []
    for iv in range(3):
        tv = iv * 0.5  # 0.0, 0.5, 1.0 along spray length
        # Longitudinal arch: rises gently in middle, droops naturally toward tip
        arch = math.sin(tv * math.pi) * (arch_drop * 0.55) - (tv * tv) * (arch_drop * 0.65)
        row = []
        for iu in range(3):
            tu = iu * 0.5  # 0.0, 0.5, 1.0 across width
            su = (tu - 0.5) * 2.0  # -1..1
            # Cupping lifts edges or curves softly
            cup = -(su * su) * cup_depth
            pos = (
                origin
                + fwd_vec * (tv * length)
                + right_vec * (su * width * 0.5)
                + up_vec * (arch + cup)
            )
            v = bm.verts.new(pos)
            row.append((v, u0 + (u1 - u0) * tu, v0 + (v1 - v0) * tv))
        grid.append(row)

    for iv in range(2):
        for iu in range(2):
            v00, u00, w00 = grid[iv][iu]
            v10, u10, w10 = grid[iv][iu + 1]
            v11, u11, w11 = grid[iv + 1][iu + 1]
            v01, u01, w01 = grid[iv + 1][iu]
            try:
                f = bm.faces.new((v00, v10, v11, v01))
            except ValueError:
                continue
            f.smooth = True
            for loop, uv in zip(f.loops, [(u00, w00), (u10, w10), (u11, w11), (u01, w01)]):
                loop[uv_layer].uv = uv
                loop[col_layer] = ao_fn(loop.vert.co) if ao_fn else col_srgb(1.0, 1.0, 1.0)


def finalize_bmesh_object(bm, name, material, radial_normal_center=None, radial_blend=0.0):
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(material)

    # Blend vertex normals gently outward from bush/flowerbed center for soft lush shading
    if radial_normal_center is not None and radial_blend > 0.0:
        mesh.calc_loop_triangles()
        custom_normals = []
        for poly in mesh.polygons:
            for li in poly.loop_indices:
                v = mesh.vertices[mesh.loops[li].vertex_index]
                orig_n = v.normal.normalized()
                rad_v = v.co - radial_normal_center
                if rad_v.length > 1e-4:
                    rad_n = rad_v.normalized()
                    # Slight upward bias so sunlight bathes upper canopy softly
                    rad_n = (rad_n + Vector((0.0, 0.0, 0.25))).normalized()
                    blended = orig_n.lerp(rad_n, radial_blend).normalized()
                else:
                    blended = orig_n
                custom_normals.append(blended)
        mesh.normals_split_custom_set(custom_normals)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def report_mesh_stats(objs):
    stats = {}
    for o in objs:
        mesh = o.data
        mesh.calc_loop_triangles()
        xs = [v.co.x for v in mesh.vertices]
        ys = [v.co.y for v in mesh.vertices]
        zs = [v.co.z for v in mesh.vertices]
        stats[o.name] = {
            "verts": len(mesh.vertices),
            "tris": len(mesh.loop_triangles),
            "materials": len(mesh.materials),
            "width_x": round(max(xs) - min(xs), 3),
            "depth_y": round(max(ys) - min(ys), 3),
            "min_z": round(min(zs), 4),
            "max_z": round(max(zs), 3),
        }
    return stats


def export_flora_glb(flora_objects, glb_out):
    os.makedirs(os.path.dirname(glb_out), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in flora_objects:
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        o.select_set(True)
    bpy.context.view_layer.objects.active = flora_objects[0]

    bpy.ops.export_scene.gltf(
        filepath=glb_out,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_vertex_color="MATERIAL",
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_animations=False,
    )

def verify_glb(glb_path):
    with open(glb_path, "rb") as f:
        magic, version, total_len = struct.unpack("<4sII", f.read(12))
        chunk_len, chunk_type = struct.unpack("<I4s", f.read(8))
        gltf = json.loads(f.read(chunk_len).decode("utf-8"))

    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    print(f"\n[GLB VERIFY] {glb_path} ({size_mb:.3f} MB)")
    for node in gltf.get("nodes", []):
        if "mesh" not in node:
            continue
        mesh = gltf["meshes"][node["mesh"]]
        prims = mesh["primitives"]
        mat_idx = prims[0]["material"]
        mat_info = gltf["materials"][mat_idx]
        attrs = list(prims[0]["attributes"].keys())
        pos_acc = gltf["accessors"][prims[0]["attributes"]["POSITION"]]
        print(
            f"  Node: {node['name']:24s} | prims={len(prims)} | alpha={mat_info.get('alphaMode', 'OPAQUE'):6s} "
            f"| cutoff={mat_info.get('alphaCutoff', 0.5):.2f} | ds={str(mat_info.get('doubleSided', False)):5s} "
            f"| attrs={attrs} | Y=[{pos_acc['min'][1]:.3f}, {pos_acc['max'][1]:.3f}]"
        )
    return size_mb

