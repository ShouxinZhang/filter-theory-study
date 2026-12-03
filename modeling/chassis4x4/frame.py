"""Boxed ladder frame and suspension attachment brackets, in metres, +Z forward."""

from bisect import bisect_right

from scipy.spatial import ConvexHull
from math import cos, pi, sin

from .hardpoints import PANHARD_MOUNT, front_mounts, rear_mounts


# Stations are z, rail centre x, bottom, top and width. The deep central web
# tapers into arched axle stations and into the ends of each longitudinal rail.
RAIL_PROFILE = (
    (-2.08, 0.358, 0.585, 0.690, 0.086),
    (-1.83, 0.380, 0.564, 0.712, 0.093),
    (-1.55, 0.390, 0.557, 0.735, 0.102),
    (-1.29, 0.390, 0.554, 0.735, 0.102),
    (-0.84, 0.391, 0.473, 0.658, 0.104),
    (-0.45, 0.404, 0.449, 0.637, 0.106),
    (0.50, 0.404, 0.449, 0.637, 0.106),
    (0.88, 0.395, 0.490, 0.669, 0.104),
    (1.22, 0.390, 0.552, 0.723, 0.101),
    (1.59, 0.390, 0.557, 0.723, 0.101),
    (1.87, 0.358, 0.553, 0.693, 0.095),
    (2.04, 0.342, 0.551, 0.670, 0.086),
)
SERVICE_PORTS = (-1.90, -1.70, -1.12, -0.68, -0.34, 0.17, 0.43, 0.83, 1.04, 1.72, 1.93)
CAB_MOUNT_Z = (-0.76, 0.64)
CAB_MOUNT_X = 0.573


def rail_profile(z):
    section = min(
        max(bisect_right([p[0] for p in RAIL_PROFILE], z) - 1, 0), len(RAIL_PROFILE) - 2
    )
    a, b = RAIL_PROFILE[section : section + 2]
    fraction = (z - a[0]) / (b[0] - a[0])
    fraction = fraction * fraction * (3 - 2 * fraction)
    return tuple(p + (q - p) * fraction for p, q in zip(a[1:], b[1:]))


def section_points(cx, low, high, width):
    """Start on the starboard upright and walk counterclockwise around the tube."""
    bevel = 0.009
    left, right = cx - width / 2, cx + width / 2
    return (
        (right, low + bevel),
        (right, high - bevel),
        (right - bevel, high),
        (left + bevel, high),
        (left, high - bevel),
        (left, low + bevel),
        (left + bevel, low),
        (right - bevel, low),
    )


def add_rail(scene, parent, side, label):
    step = 0.065
    stations = {row[0] for row in RAIL_PROFILE}
    stations.update(RAIL_PROFILE[0][0] + step * i for i in range(1, 64))
    # Reserve an entire longitudinal cell around each aperture.
    half_cell = 0.048
    port_cells = set()
    for center in SERVICE_PORTS:
        stations = {z for z in stations if abs(z - center) > half_cell}
        stations.update((center - half_cell, center + half_cell))
        port_cells.add(center - half_cell)
    stations = sorted(stations)
    vertices, faces = [], []

    def vertex(point):
        vertices.append(point)
        return len(vertices) - 1

    def quad(a, b, c, d, reverse=False):
        faces.extend(((c, b, a), (d, c, a)) if reverse else ((a, b, c), (a, c, d)))

    def section(z, inset):
        cx, low, high, width = rail_profile(z)
        return section_points(side * cx, low + inset, high - inset, width - 2 * inset)

    skins = []
    for inset in (0.0, 0.004):
        rings = [[vertex((x, y, z)) for x, y in section(z, inset)] for z in stations]
        apertures = {}
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            z0, z1 = stations[i : i + 2]
            for j in range(8):
                k = (j + 1) % 8
                corners = (a[j], a[k], b[k], b[j])
                if z0 not in port_cells or j not in (0, 4):
                    quad(*corners, reverse=bool(inset))
                    continue
                # The ring follows the winding of its four surrounding corners:
                # bottom-left -> top-left -> top-right -> bottom-right.
                hole = []
                mid = (z0 + z1) / 2
                for n in range(24):
                    angle = -3 * pi / 4 - n * pi / 12
                    z = mid + 0.030 * cos(angle)
                    x, y0 = section(z, inset)[j]
                    _, y1 = section(z, inset)[k]
                    y = (y0 + y1) / 2 + (0.018 if y1 > y0 else -0.018) * sin(angle)
                    hole.append(vertex((x, y, z)))
                for q, corner in enumerate(corners):
                    start = 6 * q - 3
                    for m in range(start, start + 6):
                        tri = (corner, hole[(m + 1) % 24], hole[m])
                        faces.append(tri[::-1] if inset else tri)
                    tri = (corner, corners[(q + 1) % 4], hole[(start + 6) % 24])
                    faces.append(tri[::-1] if inset else tri)
                apertures[i, j] = hole
        skins.append((rings, apertures))

    outer, outer_ports = skins[0]
    inner, inner_ports = skins[1]
    for end, reverse in ((0, True), (-1, False)):
        for j in range(8):
            k = (j + 1) % 8
            quad(outer[end][j], outer[end][k], inner[end][k], inner[end][j], reverse)
    for key, o in outer_ports.items():
        inside = inner_ports[key]
        for j in range(len(o)):
            k = (j + 1) % len(o)
            quad(o[j], o[k], inside[k], inside[j])
    scene.mesh("Boxed_longitudinal_" + label, parent, vertices, faces, "paint")


