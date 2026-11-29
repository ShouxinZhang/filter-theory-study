#!/usr/bin/env python3
"""Shared botanical utilities, bark/leaf helpers, and GLB export for campus.trees.*"""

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


def dilate_rgb_into_alpha(rgba, iterations=10):
    """
    Propagate valid RGB color outward into transparent (alpha < 0.5) pixels so
    WebGL mipmapping & bilinear filtering NEVER create dark halos around cutout leaves!
    """
    rgb = rgba[:, :, :3].copy()
    mask = rgba[:, :, 3] >= 0.48
    for _ in range(iterations):
        if mask.all():
            break
        # 4-neighbor average from valid pixels
        acc = np.zeros_like(rgb)
        cnt = np.zeros(mask.shape, dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            sm = np.roll(mask, (dy, dx), axis=(0, 1))
            sr = np.roll(rgb, (dy, dx), axis=(0, 1))
            acc += sr * sm[:, :, None]
            cnt += sm.astype(np.float32)
        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        rgb[fill] = acc[fill] / cnt[fill, None]
        mask[fill] = True
    out = rgba.copy()
    out[:, :, :3] = rgb
    return out


def make_packed_image(name, rgba_array, has_alpha=False, is_data=False):
    h, w, _ = rgba_array.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=has_alpha, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if is_data else "sRGB"
    flat = np.clip(rgba_array, 0.0, 1.0).astype(np.float32).ravel()
    img.pixels.foreach_set(flat)
    img.pack()
    return img


def height_to_normal_map(height, strength=2.2):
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


def build_bark_textures():
    """Gnarled furrowed Lingnan bark albedo + normal + roughness (256x256)."""
    W, H = 256, 256
    furrows = fbm_tileable(W, H, 18, 4, octaves=4, seed=11)
    fine = fbm_tileable(W, H, 28, 18, octaves=3, seed=29)
    lichen = fbm_tileable(W, H, 6, 6, octaves=3, seed=43)

    ridge = np.power(np.clip(np.abs(furrows - 0.5) * 2.0, 0.0, 1.0), 0.68)
    height = 0.70 * ridge + 0.30 * fine

    albedo = np.zeros((H, W, 4), dtype=np.float32)
    # Rich weathered warm gray-brown tropical bark with subtle moss/lichen hints
    albedo[:, :, 0] = 0.34 + 0.28 * height - 0.05 * (lichen > 0.68)
    albedo[:, :, 1] = 0.30 + 0.25 * height + 0.03 * (lichen > 0.68)
    albedo[:, :, 2] = 0.26 + 0.21 * height - 0.02 * (lichen > 0.68)
    albedo[:, :, 3] = 1.0

    r_val = np.clip(0.95 - 0.14 * height, 0.74, 0.97)
    rough = np.zeros((H, W, 4), dtype=np.float32)
    rough[:, :, :3] = r_val[:, :, None]
    rough[:, :, 3] = 1.0

    norm = height_to_normal_map(height, strength=3.4)
    return (
        make_packed_image("UT_Bark_Albedo", albedo, has_alpha=False, is_data=False),
        make_packed_image("UT_Bark_Normal", norm, has_alpha=False, is_data=True),
        make_packed_image("UT_Bark_Rough", rough, has_alpha=False, is_data=True),
    )


def draw_segment(canvas, x0, y0, x1, y1, width, color_rgb):
    """Paint a crisp tapered woody twig segment onto (H, W, 4) canvas (normalized 0..1 coords)."""
    H, W, _ = canvas.shape
    px0, py0 = x0 * W, y0 * H
    px1, py1 = x1 * W, y1 * H
    pw = max(1.0, width * W)

    min_x = max(0, int(min(px0, px1) - pw - 2))
    max_x = min(W - 1, int(max(px0, px1) + pw + 2))
    min_y = max(0, int(min(py0, py1) - pw - 2))
    max_y = min(H - 1, int(max(py0, py1) + pw + 2))
    if min_x > max_x or min_y > max_y:
        return

    yy, xx = np.mgrid[min_y:max_y + 1, min_x:max_x + 1].astype(np.float32)
    dx, dy = px1 - px0, py1 - py0
    seg_l2 = dx * dx + dy * dy + 1e-6
    t = np.clip(((xx - px0) * dx + (yy - py0) * dy) / seg_l2, 0.0, 1.0)
    dist = np.sqrt((xx - (px0 + t * dx)) ** 2 + (yy - (py0 + t * dy)) ** 2)
    rad = pw * (1.0 - 0.35 * t)
    alpha = np.clip((rad - dist) * 1.4 + 0.5, 0.0, 1.0)
    sub = canvas[min_y:max_y + 1, min_x:max_x + 1]
    a_new = alpha[:, :, None]
    for c in range(3):
        sub[:, :, c] = sub[:, :, c] * (1.0 - alpha) + color_rgb[c] * alpha
    sub[:, :, 3] = np.maximum(sub[:, :, 3], alpha)


def draw_leaf(canvas, cx, cy, length, width, angle_rad, color_base, color_tip,
              vein_boost=0.14, pointiness=0.72, curve=0.0):
    """Paint an anti-aliased botanical elliptical-lanceolate leaf with central midrib & color gradient."""
    H, W, _ = canvas.shape
    pcx, pcy = cx * W, cy * H
    pl = length * W
    pw = width * W
    rad_box = int(max(pl, pw) * 1.25 + 4)

    min_x = max(0, int(pcx - rad_box))
    max_x = min(W - 1, int(pcx + rad_box))
    min_y = max(0, int(pcy - rad_box))
    max_y = min(H - 1, int(pcy + rad_box))
    if min_x > max_x or min_y > max_y:
        return

    yy, xx = np.mgrid[min_y:max_y + 1, min_x:max_x + 1].astype(np.float32)
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    # Local u along leaf length [0..1] from base to tip, v across width [-1..1]
    rx = xx - pcx
    ry = yy - pcy
    u = (rx * ca + ry * sa) / max(pl, 1e-4)
    v = (-rx * sa + ry * ca) / max(pw * 0.5, 1e-4)
    # Optional natural leaf curve
    if abs(curve) > 1e-4:
        v = v - curve * (u * u)

    # Botanical leaf profile: tapered base, broad mid-blade, pointed drip-tip!
    in_u = (u >= 0.0) & (u <= 1.0)
    u_c = np.clip(u, 0.0, 1.0)
    profile = np.sin(math.pi * np.power(u_c, pointiness))
    dist_edge = profile - np.abs(v)
    # Soft 1.5px anti-aliased edge
    edge_px = dist_edge * (pw * 0.5)
    alpha = np.where(in_u, np.clip(edge_px * 1.15 + 0.5, 0.0, 1.0), 0.0)
    if not (alpha > 0.02).any():
        return

    # Midrib vein + subtle sunlit side shading across blade
    midrib = np.exp(-np.power(v / 0.13, 2.0)) * (1.0 - 0.55 * u_c)
    side_shade = 0.90 + 0.18 * np.clip(v, -1.0, 1.0)
    # Subtle dark edge outline for overlapping leaf depth separation
    rim_ao = 0.86 + 0.14 * np.clip(dist_edge * 2.5, 0.0, 1.0)

    sub = canvas[min_y:max_y + 1, min_x:max_x + 1]
    for c in range(3):
        col = (color_base[c] * (1.0 - u_c) + color_tip[c] * u_c) * side_shade * rim_ao + vein_boost * midrib * (0.85 if c == 1 else 0.55)
        col = np.clip(col, 0.0, 1.0)
        sub[:, :, c] = sub[:, :, c] * (1.0 - alpha) + col * alpha
    sub[:, :, 3] = np.maximum(sub[:, :, 3], alpha)


def draw_blossom_2d(canvas, cx, cy, radius, n_petals, rot_rad, col_throat, col_mid, col_tip, stamen_col=(0.98, 0.88, 0.35)):
    """Paint a crisp multi-petal 2D botanical flower (Bauhinia / Delonix / Ixora) onto RGBA canvas."""
    for p in range(n_petals):
        a = rot_rad + 2.0 * math.pi * p / n_petals
        draw_leaf(
            canvas,
            cx + math.cos(a) * radius * 0.08,
            cy + math.sin(a) * radius * 0.08,
            length=radius,
            width=radius * 0.62,
            angle_rad=a,
            color_base=col_throat,
            color_tip=col_tip if p % 2 == 0 else col_mid,
            vein_boost=0.08,
            pointiness=0.58,
        )
    # Golden stamen center dot
    H, W, _ = canvas.shape
    pcx, pcy, pr = cx * W, cy * H, max(2.0, radius * W * 0.22)
    min_x, max_x = max(0, int(pcx - pr - 2)), min(W - 1, int(pcx + pr + 2))
    min_y, max_y = max(0, int(pcy - pr - 2)), min(H - 1, int(pcy + pr + 2))
    if min_x <= max_x and min_y <= max_y:
        yy, xx = np.mgrid[min_y:max_y + 1, min_x:max_x + 1].astype(np.float32)
        d = np.sqrt((xx - pcx) ** 2 + (yy - pcy) ** 2)
        a = np.clip((pr - d) * 1.2 + 0.5, 0.0, 1.0)
        sub = canvas[min_y:max_y + 1, min_x:max_x + 1]
        for c in range(3):
            sub[:, :, c] = sub[:, :, c] * (1.0 - a) + stamen_col[c] * a
        sub[:, :, 3] = np.maximum(sub[:, :, 3], a)


def create_pbr_material(name, albedo_img, normal_img, rough_img,
                        use_vertex_color=True, double_sided=False,
                        alpha_cutoff=None, normal_strength=0.85,
                        sss_weight=0.0, specular_ior=0.45):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.use_backface_culling = not double_sided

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
            bsdf.inputs["Subsurface Scale"].default_value = 0.04
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    tex_alb = nodes.new("ShaderNodeTexImage")
    tex_alb.image = albedo_img
    tex_alb.location = (-440, 260)

    if use_vertex_color:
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
    else:
        links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    if alpha_cutoff is not None:
        # Math GREATER_THAN exports cleanly as glTF 2.0 alphaMode="MASK" + exact alphaCutoff!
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
# Botanical BMesh Geometry Primitives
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


def add_curved_tube(bm, uv_layer, col_layer, pts, radii, sides=7,
                    cap_start=False, cap_end=True,
                    color_fn=None, uv_v_range=(0.0, 1.0), uv_u_repeat=1.0,
                    buttress_fn=None, twist_rate=0.0):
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

    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + (pts[i] - pts[i - 1]).length)
    total_len = max(arc[-1], 1e-5)

    n_vec, b_vec = ortho_frame(tangents[0])
    rings = []
    ring_vs = []
    v0, v1 = uv_v_range

    for i in range(n_pts):
        if i > 0:
            prev_t = tangents[i - 1]
            cur_t = tangents[i]
            axis = prev_t.cross(cur_t)
            if axis.length > 1e-6:
                angle = math.acos(max(-1.0, min(1.0, prev_t.dot(cur_t))))
                rot = Matrix.Rotation(angle, 3, axis.normalized())
                n_vec = (rot @ n_vec).normalized()
                b_vec = cur_t.cross(n_vec).normalized()
                n_vec = b_vec.cross(cur_t).normalized()

        frac = arc[i] / total_len
        ring_vs.append(v0 + (v1 - v0) * frac)
        ring = []
        r_base = radii[i]
        twist = twist_rate * frac
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides + twist
            r = buttress_fn(r_base, ang, frac, pts[i]) if buttress_fn else r_base
            offset = (math.cos(ang) * n_vec + math.sin(ang) * b_vec) * r
            ring.append(bm.verts.new(pts[i] + offset))
        rings.append(ring)

    for i in range(n_pts - 1):
        r0, r1 = rings[i], rings[i + 1]
        va, vb = ring_vs[i], ring_vs[i + 1]
        fa, fb = arc[i] / total_len, arc[i + 1] / total_len
        for s in range(sides):
            sn = (s + 1) % sides
            ua = (s / sides) * uv_u_repeat
            ub = ((s + 1) / sides) * uv_u_repeat
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            except ValueError:
                continue
            f.smooth = True
            for loop, uv, fr in zip(f.loops, [(ua, va), (ub, va), (ub, vb), (ua, vb)], [fa, fa, fb, fb]):
                loop[uv_layer].uv = uv
                loop[col_layer] = color_fn(loop.vert.co, fr) if color_fn else col_srgb(0.75, 0.72, 0.68)

    if cap_start:
        try:
            f = bm.faces.new(list(reversed(rings[0])))
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v0)
                loop[col_layer] = color_fn(loop.vert.co, 0.0) if color_fn else col_srgb(0.55, 0.50, 0.45)
        except ValueError:
            pass
    if cap_end:
        try:
            f = bm.faces.new(rings[-1])
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, v1)
                loop[col_layer] = color_fn(loop.vert.co, 1.0) if color_fn else col_srgb(0.70, 0.66, 0.60)
        except ValueError:
            pass


