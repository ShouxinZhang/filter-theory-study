"""Metric 75% studio keyboard. Coordinates use the seated typist's perspective."""

import math

import bpy


PITCH = 0.01905
WIDTH = 16.25 * PITCH + 0.014
DEPTH = 6 * PITCH + 0.019
ROWS = (
    [
        ("Esc", 1, 0),
        *[
            (f"F{i + 1}", 1, first + i % 4)
            for i, first in enumerate([1.4] * 4 + [5.65] * 4 + [9.9] * 4)
        ],
        ("Prt", 1, 14.15),
        ("Del", 1, 15.25),
    ],
    [
        *[(s, 1, i) for i, s in enumerate("`1234567890-=")],
        ("Backspace", 2, 13),
        ("Home", 1, 15.25),
    ],
    [
        ("Tab", 1.5, 0),
        *[(s, 1, i + 1.5) for i, s in enumerate("QWERTYUIOP[]")],
        ("\\", 1.5, 13.5),
        ("PgUp", 1, 15.25),
    ],
    [
        ("Caps", 1.75, 0),
        *[(s, 1, i + 1.75) for i, s in enumerate("ASDFGHJKL;'")],
        ("Enter", 2.25, 12.75),
        ("PgDn", 1, 15.25),
    ],
    [
        ("Shift", 2.25, 0),
        *[(s, 1, i + 2.25) for i, s in enumerate("ZXCVBNM,./")],
        ("Shift", 1.75, 12.25),
        ("Up", 1, 14.25),
        ("End", 1, 15.25),
    ],
    [
        ("Ctrl", 1.25, 0),
        ("OS", 1.25, 1.25),
        ("Alt", 1.25, 2.5),
        ("Space", 6.25, 3.75),
        ("Alt", 1, 10),
        ("Fn", 1, 11),
        ("Ctrl", 1, 12),
        ("Left", 1, 13.25),
        ("Down", 1, 14.25),
        ("Right", 1, 15.25),
    ],
)
SHIFTED = dict(zip("`1234567890-=[]\\;',./", '~!@#$%^&*()_+{}|:"<>?'))