def polygon_plate(scene, name, parent, near, far, finish):
    """Extrude a convex, consistently ordered outline; orient triangles outward."""
    points = [*near, *far]
    n = len(near)
    faces = []
    for j in range(1, n - 1):
        faces.extend(((0, j + 1, j), (n, n + j, n + j + 1)))
    for i in range(n):
        j = (i + 1) % n
        faces.extend(((i, j, n + j), (i, n + j, n + i)))
    # Handedness varies with the bracket face chosen by the caller.
    a, b, c = near[:3]
    u = [y - x for x, y in zip(a, b)]
    v = [y - x for x, y in zip(a, c)]
    normal = (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )
    if sum(n * (y - x) for n, x, y in zip(normal, near[0], far[0])) < 0:
        faces = [tri[::-1] for tri in faces]
    scene.mesh(name, parent, points, faces, finish)


def crossmember(scene, parent, name, z, centre_y, end_y, depth, height):
    """A pressed crossmember with a dropped central saddle and bevelled flanges."""
    vertices, faces = [], []
    stations = (
        (-0.398, end_y),
        (-0.34, end_y),
        (-0.24, centre_y + 0.008),
        (-0.16, centre_y),
        (0.16, centre_y),
        (0.24, centre_y + 0.008),
        (0.34, end_y),
        (0.398, end_y),
    )
    for x, y in stations:
        for pz, py in section_points(z, y - height / 2, y + height / 2, depth):
            vertices.append((x, py, pz))
    for i in range(len(stations) - 1):
        for j in range(8):
            a, b = i * 8 + j, i * 8 + (j + 1) % 8
            faces.extend(((a, a + 8, b + 8), (a, b + 8, b)))
    for j in range(1, 7):
        end = len(vertices) - 8
        faces.extend(((0, j, j + 1), (end, end + j + 1, end + j)))
    scene.mesh(name, parent, vertices, faces, "paint")


def cabin_mount(side, z):
    """Centre of the rubber seating face; the body foot clears the washer and bolt."""
    return side * CAB_MOUNT_X, rail_profile(z)[2] - 0.008, z


def cabin_perch(scene, parent, side, z, name):
    """Outrigger tapers to an isolated circular future body mounting pad."""
    _, low, high, _ = rail_profile(z)
    x0, x1 = side * 0.40, side * 0.595
    outline = (
        (x0, low + 0.034),
        (x1, high - 0.077),
        (x1, high - 0.029),
        (x0, high - 0.029),
    )
    polygon_plate(
        scene,
        name + "_web",
        parent,
        [(x, y, z - 0.044) for x, y in outline],
        [(x, y, z + 0.044) for x, y in outline],
        "paint",
    )
    x, seat_y, _ = cabin_mount(side, z)
    scene.rod(
        name + "_isolator",
        parent,
        (x, high - 0.029, z),
        (x, seat_y, z),
        0.038,
        "rubber",
        24,
    )
    scene.rod(
        name + "_washer",
        parent,
        (x, seat_y, z),
        (x, high - 0.004, z),
        0.022,
        "zinc",
        20,
    )
    scene.rod(
        name + "_head",
        parent,
        (x, high - 0.004, z),
        (x, high + 0.004, z),
        0.011,
        "zinc",
        6,
    )


