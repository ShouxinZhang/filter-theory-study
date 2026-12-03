"""Pressed steel rim and fittings in metres, axle along +X."""

import math

import numpy as np

TAU = 2 * math.pi
PROFILE_RADIUS = [
    0.053,
    0.06,
    0.078,
    0.093,
    0.105,
    0.117,
    0.138,
    0.157,
    0.17,
    0.18,
    0.188,
    0.193,
    0.201,
    0.2086,
]
PROFILE_AXIAL = [
    0.084,
    0.094,
    0.095,
    0.089,
    0.079,
    0.063,
    0.05,
    0.044,
    0.043,
    0.045,
    0.043,
    0.037,
    0.031,
    0.031,
]


def dish(r, a):
    x = np.interp(r, PROFILE_RADIUS, PROFILE_AXIAL)
    lobe = (0.5 + 0.5 * math.cos(8 * a)) ** 2
    return (
        x
        + 0.011 * lobe * math.exp(-(((r - 0.129) / 0.031) ** 2))
        - 0.004 * lobe * math.exp(-(((r - 0.085) / 0.012) ** 2))
    )


def xyz(x, r, a):
    return (x, r * math.cos(a), r * math.sin(a))


class Surface:
    def __init__(self):
        self.xyz = []
        self.uv = []
        self.faces = []

    def grid(self, rows, reverse=False):
        start = len(self.xyz)
        m = len(rows[0])
        for row in rows:
            for p, uv in row:
                self.xyz.append(p)
                self.uv.append(uv)
        for i in range(len(rows) - 1):
            for j in range(m - 1):
                a = start + i * m + j
                b = a + m
                self.faces.extend(
                    ((a, b + 1, b), (a, a + 1, b + 1))
                    if reverse
                    else ((a, b, b + 1), (a, b + 1, a + 1))
                )

    def turn(self, profile, n=160, center=(0, 0), phase=0, hexagon=False):
        # Independent strips preserve crisp flats on fasteners.
        rows = []
        for i, (x, r) in enumerate(profile):
            row = []
            for j in range(n + 1):
                a = TAU * j / n + phase
                rad = (
                    r
                    if not hexagon
                    else r
                    * math.cos(math.pi / 6)
                    / math.cos((a - phase) % (TAU / 6) - math.pi / 6)
                )
                row.append(
                    (
                        (
                            x,
                            center[0] + rad * math.cos(a),
                            center[1] + rad * math.sin(a),
                        ),
                        (j / n * 6, i / (len(profile) - 1)),
                    )
                )
            rows.append(row)
        self.grid(rows)


def disc():
    m = Surface()
    outer = 0.2086
    inner = 0.053
    for sector in range(8):
        a0 = (sector + 0.5) * TAU / 8
        for back in (False, True):
            radii = np.r_[np.linspace(inner, 0.119, 14), np.linspace(0.183, outer, 9)]
            for rr in (radii[:14], radii[14:]):
                rows = []
                for r in rr:
                    row = []
                    for j in range(65):
                        a = a0 + (j / 64 - 0.5) * TAU / 8
                        row.append(
                            (
                                xyz(dish(r, a) - 0.004 * back, r, a),
                                (r * math.cos(a) * 4, r * math.sin(a) * 4),
                            )
                        )
                    rows.append(row)
                m.grid(rows, back)
        # Map an annulus around a rounded triangular vent to the rectangular sector boundary.
        boundary = (
            [(j / 64, 0) for j in range(64)]
            + [(1, j / 20) for j in range(20)]
            + [(1 - j / 64, 1) for j in range(64)]
            + [(0, 1 - j / 20) for j in range(20)]
        )
        boundary.append(boundary[0])

        def ring(t, lip, depth):
            row = []
            for u, v in boundary:
                du, dv = (2 * u - 1), (2 * v - 1)
                theta = math.atan2(dv, du)
                c, s = math.cos(theta), math.sin(theta)
                # A slightly wider outer edge gives the formed vent its keystone silhouette.
                hU = math.copysign(abs(c) ** 0.73, c) * (0.65 + 0.10 * s)
                hV = math.copysign(abs(s) ** 0.79, s) * 0.65
                au = (1 - t) * du + t * (1 + lip) * hU
                av = (1 - t) * dv + t * (1 + lip) * hV
                a = a0 + au * TAU / 16
                r = 0.151 + 0.032 * av
                row.append(
                    (
                        xyz(dish(r, a) + depth, r, a),
                        (r * math.cos(a) * 4, r * math.sin(a) * 4),
                    )
                )
            return row

        rings = [ring(t, 0, 0) for t in np.linspace(0, 0.82, 6)]
        rings += [
            ring(0.94, 0.025, -0.0006),
            ring(1, 0.018, -0.0017),
            ring(1, 0, -0.0034),
            ring(1, -0.008, -0.0074),
            ring(1, 0.014, -0.0085),
            ring(0.93, 0.01, -0.0045),
        ]
        rings += [ring(t, 0, -0.004) for t in np.linspace(0.82, 0, 6)]
        m.grid(rings)
    return m


