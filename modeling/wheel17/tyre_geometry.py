"""An indexed toroidal rubber boundary. Dimensions are metres, axle is +X.

The meridian travels from the left bead over the crown to the right bead,
then returns on the inner liner. Each lug occupies a hole in one chart cell.
UV seams are corner attributes, never cuts in the geometric topology.
"""

from dataclasses import dataclass
from math import cos, floor, pi, sin, tau

import numpy as np

# Nominal LT265/70R17. Stations are measured from the centre/bore.
SIDE = (
    (0.092, 0.2159),
    (0.099, 0.2163),
    (0.105, 0.220),
    (0.109, 0.228),
    (0.113, 0.242),
    (0.121, 0.261),
    (0.130, 0.289),
    (0.1355, 0.320),
    (0.1358, 0.337),
)
LINER = (
    (0.092, 0.2159),
    (0.089, 0.2163),
    (0.0876, 0.219),
    (0.087, 0.231),
    (0.095, 0.253),
    (0.107, 0.276),
    (0.114, 0.314),
    (0.111, 0.335),
    (0.104, 0.351),
    (0.085, 0.367),
    (0.052, 0.374),
    (0.0, 0.377),
)
# Stagger and slant vary between lanes but the transformed chart stays
# continuous even at stagger transitions. Adjacent cell clocks share an edge.
LANE_X = (-0.120, -0.071, -0.018, 0.034, 0.078, 0.120)
PHASE = (0.20, -0.23, 0.35, -0.21, 0.30, -0.12)
PITCHES = 51
HALF_SAMPLES = 4
FULL_SAMPLES = 2 * HALF_SAMPLES
CIRC_SAMPLES = PITCHES * FULL_SAMPLES
NOMINAL_DEPTH = 0.0129


def groove_radius(x):
    return 0.3896 - 0.0067 * (abs(x) / 0.12) ** 2.65


@dataclass(frozen=True)
class Sample:
    vertex: int
    uv: tuple