def add_curved_leaf_card(bm, uv_layer, col_layer, origin, fwd_dir, up_dir,
                         width, length, arch_height=0.22, cup_depth=0.14,
                         u_range=(0.0, 1.0), v_range=(0.0, 1.0),
                         color_fn=None):
    """
    Create a 5-vert, 4-tri 3D domed/arched botanical leaf-bough card (4 corners + arched center).
    Delivers 2x MORE organic 3D foliage volume per triangle than a 3x3 grid!
    """
    fwd = fwd_dir.normalized()
    side = fwd.cross(up_dir)
    if side.length < 1e-4:
        side = fwd.cross(Vector((1.0, 0.0, 0.0)))
    side.normalize()
    up = side.cross(fwd).normalized()

    u0, u1 = u_range
    v0, v1 = v_range
    um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)

    p_bl = origin - side * (width * 0.48) - up * (cup_depth * 0.4)
    p_br = origin + side * (width * 0.48) - up * (cup_depth * 0.4)
    p_tl = origin + fwd * length - side * (width * 0.50) - up * (arch_height * 0.55 + cup_depth)
    p_tr = origin + fwd * length + side * (width * 0.50) - up * (arch_height * 0.55 + cup_depth)
    p_ct = origin + fwd * (length * 0.52) + up * arch_height

    v_bl = bm.verts.new(p_bl)
    v_br = bm.verts.new(p_br)
    v_tr = bm.verts.new(p_tr)
    v_tl = bm.verts.new(p_tl)
    v_ct = bm.verts.new(p_ct)

    uv_bl, uv_br, uv_tr, uv_tl, uv_ct = (u0, v0), (u1, v0), (u1, v1), (u0, v1), (um, vm)
    for tri, uvs in (
        ((v_bl, v_br, v_ct), (uv_bl, uv_br, uv_ct)),
        ((v_br, v_tr, v_ct), (uv_br, uv_tr, uv_ct)),
        ((v_tr, v_tl, v_ct), (uv_tr, uv_tl, uv_ct)),
        ((v_tl, v_bl, v_ct), (uv_tl, uv_bl, uv_ct)),
    ):
        try:
            f = bm.faces.new(tri)
        except ValueError:
            continue
        f.smooth = True
        for loop, uv in zip(f.loops, uvs):
            loop[uv_layer].uv = uv
            loop[col_layer] = color_fn(loop.vert.co) if color_fn else col_srgb(0.95, 0.96, 0.94)