def wheel():
    result = []
    # Closed spun barrel with rolled flanges, bead seats, safety humps and drop centre.
    barrel = Surface()
    barrel.turn(
        [
            (0.094, 0.2161),
            (0.100, 0.219),
            (0.104, 0.2245),
            (0.105, 0.228),
            (0.1038, 0.230),
            (0.1018, 0.2307),
            (0.099, 0.2289),
            (0.096, 0.222),
            (0.091, 0.2162),
            (0.084, 0.2159),
            (0.069, 0.2159),
            (0.065, 0.2171),
            (0.060, 0.216),
            (0.046, 0.213),
            (0.032, 0.200),
            (0.022, 0.194),
            (-0.040, 0.194),
            (-0.051, 0.198),
            (-0.066, 0.214),
            (-0.072, 0.2167),
            (-0.080, 0.2159),
            (-0.095, 0.216),
            (-0.101, 0.219),
            (-0.105, 0.227),
            (-0.108, 0.229),
            (-0.1098, 0.227),
            (-0.1075, 0.220),
            (-0.101, 0.214),
            (-0.094, 0.211),
            (-0.069, 0.209),
            (-0.052, 0.193),
            (-0.041, 0.189),
            (0.022, 0.189),
            (0.036, 0.195),
            (0.051, 0.208),
            (0.077, 0.211),
            (0.092, 0.212),
            (0.094, 0.2161),
        ],
        256,
    )
    result.append(("Rolled_bead_seats_and_barrel", "Graphite_enamel", barrel))
    result.append(("Pressed_disc_eight_open_vents", "Satin_pewter_coating", disc()))
    rim = Surface()
    rim.turn(
        [
            (0.1005, 0.2261),
            (0.1032, 0.2257),
            (0.1053, 0.2267),
            (0.1056, 0.228),
            (0.1044, 0.2295),
            (0.102, 0.2299),
        ],
        256,
    )
    result.append(("Exposed_flange_edge", "Turned_steel", rim))
    center = Surface()
    center.turn(
        [
            (0.064, 0.0518),
            (0.087, 0.0521),
            (0.093, 0.056),
            (0.097, 0.056),
            (0.099, 0.051),
            (0.103, 0.050),
            (0.107, 0.047),
            (0.110, 0.046),
            (0.118, 0.043),
            (0.121, 0.038),
            (0.121, 0.005),
            (0.121, 0),
        ],
        144,
    )
    result.append(("Stepped_hub_cover", "Graphite_enamel", center))
    plate = Surface()
    plate.turn([(0.1211, 0.034), (0.1217, 0.034), (0.122, 0.032), (0.122, 0.0265)], 96)
    result.append(("Hub_machined_detail", "Turned_steel", plate))
    seats, nuts = Surface(), Surface()
    for i in range(8):
        a = i * TAU / 8
        r = 0.085
        pt = (r * math.cos(a), r * math.sin(a))
        x = dish(r, a)
        seats.turn(
            [
                (x - 0.003, 0.0168),
                (x + 0.002, 0.0168),
                (x + 0.003, 0.0152),
                (x + 0.003, 0.012),
                (x, 0.010),
            ],
            48,
            pt,
        )
        nuts.turn(
            [
                (x + 0.002, 0.0105),
                (x + 0.005, 0.0134),
                (x + 0.008, 0.0134),
                (x + 0.009, 0.0128),
            ],
            48,
            pt,
        )
        nuts.turn(
            [
                (x + 0.007, 0.0122),
                (x + 0.010, 0.0126),
                (x + 0.023, 0.0126),
                (x + 0.0255, 0.0103),
                (x + 0.026, 0.006),
                (x + 0.026, 0),
            ],
            48,
            pt,
            a + 0.13,
            True,
        )
    result.extend(
        [
            ("Conical_lug_seats", "Graphite_enamel", seats),
            ("Eight_capped_hex_lugs", "Zinc_plated_steel", nuts),
        ]
    )
    # Valve on the outer shelf, visible from the face.
    a = 0.8
    c = (0.191 * math.cos(a), 0.191 * math.sin(a))
    v = Surface()
    v.turn(
        [
            (0.037, 0.0057),
            (0.044, 0.0063),
            (0.047, 0.0053),
            (0.048, 0.0038),
            (0.059, 0.0033),
            (0.061, 0.0028),
        ],
        32,
        c,
    )
    v.turn(
        [(0.058, 0.003), (0.059, 0.0039), (0.067, 0.0039), (0.068, 0.0032), (0.068, 0)],
        24,
        c,
    )
    result.append(("Valve_and_dust_cap", "Valve_rubber", v))
    return result
