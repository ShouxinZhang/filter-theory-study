"""Pressed side frames, roof bows, windshield seat and nose carrier for a four-door SUV."""

import numpy as np
from scipy.spatial import Delaunay
from collections import Counter

# Side elevation templates, in (longitudinal Z, height Y) metres. Apertures follow
# door cutlines; the rear side glass and tail light openings remain open.
OUTLINE = [
    (-1.86, 1.08),
    (-1.48, 1.06),
    (-1.18, 1.03),
    (-1.07, 0.94),
    (-0.93, 0.70),
    (0.93, 0.70),
    (0.965, 0.78),
    (0.965, 1.22),
    (0.89, 1.34),
    (0.635, 1.90),
    (0.56, 1.97),
    (0.34, 1.985),
    (-1.28, 1.98),
    (-1.46, 1.915),
    (-1.85, 1.32),
]
OPENINGS = {
    "FrontDoor": [
        (0.006, 0.824),
        (0.827, 0.824),
        (0.876, 0.90),
        (0.877, 1.225),
        (0.564, 1.866),
        (0.499, 1.898),
        (0.022, 1.898),
        (-0.006, 1.54),
    ],
    "RearDoor": [
        (-0.838, 0.824),
        (-0.127, 0.824),
        (-0.12, 1.47),
        (-0.14, 1.898),
        (-0.944, 1.898),
        (-1.045, 1.52),
        (-1.035, 1.20),
        (-0.935, 1.04),
    ],
    "QuarterLight": [
        (-1.684, 1.234),
        (-1.152, 1.184),
        (-1.145, 1.485),
        (-1.057, 1.882),
        (-1.286, 1.875),
        (-1.378, 1.828),
        (-1.696, 1.335),
    ],
}


def rounded_contour(corners, radius, pitch=0.029):
    """Blend corners with quadratic tooling radii, then sample the straight runs."""
    points = np.asarray(corners, dtype=float)
    curves = []
    for i, p in enumerate(points):
        incoming, outgoing = points[i - 1] - p, points[(i + 1) % len(points)] - p
        trim = min(
            radius, 0.32 * np.linalg.norm(incoming), 0.32 * np.linalg.norm(outgoing)
        )
        start = p + trim * incoming / np.linalg.norm(incoming)
        end = p + trim * outgoing / np.linalg.norm(outgoing)
        curves.append((start, p, end))
    result = []
    for i, (start, pivot, end) in enumerate(curves):
        for t in (0.0, 0.25, 0.5, 0.75):
            result.append((1 - t) ** 2 * start + 2 * (1 - t) * t * pivot + t * t * end)
        following = curves[(i + 1) % len(curves)][0]
        intervals = max(1, int(np.ceil(np.linalg.norm(following - end) / pitch)))
        for t in np.arange(intervals) / intervals:
            result.append(end + t * (following - end))
    return np.asarray(result)


def inside(points, polygon):
    """Even–odd test for triangle centroids away from contour edges."""
    z, y = points.T
    result = np.zeros(len(z), dtype=bool)
    for a, b in zip(polygon, np.roll(polygon, -1, axis=0)):
        if a[1] != b[1]:
            result ^= ((a[1] > y) != (b[1] > y)) & (
                z < a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])
            )
    return result


def skin_x(z, y):
    # Tumblehome starts at the beltline. A mild crown breaks up flat side reflections.
    blend = np.clip((y - 1.16) / 0.82, 0, 1)
    return (
        0.940
        - 0.151 * blend**1.16
        - 0.015 * np.clip((-z - 1.1) / 0.75, 0, 1)
        + 0.004 * np.sin(2.5 * z)
    )


