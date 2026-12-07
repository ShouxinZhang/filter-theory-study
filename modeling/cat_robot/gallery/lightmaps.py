"""Bake camera-independent surface colours in Cycles for the garden studio GLB.

blender -b garden-studio.blend --python-exit-code 1 -P lightmaps.py -- maps/
The source stays open only in this process. Each orthographic camera sees a
single layer of receivers. Trees, furniture, glass and roof still cast shadows,
transmit light and participate in diffuse bounces while hidden from that camera.
"""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np


# Cut line shared by the inspectable model and its surrounding meadow.
SITE = ((-16.5, 16.7), (-9.0, 20.5))


# Coordinates are metres in Blender, with the garden facing +Y. Each chart
# describes an orthographic camera's world-space right/up directions, centre,
# width and height. The two north walls of the L have separate texture layers.
def chart(center, normal, up, size, pixels):
    return dict(
        center=center,
        normal=normal,
        up=up,
        right=np.cross(up, normal).tolist(),
        size=size,
        width=pixels,
    )


CHARTS = {
    "ground": chart((0.1, 5.75, 0), (0, 0, 1), (0, 1, 0), (34, 30), 2304),
    "roof": chart((0.3, 1.2, 6), (0, 0, 1), (0, 1, 0), (32, 19), 2304),
    "soffit": chart((0.3, 1.2, 6), (0, 0, -1), (0, 1, 0), (32, 19), 1536),
    "north": chart((-5.70, 9.77, 4), (0, 1, 0), (0, 0, 1), (18, 8.8), 1408),
    "wing": chart((8.95, 4.9, 3.5), (0, 1, 0), (0, 0, 1), (13, 7.5), 1024),
    "return": chart((2.91, 7.35, 2.05), (1, 0, 0), (0, 0, 1), (5.4, 4.7), 512),
    "south": chart((0.34, -7.25, 4), (0, -1, 0), (0, 0, 1), (30.5, 8.8), 1792),
    "west": chart((-14.32, 1.26, 2), (-1, 0, 0), (0, 0, 1), (18, 4.85), 1120),
    "east": chart((15, -1.18, 2), (1, 0, 0), (0, 0, 1), (13, 4.85), 896),
}
FACADE = {
    "Garden gable": "north",
    "East garden wing": "wing",
    "Terrace return": "return",
    "Approach elevation": "south",
    "West elevation": "west",
    "East elevation": "east",
}
GROUND = (
    "Parquet • staggered",
    "Lawn • rolling turf",
    "Lawn • individual fescue",
    "Terrace • recessed joint bed",
    "Terrace • laid stone lawn edging",
    "Veranda • cut stone",
    "West side lawn",
    "East side lawn",
    "Approach • turf",
    "Front approach • limestone paver",
    "Garden path • inset stepping stone",
    "Mature tree • recessed mulched root well",
    "Timber floor • plywood",
)
WALL_PART = ("masonry pier", "masonry lintel", "solid sill wall")


def receivers(obj):
    name = obj.name
    if name.startswith(GROUND):
        return ["ground"]
    if "profiled clay roof tiles" in name or "clay ridge cap" in name:
        return ["roof"]
    if "roof and plaster soffit" in name:
        return ["soffit"]
    if "solid gable infill" in name:
        # The gables were modelled with world coordinates in mesh data.
        from mathutils import Vector

        y = sum((obj.matrix_world @ Vector(p)).y for p in obj.bound_box) / 8
        return ["south" if y < 0 else "north" if y > 8 else "wing"]
    prefix, _, detail = name.partition(" • ")
    if prefix in FACADE and detail.startswith(WALL_PART):
        return [FACADE[prefix]]
    return []


def load(directory):
    directory = Path(directory)
    records = json.loads((directory / "manifest.json").read_text())
    if set(records) != set(CHARTS):
        raise ValueError("Incomplete garden lighting atlas")
    for rec in records.values():
        rec["image"] = directory / rec["image"]
        if not rec["image"].is_file():
            raise FileNotFoundError(rec["image"])
    return records


