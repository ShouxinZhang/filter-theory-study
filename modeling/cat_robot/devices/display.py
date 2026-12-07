"""Build the StudioMonitor at desk height in metres. The screen faces local -Y."""

from math import cos, hypot, pi, sin, radians
from pathlib import Path

import bpy


def _mat(name, srgb, rough, metallic=0):
    raw = [int(srgb[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    color = tuple(
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in raw
    )
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metallic
    return mat


def _object(name, data, parent=None):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    if data is None:
        obj.empty_display_size = 0.03
    return obj


def _mesh(name, vertices, faces, material, parent):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.materials.append(material)
    data.update()
    return _object(name, data, parent)


def _outline(width, height, radius, steps=8):
    # Counterclockwise in XZ as seen by the seated user.
    xy = []
    for k, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for j in range(steps + 1):
            a = (k + j / steps) * pi / 2
            xy.append(
                (
                    sx * (width / 2 - radius) + radius * cos(a),
                    sy * (height / 2 - radius) + radius * sin(a),
                )
            )
    return xy


def _band(a, b, n):
    return [(a + i, b + i, b + (i + 1) % n, a + (i + 1) % n) for i in range(n)]


def _profile(name, rings, mat, parent):
    # Closed rounded slab. Each ring gives width, height, corner radius, depth.
    verts, faces = [], []
    for w, h, r, y in rings:
        contour = _outline(w, h, r)
        n = len(contour)
        if verts:
            faces.extend(_band(len(verts) - n, len(verts), n))
        verts.extend((x, y, z) for x, z in contour)
    faces.extend((tuple(range(n)), tuple(reversed(range(len(verts) - n, len(verts))))))
    return _mesh(name, verts, faces, mat, parent)


def _desktop_image():
    image = bpy.data.images.load(
        str(Path(__file__).with_name("mac-desktop.png")), check_existing=True
    )
    image.name = "Studio LCD | Mac desktop"
    image.pack()
    return image


def build(diagonal_inches=27):
    w = diagonal_inches * 0.0254 * 16 / hypot(16, 9)
    h = w * 9 / 16
    alloy = _mat("Display | champagne aluminium", "C8B8A7", 0.32, 0.64)
    rim = _mat("Display | fine milled edge", "D5C9BB", 0.26, 0.72)
    gasket = _mat("Display | graphite bezel", "272A2A", 0.34, 0.12)
    recess = _mat("Display | recessed vents and lining", "363736", 0.62, 0.08)
    rubber = _mat("Display | foot pads", "41413E", 0.79)
    root = _object("StudioMonitor", None)
    root["active_diagonal_inches"] = diagonal_inches
    root["active_width_m"] = w
    root["active_height_m"] = h
    panel = _object("MonitorPanel", None, root)
    stand = _object("MonitorStand", None, root)
    panel.location.z = 0.350
    panel.rotation_euler.x = radians(-7)
    _profile(
        "Monitor.Enclosure",
        [
            (w + 0.013, h + 0.013875, 0.014, -0.0110),
            (w + 0.018, h + 0.018875, 0.015, -0.0092),
            (w + 0.018, h + 0.018875, 0.015, 0.002),
            (w + 0.016, h + 0.016875, 0.015, 0.006),
            (w + 0.007, h + 0.007875, 0.015, 0.0104),
            (w - 0.034, h - 0.033125, 0.024, 0.0166),
        ],
        alloy,
        panel,
    )
    _profile(
        "Monitor.FaceRim",
        [
            (w + 0.015, h + 0.015875, 0.014, -0.0117),
            (w + 0.017, h + 0.017875, 0.015, -0.0103),
        ],
        rim,
        panel,
    )
    _profile(
        "Monitor.Bezel",
        [
            (w + 0.012, h + 0.012875, 0.013, -0.0121),
            (w + 0.014, h + 0.014875, 0.014, -0.0116),
        ],
        gasket,
        panel,
    )
    lcd = _mat("Display | coated LCD", "191C20", 0.28, 0.02)
    tex = lcd.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = _desktop_image()
    shader = lcd.node_tree.nodes.get("Principled BSDF")
    lcd.node_tree.links.new(tex.outputs["Color"], shader.inputs["Emission Color"])
    shader.inputs["Emission Strength"].default_value = 1.05
    shader.inputs["Specular IOR Level"].default_value = 0.16
    outline = _outline(w, h, 0.006)
    screen_points = [*outline, (0, 0)]
    center = len(outline)
    triangles = [(center, index, (index + 1) % center) for index in range(center)]
    face = _mesh(
        "Monitor.ActiveDisplay",
        [(x, -0.01245, z + 0.0016) for x, z in screen_points],
        triangles,
        lcd,
        panel,
    )
    uv = face.data.uv_layers.new(name="Display UV")
    for loop in face.data.loops:
        x, z = screen_points[loop.vertex_index]
        uv.data[loop.index].uv = (x / w + 0.5, z / h + 0.5)
    # Twin machined exhaust grilles on the flat section of the back cover.
    verts, faces = [], []
    for side in (-1, 1):
        for k in range(23):
            n = len(verts)
            contour = _outline(0.0026, 0.012, 0.0012, 3)
            x = side * (0.077 + k * 0.0058)
            verts.extend((x + u, 0.01674, 0.128 + v) for u, v in contour)
            faces.append(tuple(reversed(range(n, len(verts)))))
    _mesh("Monitor.RearExhaust", verts, faces, recess, panel)
    mount = _profile(
        "Monitor.RearPivotPlate",
        [(0.091, 0.084, 0.017, 0.0163), (0.085, 0.078, 0.013, 0.026)],
        alloy,
        panel,
    )
    mount.location.z = -0.020
    # The horizontal pivot and its shoulder are concealed behind the panel.
    pivot = _profile(
        "Monitor.HingeYoke",
        [(0.064, 0.042, 0.009, 0.022), (0.064, 0.042, 0.009, 0.097)],
        gasket,
        stand,
    )
    pivot.location.z = 0.330
    stem_outer = _outline(0.071, 0.320, 0.014)
    stem_inner = _outline(0.039, 0.037, 0.014)
    n = len(stem_outer)
    verts = []
    for loop, cz, depth in [
        (stem_outer, 0.177, -0.008),
        (stem_outer, 0.177, 0.008),
        (stem_inner, 0.084, -0.008),
        (stem_inner, 0.084, 0.008),
    ]:
        for x, z in loop:
            z += cz
            verts.append((x, 0.057 + 0.112 * z + depth, z))
    faces = _band(0, n, n) + [(a, d, c, b) for a, b, c, d in _band(2 * n, 3 * n, n)]
    for i in range(n):
        j = (i + 1) % n
        faces.extend(
            ((i, j, 2 * n + j, 2 * n + i), (n + j, n + i, 3 * n + i, 3 * n + j))
        )
    stem = _mesh("Monitor.SupportWithCableOpening", verts, faces, alloy, stand)
    fillet = stem.modifiers.new("Machined edge radius", "BEVEL")
    fillet.width = 0.0017
    fillet.segments = 3
    fillet.limit_method = "ANGLE"
    fillet.harden_normals = True
    # Foot profiles are defined in XZ; turn onto the desk to make X the width.
    for name, rings, mat, z in [
        (
            "Monitor.NonSlipPad",
            [(0.225, 0.15, 0.020, -0.0014), (0.225, 0.15, 0.020, 0.0014)],
            rubber,
            0.0014,
        ),
        (
            "Monitor.WeightedBase",
            [
                (0.251, 0.182, 0.021, -0.0064),
                (0.255, 0.186, 0.022, -0.0048),
                (0.255, 0.186, 0.022, 0.0038),
                (0.250, 0.181, 0.020, 0.0068),
            ],
            alloy,
            0.0092,
        ),
        (
            "Monitor.BaseTop",
            [(0.250, 0.181, 0.020, -0.0005), (0.245, 0.176, 0.019, 0.0007)],
            rim,
            0.0163,
        ),
    ]:
        ob = _profile(name, rings, mat, stand)
        ob.rotation_euler.x = pi / 2
        ob.location = (0, 0.012, z)
    return root