def build_side(scene, parent, side, label):
    outer = rounded_contour(OUTLINE, 0.052)
    holes = [rounded_contour(c, 0.064) for c in OPENINGS.values()]
    contours = [outer, *holes]
    points = np.concatenate(contours)
    triangles = Delaunay(points).simplices
    mids = points[triangles].mean(axis=1)
    keep = inside(mids, outer)
    for hole in holes:
        keep &= ~inside(mids, hole)
    edges = points[triangles[:, 1:]] - points[triangles[:, 0, None]]
    area = edges[:, 0, 0] * edges[:, 1, 1] - edges[:, 0, 1] * edges[:, 1, 0]
    triangles = triangles[keep & (area > 1e-12)]
    # Validate all stamped boundaries before extruding. Delaunay is accepted
    # only if it recovers every authored contour edge with one incident face.
    boundary = set()
    offset = 0
    for contour in contours:
        for i in range(len(contour)):
            boundary.add(tuple(sorted((offset + i, offset + (i + 1) % len(contour)))))
        offset += len(contour)
    counts = Counter(
        tuple(sorted((int(a), int(b))))
        for tri in triangles
        for a, b in zip(tri, np.roll(tri, -1))
    )
    if {edge for edge, c in counts.items() if c == 1} != boundary:
        raise ValueError("Side-frame tessellation failed to recover aperture edge")
    n = len(points)
    vertices = []
    for dz in (0, 0.090):
        vertices.extend((side * (skin_x(z, y) - dz), y, z) for z, y in points)
    # In the z/y elevation plane, positive 2D area maps to negative X.
    faces = []
    for a, b, c in triangles:
        faces.extend(((c, b, a), (n + a, n + b, n + c)))
    # Side walls follow the orientation of adjacent outer faces, even in concave areas.
    for tri in triangles:
        for a, b in zip(tri, np.roll(tri, -1)):
            if tuple(sorted((a, b))) in boundary:
                faces.extend(((a, b, b + n), (a, b + n, a + n)))
    if side < 0:
        faces = [tuple(reversed(face)) for face in faces]
    scene.mesh("SideFrame_" + label, parent, vertices, faces, "primer")
    for name, hole in zip(OPENINGS, holes):
        # Form a stepped, narrow hem around the opening at the outside skin.
        # The local normals point into the aperture of the CCW hole contour.
        tangent = np.roll(hole, -1, axis=0) - np.roll(hole, 1, axis=0)
        inward = (
            np.column_stack((-tangent[:, 1], tangent[:, 0]))
            / np.linalg.norm(tangent, axis=1)[:, None]
        )
        coords = []
        quads = []
        profile = (
            (-0.004, 0.0014),
            (0.003, 0.0014),
            (0.010, -0.007),
            (0.010, -0.014),
            (0.006, -0.014),
            (0.006, -0.009),
            (-0.004, -0.001),
        )
        for p, normal in zip(hole, inward):
            for shift, dx in profile:
                z, y = p + shift * normal
                coords.append((side * (skin_x(z, y) + dx), y, z))
        k = len(profile)
        for i in range(len(hole)):
            j = (i + 1) % len(hole)
            for h in range(k):
                nxt = (h + 1) % k
                quads.append((i * k + h, j * k + h, j * k + nxt, i * k + nxt))
        if side > 0:
            quads = [tuple(reversed(q)) for q in quads]
        scene.mesh(name + "_Hem_" + label, parent, coords, quads, "flange")


def channel(
    scene, name, parent, path, guide, width, depth, finish="primer", thickness=0.003
):
    """Sweep folded sheet with radiused shoulders and two horizontal mounting lips.

    The guide points along the section's width. Its second axis is normal to the
    developed sheet. Wrapping the two faces plus both cut ends yields a closed solid.
    """
    centers = np.asarray(path, dtype=float)
    outline = np.array(
        [
            (-0.5, 0),
            (-0.37, 0),
            (-0.34, 0.06),
            (-0.28, 0.80),
            (-0.25, 0.95),
            (-0.21, 1.0),
            (0.21, 1.0),
            (0.25, 0.95),
            (0.28, 0.80),
            (0.34, 0.06),
            (0.37, 0),
            (0.5, 0),
        ]
    ) * np.array([width, depth])
    path2 = [
        outline + np.array([0, -thickness / 2]),
        outline + np.array([0, thickness / 2]),
    ]
    vertices = []
    faces = []
    m = len(outline)
    per = m * 2
    for i, center in enumerate(centers):
        axis = centers[min(i + 1, len(centers) - 1)] - centers[max(0, i - 1)]
        axis /= np.linalg.norm(axis)
        u = np.asarray(guide, dtype=float) - np.dot(guide, axis) * axis
        u /= np.linalg.norm(u)
        v = np.cross(axis, u)
        for layer in path2:
            for lat, dep in layer:
                vertices.append(center + u * lat + v * dep)
    for i in range(len(centers) - 1):
        a = i * per
        b = (i + 1) * per
        for j in range(m - 1):
            faces.extend(
                (
                    (a + j, b + j, b + j + 1, a + j + 1),
                    (a + m + j, a + m + j + 1, b + m + j + 1, b + m + j),
                )
            )
        faces.extend(
            ((a, a + m, b + m, b), (a + m - 1, b + m - 1, b + 2 * m - 1, a + 2 * m - 1))
        )
    for j in range(m - 1):
        b = (len(centers) - 1) * per
        faces.extend(
            ((j, j + 1, m + j + 1, m + j), (b + j, b + m + j, b + m + j + 1, b + j + 1))
        )
    return scene.mesh(name, parent, vertices, [q[::-1] for q in faces], finish)