def add_foliage_cluster_cards(bm, uv_layer, col_layer, center, rx, ry, rz,
                              n_cards, rng, crown_center, crown_radius,
                              u_range=(0.0, 1.0), card_scale=1.0,
                              flat_bias=0.0, dome_roll=0.65, tint_fn=None):
    """
    Populate a botanical canopy sub-cluster with `n_cards` multi-angled curved 3D leaf-bough cards
    including outward-facing perimeter curtain cards and rolled dome cards so the crown reads
    lush, billowing, and genuinely 3D from BOTH eye-level street views and aerial UAV angles!
    """
    golden = math.pi * (3.0 - math.sqrt(5.0))
    rot_off = rng.uniform(0.0, 2.0 * math.pi)

    def default_shade(p):
        rel_c = p - crown_center
        h_frac = max(0.0, min(1.0, (rel_c.z / max(crown_radius * 0.85, 0.5) + 0.65) / 1.45))
        r_frac = min(1.0, math.sqrt(rel_c.x * rel_c.x + rel_c.y * rel_c.y) / max(crown_radius, 0.5))
        ao = 0.54 + 0.34 * h_frac + 0.16 * r_frac
        if tint_fn is not None:
            return tint_fn(p, ao)
        return col_srgb(min(1.0, ao * 0.96), min(1.0, ao * 1.02), min(1.0, ao * 0.92))

    for i in range(n_cards):
        z_f = -0.35 + 1.32 * ((i + 0.5) / max(n_cards, 1))
        z_f = max(-0.42, min(0.96, z_f))
        r_xy = math.sqrt(max(0.02, 1.0 - z_f * z_f))
        az = rot_off + i * golden + rng.uniform(-0.24, 0.24)

        dir_v = Vector((math.cos(az) * r_xy, math.sin(az) * r_xy, z_f * (1.0 - flat_bias * 0.42))).normalized()

        # Start close to sub-cluster center so cards overlap into a continuous dense billowing volume
        p_orig = center + Vector((
            dir_v.x * rx * rng.uniform(0.05, 0.30),
            dir_v.y * ry * rng.uniform(0.05, 0.30),
            dir_v.z * rz * rng.uniform(0.05, 0.30),
        ))

        # Mix of outward arching boughs & steeper side-curtain cards (breaks horizontal pancake look!)
        if i % 3 == 0 and flat_bias < 0.30:
            # Side-curtain / dome-wrapping orientation: shoots diagonally upward/outward with strong roll!
            fwd = Vector((dir_v.x * 0.72, dir_v.y * 0.72, 0.52 + rng.uniform(-0.25, 0.35))).normalized()
            # Face the card's "up" normal outward along dir_v so side silhouette is full & leafy!
            up_ref = (dir_v * 0.78 + Vector((0.0, 0.0, 0.45))).normalized()
        else:
            fwd = Vector((dir_v.x, dir_v.y, dir_v.z * (0.78 - 0.38 * flat_bias) + 0.14)).normalized()
            # Organic roll so cards catch sunlight at rich varied angles
            side_tmp = fwd.cross(Vector((0.0, 0.0, 1.0)))
            if side_tmp.length < 1e-4:
                side_tmp = Vector((1.0, 0.0, 0.0))
            side_tmp.normalize()
            roll = rng.uniform(-dome_roll, dome_roll)
            up_ref = (Vector((0.0, 0.0, 1.0)) * math.cos(roll) + side_tmp * math.sin(roll)).normalized()

        c_len = rng.uniform(0.86, 1.24) * card_scale * (0.5 * (rx + ry))
        c_wid = c_len * rng.uniform(0.84, 1.06)
        add_curved_leaf_card(
            bm, uv_layer, col_layer,
            origin=p_orig, fwd_dir=fwd, up_dir=up_ref,
            width=c_wid, length=c_len,
            arch_height=c_len * rng.uniform(0.16, 0.28),
            cup_depth=c_wid * rng.uniform(0.08, 0.16),
            u_range=u_range, v_range=(0.01, 0.99),
            color_fn=default_shade
        )


