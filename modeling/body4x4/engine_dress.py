"""Externally visible engine castings, cooling pack and service items, in metres."""

from math import cos, pi, sin

import numpy as np
from scipy.interpolate import PchipInterpolator


def casting(scene, parent, name, x, z, width, length, stations, finish):
    """Loft a softly radiused casting from (height, plan scale) sections."""
    radius = min(width, length) * 0.16
    perimeter = []
    for sx, sz, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for a in np.deg2rad(np.linspace(start, start + 90, 6)):
            perimeter.append(
                (
                    sx * (width / 2 - radius) + radius * cos(a),
                    sz * (length / 2 - radius) + radius * sin(a),
                )
            )
    vertices = [(x + u * k, y, z + v * k) for y, k in stations for u, v in perimeter]
    n = len(perimeter)
    faces = [
        (i + j, i + n + j, i + n + (j + 1) % n, i + (j + 1) % n)
        for i in range(0, len(vertices) - n, n)
        for j in range(n)
    ]
    faces += [tuple(range(n)), tuple(reversed(range(len(vertices) - n, len(vertices))))]
    return scene.mesh(name, parent, vertices, faces, finish)


def hose(scene, parent, name, path, radius, finish="rubber", corrugated=False):
    """A hose follows its centreline with a parallel-transported section frame."""
    points = np.asarray(path)
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    line = PchipInterpolator(distance, points)
    rings = max(12, int(distance[-1] / (0.003 if corrugated else 0.012)))
    stations = np.linspace(0, distance[-1], rings)
    centers = line(stations)
    # Endpoint slopes of axis-monotone splines may vanish at an elbow.
    tangents = np.gradient(centers, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1)[:, None]
    u = np.eye(3)[np.argmin(abs(tangents[0]))]
    angles = np.linspace(0, 2 * pi, 16, endpoint=False)
    vertices = []
    for s, p, axis in zip(stations, centers, tangents):
        u = u - np.dot(u, axis) * axis
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        r = radius * (1 + 0.09 * cos(s * 2 * pi / 0.015)) if corrugated else radius
        vertices.extend(
            p + r * (np.cos(angles)[:, None] * u + np.sin(angles)[:, None] * v)
        )
    n = len(angles)
    faces = [
        (j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i)
        for j in range(len(stations) - 1)
        for i in range(n)
    ]
    faces += [tuple(reversed(range(n))), tuple(range(len(vertices) - n, len(vertices)))]
    return scene.mesh(name, parent, vertices, faces, finish)


def radiator(scene, parent):
    """Stacked cooling tubes behind the front grille, with headers and a puller fan."""
    pack = scene.group("CoolingPack", parent)
    for side in (-1, 1):
        casting(
            scene,
            pack,
            "RadiatorTank" + str(side),
            side * 0.328,
            1.934,
            0.054,
            0.082,
            ((0.746, 0.85), (0.757, 1), (1.035, 1), (1.049, 0.83)),
            "paint",
        )
    # All cooling tubes share one draw call; their edges catch light from the grille.
    vertices, faces = [], []
    for y in np.linspace(0.765, 1.033, 36):
        k = len(vertices)
        for x in (-0.304, 0.304):
            vertices.extend(
                (x, y + dy, z)
                for dy, z in (
                    (-0.002, 1.906),
                    (-0.002, 1.957),
                    (0.002, 1.957),
                    (0.002, 1.906),
                )
            )
        faces.extend(
            tuple(k + i for i in face)
            for face in (
                (0, 1, 2, 3),
                (7, 6, 5, 4),
                (0, 4, 5, 1),
                (1, 5, 6, 2),
                (2, 6, 7, 3),
                (3, 7, 4, 0),
            )
        )
    scene.mesh("RadiatorCoreTubes", pack, vertices, faces, "steel")
    scene.rod(
        "FanMotor", pack, (0, 0.891, 1.847), (0, 0.891, 1.898), 0.042, "paint", 28
    )
    for i in range(7):
        theta = 2 * pi * i / 7
        poly = [
            (0.034, 0, -0.004),
            (0.121, 0.38, -0.010),
            (0.131, 0.67, 0.007),
            (0.105, 0.74, 0.011),
            (0.038, 0.46, 0.004),
        ]
        ring = [
            (r * cos(theta + a), 0.891 + r * sin(theta + a), 1.869 + dz)
            for r, a, dz in poly
        ]
        points = ring + [(x, y, z - 0.003) for x, y, z in ring]
        faces = [(0, 1, 2, 3, 4), (9, 8, 7, 6, 5)] + [
            (j, j + 5, (j + 1) % 5 + 5, (j + 1) % 5) for j in range(5)
        ]
        scene.mesh(f"CoolingFanBlade_{i}", pack, points, faces, "paint")