def material(name, rgb, metal=0, roughness=0.45):
    mat = bpy.data.materials.new("Studio keyboard • " + name)
    mat.diffuse_color = (*rgb, 1)
    mat.use_nodes = True
    bs = mat.node_tree.nodes["Principled BSDF"]
    bs.inputs["Base Color"].default_value = (*rgb, 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = roughness
    return mat


def add_object(name, data, parent):
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.parent = parent
    if data is None:
        obj.empty_display_size = 0.012
    return obj


def rounded(width, depth, radius):
    points = []
    for xs, ys, angle in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for j in range(6):
            phi = math.radians(angle + 90 * j / 5)
            points.append(
                (
                    xs * (width / 2 - radius) + radius * math.cos(phi),
                    ys * (depth / 2 - radius) + radius * math.sin(phi),
                )
            )
    return points


class Geometry:
    def __init__(self):
        self.vertices = []
        self.faces = []
        self.indices = []

    def face(self, vertices, material):
        self.faces.append(vertices)
        self.indices.append(material)

    def profile(self, x, y, rings, material, slope=0):
        start = len(self.vertices)
        count = 24
        for width, depth, radius, z in rings:
            for px, py in rounded(width, depth, radius):
                self.vertices.append((x + px, y + py, z + slope * py))
        self.face(list(range(start + count - 1, start - 1, -1)), material)
        for j in range(len(rings) - 1):
            a = start + j * count
            for i in range(count):
                k = (i + 1) % count
                self.face((a + i, a + k, a + k + count, a + i + count), material)
        last = start + (len(rings) - 1) * count
        self.face(list(range(last, last + count)), material)

    def polygon(self, points, material=0):
        first = len(self.vertices)
        self.vertices.extend(points)
        self.face(list(range(first, first + len(points))), material)

    def object(self, name, materials, parent):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        for mat in materials:
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", self.indices)
        mesh.update()
        return add_object(name, mesh, parent)


def deck_height(y):
    return 0.014 + 0.051 * y


def legend_mesh(labels):
    """Tessellate the bundled Blender font once per distinct legend."""
    geo = Geometry()
    cache = {}
    curve = bpy.data.curves.new("Keyboard lettering source", "FONT")
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.resolution_u = 3
    curve.size = 1
    source = add_object("Keyboard temporary type", curve, None)
    graph = bpy.context.evaluated_depsgraph_get()
    try:
        for text, x, y, z, size in labels:
            if text not in cache:
                curve.body = text
                graph.update()
                evaluated = source.evaluated_get(graph)
                tmp = evaluated.to_mesh()
                tmp.calc_loop_triangles()
                cache[text] = (
                    [v.co.copy() for v in tmp.vertices],
                    [tuple(t.vertices) for t in tmp.loop_triangles],
                )
                evaluated.to_mesh_clear()
            verts, tris = cache[text]
            base = len(geo.vertices)
            geo.vertices.extend(
                (x + v.x * size, y + v.y * size, z + v.y * size * 0.051) for v in verts
            )
            for tri in tris:
                geo.face(tuple(base + i for i in tri), 0)
    finally:
        bpy.data.objects.remove(source, do_unlink=True)
        bpy.data.curves.remove(curve)
    return geo


def build():
    root = add_object("StudioKeyboard", None, None)
    case = add_object("KeyboardCase", None, root)
    keys = add_object("KeyboardKeys", None, root)
    aluminum = material("satin champagne", (0.64, 0.53, 0.415), 0.65, 0.31)
    pearl = material("porcelain keycaps", (0.87, 0.817, 0.71), 0, 0.40)
    sand = material("oat modifier keys", (0.64, 0.562, 0.448), 0, 0.42)
    caramel = material("apricot accent", (0.72, 0.355, 0.172), 0, 0.39)
    seal = material("rubber and shadow joint", (0.082, 0.067, 0.054), 0, 0.69)
    plate = material("warm alloy switch plate", (0.255, 0.205, 0.157), 0.32, 0.47)
    ink = material("graphite key legends", (0.071, 0.056, 0.045), 0, 0.61)
    light = material("muted green indicator", (0.23, 0.55, 0.34), 0.05, 0.33)
    shell = Geometry()
    for x in (-WIDTH * 0.39, WIDTH * 0.39):
        for y in (-DEPTH * 0.36, DEPTH * 0.36):
            shell.profile(
                x, y, [(0.028, 0.007, 0.003, 0), (0.029, 0.008, 0.003, 0.0022)], 1
            )
    shell.profile(
        0,
        0,
        [
            (WIDTH - 0.006, DEPTH - 0.006, 0.008, 0.0018),
            (WIDTH - 0.002, DEPTH - 0.002, 0.008, 0.0037),
            (WIDTH - 0.002, DEPTH - 0.002, 0.008, 0.0048),
        ],
        1,
    )
    # The slope starts above the straight bottom seam.
    shell.profile(
        0,
        0,
        [
            (WIDTH - 0.001, DEPTH - 0.001, 0.008, 0.0088),
            (WIDTH, DEPTH, 0.0085, 0.0096),
            (WIDTH, DEPTH, 0.0085, 0.0131),
            (WIDTH - 0.0015, DEPTH - 0.0015, 0.008, 0.014),
        ],
        0,
        0.051,
    )
    # Fill the transition between the level lower enclosure and sloping top shell.
    shell.profile(
        0,
        0,
        [
            (WIDTH - 0.0035, DEPTH - 0.0035, 0.008, 0.0044),
            (WIDTH - 0.002, DEPTH - 0.002, 0.008, 0.0052),
            (WIDTH - 0.002, DEPTH - 0.002, 0.008, 0.0126),
        ],
        0,
    )
    shell.profile(
        0,
        -0.001,
        [
            (WIDTH - 0.010, DEPTH - 0.012, 0.005, deck_height(-0.001) + 0.0001),
            (WIDTH - 0.011, DEPTH - 0.013, 0.0048, deck_height(-0.001) + 0.0008),
        ],
        2,
        0.051,
    )
    for i in range(3):
        x = WIDTH / 2 - 0.018 - i * 0.005
        y = DEPTH / 2 - 0.0035
        shell.profile(
            x,
            y,
            [
                (0.0018, 0.0013, 0.00055, deck_height(y) + 0.0001),
                (0.0015, 0.00105, 0.00045, deck_height(y) + 0.00038),
            ],
            3 if i == 0 else 1,
            0.051,
        )
    shell.object(
        "Keyboard enclosure and inset plate", [aluminum, seal, plate, light], case
    )

    caps = Geometry()
    labels = []
    arrow_geometry = Geometry()
    for row, layout in enumerate(ROWS):
        y = (2.5 - row) * PITCH - 0.0015 + (0.0016 if row == 0 else 0)
        for text, units, position in layout:
            x = (position + units / 2 - 8.125) * PITCH
            w = units * PITCH - 0.0016
            h = PITCH - 0.0016
            z = deck_height(y)
            cap_mat = (
                2 if text == "Esc" else 0 if (len(text) == 1 or text == "Space") else 1
            )
            top = z + 0.0081
            caps.profile(
                x,
                y,
                [
                    (w - 0.00055, h - 0.00055, 0.002, z + 0.001),
                    (w, h, 0.002, z + 0.00155),
                    (w - 0.0022, h - 0.0025, 0.0025, top - 0.00065),
                    (w - 0.0034, h - 0.0037, 0.0023, top),
                    (w - 0.0068, h - 0.0064, 0.0016, top - 0.00029),
                ],
                cap_mat,
                0.051,
            )
            top -= 0.00025
            if text == "Space":
                continue
            if text in {"Left", "Up", "Down", "Right"}:
                angle = (
                    {"Right": 0, "Up": 90, "Left": 180, "Down": 270}[text]
                    * math.pi
                    / 180
                )
                pts = []
                for px, py in [
                    (-2.4, -0.36),
                    (0.35, -0.36),
                    (-0.52, -1.31),
                    (0.02, -1.8),
                    (2.05, 0),
                    (0.02, 1.8),
                    (-0.52, 1.31),
                    (0.35, 0.36),
                    (-2.4, 0.36),
                ]:
                    dx = (px * math.cos(angle) - py * math.sin(angle)) * 0.001
                    dy = (px * math.sin(angle) + py * math.cos(angle)) * 0.001
                    pts.append((x + dx, y + dy, top + 0.051 * dy))
                arrow_geometry.polygon(pts)
            elif text in SHIFTED:
                for legend, dx, dy in [
                    (text, -0.00265, -0.0016),
                    (SHIFTED[text], 0.0024, 0.0019),
                ]:
                    labels.append((legend, x + dx, y + dy, top + 0.051 * dy, 0.0045))
            else:
                size = 0.0058 if len(text) == 1 else 0.0039
                labels.append((text, x, y, top, size))
            if text in ("F", "J"):
                caps.profile(
                    x,
                    y - 0.004,
                    [
                        (0.0037, 0.0008, 0.00032, top - 0.00015),
                        (0.0034, 0.00065, 0.00028, top + 0.00013),
                    ],
                    cap_mat,
                    0.051,
                )
    caps.object("Sculpted keycaps and homing bars", [pearl, sand, caramel], keys)
    legend_mesh(labels).object("Printed key legends", [ink], keys)
    arrow_geometry.object("Arrow symbols", [ink], keys)
    root["key_count"] = sum(len(r) for r in ROWS)
    root["pitch_mm"] = PITCH * 1000
    return root