def across(scene, parent, name, z, y, half_width, width, depth, crown=0.025):
    path = [
        (half_width * f, y + crown * (1 - f * f), z + 0.014 * (1 - f * f))
        for f in np.linspace(-1, 1, 9)
    ]
    channel(scene, name, parent, path, (0, 0, -1), width, depth)


def add_shell(scene, parent, cargo_opening=False):
    shell = scene.group("UpperBodyStampings", parent)
    for side, label in ((1, "L"), (-1, "R")):
        group = scene.group("BodySide_" + label, shell)
        build_side(scene, group, side, label)
        # Inboard cant construction supports the roof bows clear of the door openings.
        channel(
            scene,
            "Cantrail_" + label,
            group,
            [
                (side * 0.747, 1.93, -1.35),
                (side * 0.745, 1.95, -1.05),
                (side * 0.745, 1.955, -0.08),
                (side * 0.748, 1.95, 0.40),
                (side * 0.751, 1.93, 0.59),
            ],
            (1, 0, 0),
            0.088,
            0.024,
        )
        channel(
            scene,
            "RockerStiffener_" + label,
            group,
            [(side * 0.882, 0.728, -0.92), (side * 0.882, 0.728, 0.92)],
            (1, 0, 0),
            0.104,
            0.024,
            "flange",
        )
        # Radiator carrier is kept beyond the swept front tyre envelope.
        channel(
            scene,
            "ApronUpperRail_" + label,
            group,
            [
                (side * 0.85, 1.235, 0.907),
                (side * 0.78, 1.18, 1.02),
                (side * 0.72, 1.095, 1.28),
                (side * 0.71, 1.075, 1.65),
                (side * 0.70, 1.06, 2.025),
            ],
            (1, 0, 0),
            0.12,
            0.042,
        )
        channel(
            scene,
            "FrontCarrierPillar_" + label,
            group,
            [
                (side * 0.697, 1.072, 2.021),
                (side * 0.65, 0.938, 2.025),
                (side * 0.624, 0.746, 2.024),
            ],
            (1, 0, 0),
            0.105,
            0.034,
        )
    for name, z, y, halfwidth, w, h, crown in (
        ("WindshieldHeader", 0.57, 1.924, 0.762, 0.103, 0.029, 0.023),
        ("CenterRoofBow", -0.073, 1.937, 0.762, 0.094, 0.032, 0.029),
        ("RearRoofBow", -0.754, 1.939, 0.756, 0.070, 0.027, 0.030),
        ("BackLightHeader", -1.345, 1.904, 0.757, 0.110, 0.031, 0.026),
        ("CowlPlenumHeader", 0.890, 1.229, 0.883, 0.122, 0.047, 0.028),
        ("RearBeltBeam", -1.792, 1.154, 0.885, 0.110, 0.041, 0.015),
        ("RadiatorTopTie", 2.024, 1.057, 0.722, 0.113, 0.040, 0.009),
        ("RadiatorLowerTie", 2.024, 0.748, 0.643, 0.082, 0.042, 0.006),
    ):
        if cargo_opening and name == "RearBeltBeam":
            # This development frame brace is replaced by the finished tailgate portal.
            continue
        across(scene, shell, name, z, y, halfwidth, w, h, crown)
    return shell