def add_engine_dress(scene, parent):
    radiator(scene, parent)
    motor = scene.group("LongitudinalInlineFour", parent)
    for label, width, length, levels, finish in (
        (
            "PressedOilSump",
            0.251,
            0.514,
            ((0.701, 0.75), (0.724, 0.89), (0.769, 1)),
            "paint",
        ),
        (
            "Crankcase",
            0.358,
            0.575,
            ((0.763, 0.84), (0.79, 0.96), (0.816, 1), (0.950, 0.97)),
            "cast",
        ),
        (
            "CylinderHead",
            0.373,
            0.587,
            ((0.944, 0.96), (0.956, 1), (1.021, 1), (1.029, 0.92)),
            "flange",
        ),
        ("ValveCoverGasket", 0.32, 0.563, ((1.023, 0.96), (1.033, 1)), "rubber"),
        (
            "RibbedCamCover",
            0.315,
            0.553,
            ((1.032, 1), (1.068, 0.97), (1.089, 0.85), (1.098, 0.72)),
            "paint",
        ),
    ):
        casting(scene, motor, label, -0.026, 1.425, width, length, levels, finish)
    for j in range(4):
        z = 1.230 + j * 0.129
        # Repeated runners lead from each cylinder to a common intake plenum.
        hose(
            scene,
            motor,
            f"InletRunner_{j}",
            [
                (0.11, 0.985, z),
                (0.17, 1.014, z),
                (0.222, 1.010, z + 0.015),
                (0.259, 0.972, z + 0.019),
            ],
            0.022,
            "cast",
        )
        for sign in (-1, 1):
            x = -0.026 + sign * 0.163
            scene.rod(
                f"HeadBolt_{j}_{sign}",
                motor,
                (x, 1.023, z),
                (x, 1.035, z),
                0.010,
                "steel",
                6,
            )
    for j in range(4):
        x = -0.135 + j * 0.041
        casting(
            scene,
            motor,
            f"PressedCamRib_{j}",
            x,
            1.420,
            0.016,
            0.392,
            ((1.089, 1), (1.100, 1), (1.103, 0.77)),
            "paint",
        )
    scene.rod(
        "OilFillerCap",
        motor,
        (0.038, 1.088, 1.638),
        (0.038, 1.117, 1.638),
        0.034,
        "damper",
        24,
    )
    scene.box(
        "OilCapGrip", motor, (0.038, 1.119, 1.638), (0.049, 0.009, 0.013), "damper"
    )
    casting(
        scene,
        motor,
        "IntakePlenum",
        0.266,
        1.447,
        0.093,
        0.478,
        ((0.927, 0.80), (0.956, 1), (0.994, 0.92)),
        "cast",
    )
    casting(
        scene,
        parent,
        "PleatedAirbox",
        0.458,
        1.288,
        0.177,
        0.257,
        ((1.069, 0.76), (1.083, 1), (1.145, 1), (1.162, 0.89)),
        "paint",
    )
    for j in range(5):
        scene.box(
            f"AirboxLidRib_{j}",
            parent,
            (0.455, 1.161, 1.209 + j * 0.037),
            (0.127, 0.012, 0.010),
            "rubber",
        )
    hose(
        scene,
        parent,
        "FlexibleInletDuct",
        [
            (0.452, 1.117, 1.412),
            (0.435, 1.117, 1.482),
            (0.36, 1.096, 1.524),
            (0.295, 1.015, 1.555),
            (0.264, 0.980, 1.563),
        ],
        0.035,
        corrugated=True,
    )
    hose(
        scene,
        parent,
        "UpperCoolantHose",
        [
            (-0.181, 0.983, 1.6),
            (-0.259, 1.042, 1.697),
            (-0.290, 1.039, 1.808),
            (-0.325, 1.011, 1.912),
        ],
        0.022,
    )
    for z in (1.757, 1.791):
        scene.rod(
            "CoolantHoseClamp_" + str(z),
            parent,
            (-0.283, 1.041, z),
            (-0.285, 1.041, z + 0.009),
            0.024,
            "steel",
        )
    casting(
        scene,
        parent,
        "BatteryCase",
        -0.468,
        1.445,
        0.189,
        0.247,
        ((1.066, 0.94), (1.075, 1), (1.144, 1), (1.155, 0.97)),
        "rubber",
    )
    scene.box(
        "BatteryHoldDown", parent, (-0.471, 1.16, 1.449), (0.198, 0.010, 0.024), "steel"
    )
    for label, z, finish in (("Positive", 1.54, "damper"), ("Ground", 1.350, "steel")):
        scene.rod(
            "BatteryPost" + label,
            parent,
            (-0.515, 1.152, z),
            (-0.515, 1.168, z),
            0.012,
            finish,
        )
    hose(
        scene,
        parent,
        "BatteryEarthStrap",
        [
            (-0.515, 1.161, 1.35),
            (-0.555, 1.153, 1.34),
            (-0.576, 1.1, 1.294),
            (-0.572, 1.056, 1.288),
        ],
        0.007,
    )