class RubberSurface:
    def __init__(self):
        self.positions = []
        self.triangles = []
        self.materials = []
        self.corner_uv = []
        self.lookup = {}
        pitch = [
            1 + 0.073 * sin(i * 2.66) + 0.045 * cos(i * 1.35) for i in range(PITCHES)
        ]
        self.stations = np.r_[0.0, np.cumsum(pitch)] * (tau / sum(pitch))

    def angle(self, turn_station):
        i = floor(turn_station)
        k = i % PITCHES
        f = turn_station - i
        return (
            tau * (i // PITCHES)
            + self.stations[k]
            + f * (self.stations[k + 1] - self.stations[k])
        )

    def sample(self, x, radius, angle, uv):
        p = (x, radius * cos(angle), radius * sin(angle))
        # Evaluate the same chart corner only once across cells, materials and
        # the 2π seam. Quantization is orders below the delivered float32 mesh.
        key = tuple(round(c, 11) for c in p)
        i = self.lookup.get(key)
        if i is None:
            i = len(self.positions)
            self.lookup[key] = i
            self.positions.append(p)
        return Sample(i, uv)

    def triangle(self, a, b, c, material):
        self.triangles.append((a.vertex, b.vertex, c.vertex))
        self.materials.append(material)
        self.corner_uv.append((a.uv, b.uv, c.uv))

    def bridge(self, outer, inner, material):
        # Chart orientation is clockwise in (meridian, azimuth), outward in XYZ.
        for i in range(len(outer)):
            j = (i + 1) % len(outer)
            self.triangle(outer[i], inner[i], inner[j], material)
            self.triangle(outer[i], inner[j], outer[j], material)

    def lathe(self, profile, phase, side_sign):
        previous = None
        for j, (x, r) in enumerate(profile):
            row = []
            for i in range(CIRC_SAMPLES + 1):
                angle = self.angle(i / FULL_SAMPLES + phase)
                uv = (
                    (angle / tau * 4 * side_sign, (r - 0.2159) / 0.167)
                    if side_sign
                    else (angle / tau * 16, j / (len(profile) - 1) * 2)
                )
                row.append(self.sample(x, r, angle, uv))
            if previous is not None:
                for i in range(CIRC_SAMPLES):
                    self.triangle(
                        previous[i], previous[i + 1], row[i], 0 if side_sign else 1
                    )
                    self.triangle(
                        previous[i + 1], row[i + 1], row[i], 0 if side_sign else 1
                    )
            previous = row

    def arrays(self):
        return (
            np.asarray(self.positions),
            np.asarray(self.triangles, dtype=np.int32),
            np.asarray(self.materials, dtype=np.uint8),
            np.asarray(self.corner_uv),
        )


def rectangle(nx, ny):
    return (
        [(i / nx, 0.0) for i in range(nx)]
        + [(1.0, i / ny) for i in range(ny)]
        + [(1 - i / nx, 1.0) for i in range(nx)]
        + [(0.0, 1 - i / ny) for i in range(ny)]
    )


def relief_cell(mesh, surface, boundary, envelope, head, land_material, cap_material):
    """Extrude rings inward from a common floor boundary; leave no floor under cap."""
    low, high, height = envelope
    outer = [surface(u, v, 0) for u, v in boundary]
    # The footprint is a rounded rectangle, with a heel at the root and a
    # separate rounded crown. Successive rings strictly nest in the chart.
    corner_dirs = []
    for u, v in boundary:
        dx, dy = 2 * u - 1, 2 * v - 1
        norm = (abs(dx) ** 5.4 + abs(dy) ** 5.4) ** (1 / 5.4)
        corner_dirs.append((dx / norm, dy / norm))
    for scale, level, material in (
        (1.0, 0.0, land_material),
        (0.975, 0.025, land_material),
        (0.947, 0.090, land_material),
        (0.858, 0.82, land_material),
        (0.837, 0.935, land_material),
        (0.800, 0.988, cap_material),
        (0.755, 1.0, cap_material),
    ):
        inner = [
            surface(
                0.5 + head * 0.5 * scale * dx,
                (low + high) / 2 + (high - low) * 0.5 * scale * dy,
                height * level,
            )
            for dx, dy in corner_dirs
        ]
        mesh.bridge(outer, inner, material)
        outer = inner
    center = surface(0.5, (low + high) / 2, height)
    for i in range(len(outer)):
        mesh.triangle(outer[i], center, outer[(i + 1) % len(outer)], cap_material)


def build_tread(mesh):
    shape = rectangle(4, HALF_SAMPLES)
    for lane, (x0, x1) in enumerate(zip(LANE_X, LANE_X[1:])):
        for i in range(PITCHES):
            for half in (0, 1):

                def point(u, v, height):
                    x = x0 + (x1 - x0) * u
                    shear = PHASE[lane] * (1 - u) + PHASE[lane + 1] * u
                    shear += (0.075 if lane % 2 else -0.065) * sin(pi * u)
                    a = mesh.angle(i + 0.5 * (half + v) + shear)
                    return mesh.sample(
                        x, groove_radius(x) + height, a, (x * 21, a / tau * 42)
                    )

                # Wide main groove between pitches; narrower sipe through each paired block.
                span = (0.105, 0.976) if half == 0 else (0.024, 0.895)
                relief_cell(mesh, point, shape, (*span, NOMINAL_DEPTH), 0.925, 1, 2)


def build_shoulder(mesh, sign, phase):
    shape = rectangle(4, FULL_SAMPLES)
    for i in range(PITCHES):

        def point(u, v, height):
            # Monotonic radius through the shoulder provides a single surface
            # even where the profile rolls over into the crown.
            f = u if sign < 0 else 1 - u
            radius = 0.337 + (groove_radius(0.12) - 0.337) * f
            x = 0.1358 - 0.0158 * (f**1.55)
            a = mesh.angle(i + v + phase + 0.22 * sin(pi * f))
            return mesh.sample(
                sign * (x + height * f),
                radius,
                a,
                (sign * a / tau * 4, (radius - 0.2159) / 0.167),
            )

        width = 0.73 if i % 2 else 0.90
        relief_cell(
            mesh, point, shape, (0.1, 0.75 if i % 2 else 0.82, 0.0027), width, 0, 0
        )


def build_surface():
    """Return welded positions, triangles, material per face and UV per corner."""
    mesh = RubberSurface()
    mesh.lathe([(-x, r) for x, r in SIDE], PHASE[0], -1)
    build_shoulder(mesh, -1, PHASE[0])
    build_tread(mesh)
    build_shoulder(mesh, 1, PHASE[-1])
    mesh.lathe(SIDE[::-1], PHASE[-1], 1)
    # Ease the different shoulder clocks around the inner liner. The bead ends
    # must use their own clocks so both joins share every position and edge.
    meridian = list(LINER) + [(-x, r) for x, r in LINER[-2::-1]]
    prev = None
    for j, (x, r) in enumerate(meridian):
        v = j / (len(meridian) - 1)
        phase = (1 - v) * PHASE[-1] + v * PHASE[0]
        row = []
        for i in range(CIRC_SAMPLES + 1):
            a = mesh.angle(i / FULL_SAMPLES + phase)
            row.append(mesh.sample(x, r, a, (a / tau * 15, v * 3)))
        if prev:
            for i in range(CIRC_SAMPLES):
                mesh.triangle(prev[i], prev[i + 1], row[i], 1)
                mesh.triangle(prev[i + 1], row[i + 1], row[i], 1)
        prev = row
    return mesh.arrays()