def finalize_bmesh_object(bm, name, material, radial_normal_center=None, radial_blend=0.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    if radial_normal_center is not None and radial_blend > 0.0:
        custom_norms = []
        verts = mesh.vertices
        for poly in mesh.polygons:
            fn = poly.normal
            for li in poly.loop_indices:
                v_co = verts[mesh.loops[li].vertex_index].co
                out_dir = v_co - radial_normal_center
                out_dir.z += 0.65
                out_dir = out_dir.normalized() if out_dir.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                blended = out_dir * radial_blend + fn * (1.0 - radial_blend)
                blended = blended.normalized() if blended.length > 1e-5 else out_dir
                custom_norms.append(tuple(blended))
        mesh.normals_split_custom_set(custom_norms)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def ground_species_pair(objs):
    min_z = min(v.co.z for o in objs for v in o.data.vertices)
    if abs(min_z) > 1e-6:
        for o in objs:
            for v in o.data.vertices:
                v.co.z -= min_z
            o.data.update()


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


def export_trees_glb(tree_objects, glb_out):
    os.makedirs(os.path.dirname(glb_out), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in tree_objects:
        o.location = (0.0, 0.0, 0.0)
        o.rotation_euler = (0.0, 0.0, 0.0)
        o.scale = (1.0, 1.0, 1.0)
        o.select_set(True)
    bpy.context.view_layer.objects.active = tree_objects[0]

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
        print(f"  Node: {node['name']:26s} | prims={len(prims)} | alpha={mat_info.get('alphaMode','OPAQUE'):6s} "
              f"| ds={str(mat_info.get('doubleSided',False)):5s} | attrs={attrs} "
              f"| Y=[{pos_acc['min'][1]:.3f}, {pos_acc['max'][1]:.3f}]")
    return size_mb