def hanger(scene, parent, name, anchor, rail_x, transverse):
    """Two folded cheeks straddle the joint; the bolt crosses both plates."""
    x, y, z = anchor
    _, low, high, _ = rail_profile(z)
    # Keep a full overlapping weld land even where the anchor is above the rail.
    attach_y = min(max(y, low + 0.035), high - 0.035)
    if abs(y - attach_y) < 0.055:
        attach_y += 0.060 if attach_y < (low + high) / 2 else -0.060
    direction = 1 if attach_y > y else -1

    # A-arm and Panhard axes run longitudinally; radius links and shock
    # eyelets pivot across the chassis. Offset the rail-side weld land.
    def local(across, py, axial):
        if transverse:
            lean = (py - y) / (attach_y - y)
            return (x + (rail_x - x) * lean + axial, py, z + across)
        return (x + across, py, z + axial)

    offset = 0.0 if transverse else rail_x - x
    profile = [
        (offset - 0.038, attach_y),
        (offset + 0.038, attach_y),
        (0.025, y),
        (0.014, y - 0.016 * direction),
        (-0.014, y - 0.016 * direction),
        (-0.025, y),
    ]
    profile = [profile[index] for index in ConvexHull(profile).vertices]
    for i, axial in enumerate((-0.026, 0.026)):
        near = [local(u, py, axial - 0.004) for u, py in profile]
        far = [local(u, py, axial + 0.004) for u, py in profile]
        polygon_plate(scene, name + "_ear_" + str(i), parent, near, far, "paint")
    scene.rod(
        name + "_pin",
        parent,
        local(0, y, -0.039),
        local(0, y, 0.039),
        0.010,
        "zinc",
        16,
    )
    scene.rod(
        name + "_nut", parent, local(0, y, 0.030), local(0, y, 0.040), 0.016, "zinc", 6
    )


def add_frame(scene, parent):
    """Add the frame in chassis coordinates; all suspension pickups remain fixed."""
    part = scene.group("Ladder_frame", parent)
    for side, label in ((1, "L"), (-1, "R")):
        add_rail(scene, part, side, label)
        for i, z in enumerate(CAB_MOUNT_Z):
            cabin_perch(scene, part, side, z, f"Cab_mount_{label}{i}")
        for name, (x, y, z), transverse in frame_anchors(side):
            hanger(
                scene,
                part,
                f"{name}_{label}",
                (x, y, z),
                side * rail_profile(z)[0],
                transverse,
            )

    # Centre and axle saddles leave clearance below the hollow rail sections.
    for args in (
        ("Front_end_tie", 1.96, 0.589, 0.604, 0.080, 0.072),
        ("Front_differential_saddle", 1.425, 0.317, 0.578, 0.114, 0.064),
        ("Steering_rack_tie", 1.225, 0.364, 0.576, 0.084, 0.060),
        ("Transmission_support", -0.06, 0.320, 0.486, 0.116, 0.079),
        ("Rear_link_crossmember", -0.94, 0.503, 0.526, 0.094, 0.075),
        ("Rear_spring_tie", -1.425, 0.680, 0.668, 0.075, 0.064),
        ("Tail_crossmember", -1.954, 0.600, 0.627, 0.098, 0.095),
    ):
        crossmember(scene, part, *args)
    crossmember(scene, part, "Forward_floor_tie", 0.70, 0.430, 0.500, 0.084, 0.065)
    return part


def frame_anchors(side):
    """Locations agreed with the running gear; each tuple names one fixed pickup."""
    for axle, anchors in (("Front", front_mounts(side)), ("Rear", rear_mounts(side))):
        for joint, point in anchors.items():
            yield f"{axle}_{joint}_mount", point, axle == "Rear" or joint == "spring"
    if side == 1:
        yield "Panhard_fixed_end", PANHARD_MOUNT, False