def assign(charts, name, material, xyz):
    """Return one GLB chart key per triangle and top-left image UV per corner."""
    keys = np.full(len(xyz), "", dtype="U8")
    uv = np.zeros((*xyz.shape[:2], 2), dtype=np.float32)
    for key, rec in charts.items():
        if name not in rec["objects"]:
            continue
        # glTF (x, up, -north) to the Blender coordinate frame.
        points = xyz[..., [0, 2, 1]].copy()
        points[..., 1] *= -1
        cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
        length = np.linalg.norm(cross, axis=1)
        alignment = cross @ np.asarray(rec["normal"])
        # Some original slabs have inverted winding. Select their visible skin by
        # depth as well as orientation when both front and back planes exist.
        if key in FACADE.values():
            depth = points.mean(axis=1) @ np.asarray(rec["normal"])
            near = rec["objects"][name]
            mask = (abs(alignment) > length * 0.5) & (depth >= near - 0.013)
        elif key == "ground":
            mask = alignment > length * 0.52
        elif key == "roof":
            mask = alignment > length * 0.05
        else:
            mask = alignment > length * 0.65
        if not np.any(mask):
            continue
        p = points[mask] - rec["center"]
        uv[mask, :, 0] = 0.5 + (p @ rec["right"]) / rec["size"][0]
        uv[mask, :, 1] = 0.5 - (p @ rec["up"]) / rec["size"][1]
        keys[mask] = key
    return keys, uv


def padded_jpeg(png, width, height):
    """Extend edge texels across UV gutters before generating mipmaps."""
    raw = subprocess.check_output(["convert", str(png), "-depth", "8", "rgba:-"])
    rgba = np.frombuffer(raw, np.uint8).reshape(height, width, 4)
    known = rgba[:, :, 3] >= 128
    if not np.any(known):
        raise RuntimeError(f"Empty lightmap {png}")
    rgb = rgba[:, :, :3].copy()
    fallback = np.median(rgb[known][::16], axis=0)
    for _ in range(9):
        previous = known.copy()
        for dim, delta in ((0, -1), (0, 1), (1, -1), (1, 1)):
            neighbours = np.roll(previous, delta, dim)
            if dim == 0:
                neighbours[0 if delta > 0 else -1, :] = False
            else:
                neighbours[:, 0 if delta > 0 else -1] = False
            target = neighbours & ~known
            rgb[target] = np.roll(rgb, delta, dim)[target]
            known |= target
    rgb[~known] = fallback
    ppm = f"P6\n{width} {height}\n255\n".encode() + rgb.tobytes()
    target = png.with_suffix(".jpg")
    subprocess.run(
        [
            "convert",
            "ppm:-",
            "-sampling-factor",
            "4:4:4",
            "-quality",
            "94",
            str(target),
        ],
        input=ppm,
        check=True,
    )
    png.unlink()
    return target


def bake(out):
    import bpy
    from mathutils import Matrix, Vector

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == "OPTIX"
    devices = [d.name for d in prefs.devices if d.use]
    if not devices:
        raise RuntimeError("Cycles OptiX GPU required for garden lighting")
    print("Garden lighting GPU:", devices, flush=True)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.use_persistent_data = True
    scene.render.film_transparent = True
    scene.render.use_compositing = False
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 10
    cam_data = bpy.data.cameras.new("Garden texture camera")
    camera = bpy.data.objects.new("Garden texture camera", cam_data)
    scene.collection.objects.link(camera)
    cam_data.type = "ORTHO"
    cam_data.clip_start = 0.05
    cam_data.clip_end = 200
    scene.camera = camera
    visible = {
        ob.name: ob
        for ob in scene.objects
        if ob.type in ("MESH", "CURVE") and ob.visible_camera and not ob.hide_render
    }
    objects = {k: {} for k in CHARTS}
    for name, obj in visible.items():
        for key in receivers(obj):
            n = Vector(CHARTS[key]["normal"])
            objects[key][name] = max(
                n.dot(obj.matrix_world @ Vector(v)) for v in obj.bound_box
            )
    records = {}
    for key, base in CHARTS.items():
        rec = dict(base)
        rec["objects"] = objects[key]
        if not rec["objects"]:
            raise RuntimeError(f"Missing receivers for {key}")
        for name, obj in visible.items():
            obj.visible_camera = name in rec["objects"]
        right, up, normal = [Vector(rec[attr]) for attr in ("right", "up", "normal")]
        camera.location = Vector(rec["center"]) + normal * 55
        camera.rotation_euler = Matrix((right, up, normal)).transposed().to_euler()
        width = rec["width"]
        height = round(width * rec["size"][1] / rec["size"][0])
        rec["size"] = [rec["size"][0], rec["size"][0] * height / width]
        cam_data.ortho_scale = rec["size"][0]
        scene.render.resolution_x = width
        scene.render.resolution_y = height
        png = out / (key + ".png")
        scene.render.filepath = str(png.resolve())
        bpy.ops.render.render(write_still=True)
        jpg = padded_jpeg(png, width, height)
        print(
            "Garden chart",
            key,
            width,
            height,
            len(rec["objects"]),
            jpg.stat().st_size,
            flush=True,
        )
        rec["image"] = jpg.name
        records[key] = rec
    (out / "manifest.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    bake(sys.argv[sys.argv.index("--") + 1])
