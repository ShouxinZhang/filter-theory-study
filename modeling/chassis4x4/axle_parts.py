"""Wheel-end and driveline forms in a metre-based chassis coordinate system."""

import math

import numpy as np


def turned(scene, name, parent, origin, axis, profile, finish, sides=48):
    """Revolve an ordered axial/radial profile. Its last edge closes to its first."""
    normal = np.asarray(axis, dtype=float)
    normal /= np.linalg.norm(normal)
    radial = np.eye(3)[np.argmin(abs(normal))]
    radial -= radial.dot(normal) * normal
    radial /= np.linalg.norm(radial)
    tangent = np.cross(normal, radial)
    vertices, faces = [], []
    for depth, radius in profile:
        for j in range(sides):
            angle = math.tau * j / sides
            vertices.append(
                origin
                + depth * normal
                + radius * (math.cos(angle) * radial + math.sin(angle) * tangent)
            )
    for i in range(len(profile)):
        k = (i + 1) % len(profile)
        for j in range(sides):
            h = (j + 1) % sides
            a, b, c, d = i * sides + j, i * sides + h, k * sides + h, k * sides + j
            faces.extend(((a, b, c), (a, c, d)))
    return scene.mesh(name, parent, vertices, faces, finish)


def ellipsoid(scene, name, parent, center, radii, finish, sides=24, bands=12):
    """Smooth cast casing with single pole vertices."""
    x, y, z = center
    rx, ry, rz = radii
    vertices = [(x, y - ry, z)]
    faces = []
    for i in range(1, bands):
        lat = math.pi * i / bands - math.pi / 2
        for j in range(sides):
            lon = math.tau * j / sides
            vertices.append(
                (
                    x + rx * math.cos(lat) * math.cos(lon),
                    y + ry * math.sin(lat),
                    z + rz * math.cos(lat) * math.sin(lon),
                )
            )
    top = len(vertices)
    vertices.append((x, y + ry, z))
    for j in range(sides):
        h = (j + 1) % sides
        faces.append((0, 1 + j, 1 + h))
        for i in range(bands - 2):
            a = 1 + i * sides
            faces.extend(
                ((a + j, a + j + sides, a + h + sides), (a + j, a + h + sides, a + h))
            )
        a = 1 + (bands - 2) * sides
        faces.append((a + j, top, a + h))
    return scene.mesh(name, parent, vertices, faces, finish)


def add_brake(scene, code, spin, fixed, fixed_x, side):
    """Vented rotor spins with wheel; floating caliper bridge follows the upright."""
    axis = (side, 0, 0)
    for i, depth in enumerate((-0.05, -0.033)):
        turned(
            scene,
            f"Rotor_{code}_{i}",
            spin,
            (0, 0, 0),
            axis,
            [
                (depth, 0.113),
                (depth, 0.167),
                (depth + 0.001, 0.169),
                (depth + 0.007, 0.169),
                (depth + 0.008, 0.167),
                (depth + 0.008, 0.113),
            ],
            "brake",
            64,
        )
    # Grouped curved vanes maintain an open cooling gap between friction rings.
    vertices, faces = [], []
    for i in range(32):
        a = math.tau * i / 32
        start = len(vertices)
        for x in (-0.042, -0.033):
            for r, phi in (
                (0.115, a),
                (0.165, a + 0.06),
                (0.165, a + 0.10),
                (0.115, a + 0.049),
            ):
                vertices.append((side * x, r * math.cos(phi), r * math.sin(phi)))
        for quad in (
            (0, 1, 2, 3),
            (7, 6, 5, 4),
            (1, 0, 4, 5),
            (2, 1, 5, 6),
            (3, 2, 6, 7),
            (0, 3, 7, 4),
        ):
            p, q, r, t = [start + k for k in quad]
            if side > 0:
                q, t = t, q
            faces.extend(((p, q, r), (p, r, t)))
    scene.mesh("CoolingVanes_" + code, spin, vertices, faces, "cast")
    turned(
        scene,
        "BellAndHub_" + code,
        spin,
        (0, 0, 0),
        axis,
        [
            (-0.094, 0.039),
            (-0.094, 0.055),
            (-0.069, 0.067),
            (-0.052, 0.087),
            (-0.05, 0.115),
            (-0.039, 0.119),
            (-0.037, 0.091),
            (-0.018, 0.074),
            (0.077, 0.072),
            (0.079, 0.097),
            (0.087, 0.097),
            (0.089, 0.081),
            (0.089, 0.039),
        ],
        "cast",
    )
    # The domed bridge runs along the rotor's trailing arc, with inner/outer pad carriers.
    for xoff in (-0.066, -0.02):
        ellipsoid(
            scene,
            f"PadCarrier_{code}_{xoff}",
            fixed,
            (fixed_x + side * xoff, 0.044, -0.137),
            (0.014, 0.065, 0.026),
            "cast",
            20,
        )
    ellipsoid(
        scene,
        "CaliperBridge_" + code,
        fixed,
        (fixed_x - side * 0.043, 0.048, -0.163),
        (0.045, 0.069, 0.028),
        "paint",
    )
    for dy in (-0.006, 0.089):
        scene.rod(
            f"CaliperGuide_{code}_{dy}",
            fixed,
            (fixed_x - side * 0.079, dy, -0.139),
            (fixed_x - side * 0.043, dy, -0.139),
            0.009,
            "zinc",
            10,
        )


def differential(scene, name, parent, origin, pinion_sign):
    x, y, z = origin
    ellipsoid(scene, name + "Casting", parent, origin, (0.167, 0.133, 0.149), "cast")
    direction = (0, 0, pinion_sign)
    turned(
        scene,
        name + "Nose",
        parent,
        origin,
        direction,
        [
            (0.072, 0.039),
            (0.075, 0.101),
            (0.108, 0.086),
            (0.167, 0.067),
            (0.221, 0.047),
            (0.228, 0.055),
            (0.242, 0.055),
            (0.242, 0.035),
        ],
        "cast",
    )
    cover_z = z - pinion_sign * 0.09
    turned(
        scene,
        name + "CoverFlange",
        parent,
        (x, y, cover_z),
        (0, 0, -pinion_sign),
        [
            (-0.011, 0.081),
            (-0.011, 0.124),
            (0.001, 0.129),
            (0.012, 0.12),
            (0.012, 0.081),
        ],
        "paint",
        32,
    )
    ellipsoid(
        scene,
        name + "Cover",
        parent,
        (x, y, cover_z - pinion_sign * 0.017),
        (0.117, 0.115, 0.06),
        "paint",
    )
    for i in range(10):
        ang = math.tau * i / 10
        p = (
            x + 0.119 * math.cos(ang),
            y + 0.119 * math.sin(ang),
            cover_z - pinion_sign * 0.012,
        )
        scene.rod(
            name + f"CoverBolt{i}",
            parent,
            p,
            (p[0], p[1], p[2] - pinion_sign * 0.006),
            0.007,
            "zinc",
            6,
        )
