"""Civilian four-door lower body: press-formed floors, wheelhouses and mounting feet."""

from math import cos, hypot, pi, sin
import numpy as np
from modeling.chassis4x4.frame import CAB_MOUNT_X, CAB_MOUNT_Z, cabin_mount
from modeling.chassis4x4.hardpoints import AXLE_Z, HUB_HEIGHT
from .stampings import blend, emboss, grid_shell


def floor_height(x, z):
    ax = abs(x)
    # Deep, broad toe and heel wells fade into the tunnel and the rocker flange.
    toe = blend((z - 0.35) / 0.12)
    central = 1.0 - blend((ax - 0.101) / 0.129)
    tunnel_height = 0.102 + 0.045 * blend((z + 0.77) / 1.25)
    toe_well = blend((ax - 0.24) / 0.12) * blend((0.86 - ax) / 0.10)
    well = (emboss(z - 0.42, 0.39) * 0.045 + emboss(z + 0.54, 0.32) * 0.035) * toe_well
    ribs = sum(
        emboss(ax - station, 0.026) for station in (0.31, 0.42, 0.565, 0.692, 0.786)
    )
    ribs *= 0.011 * (
        blend((z + 0.83) / 0.1) * blend((-0.13 - z) / 0.10)
        + blend((z + 0.055) / 0.1) * blend((0.84 - z) / 0.12)
    )
    y = (
        0.718
        + central * tunnel_height
        - well
        + ribs
        + 0.020 * toe * toe_well * blend((z - 0.65) / 0.21)
    )
    # Flat local press land under each spot-welded top flange.
    distance = min(hypot(ax - CAB_MOUNT_X, z - z0) for z0 in CAB_MOUNT_Z)
    return 0.72 + (y - 0.72) * blend((distance - 0.062) / 0.036)


def add_pan(scene, parent):
    xs = np.linspace(-0.895, 0.895, 115)
    zs = np.linspace(-0.90, 0.90, 85)
    grid_shell(
        scene,
        "PassengerFloorPress",
        parent,
        xs,
        zs,
        lambda x, z, skin: (x, floor_height(x, z) - 0.003 * skin, z),
        "primer",
    )
    # Transverse seat rails are stamped hat sections sitting on the formed wells.
    for row, z in enumerate((-0.57, -0.26, 0.14, 0.47)):
        for s in (-1, 1):

            def rail(x, section, skin):
                dz, h = section
                return x, floor_height(x, z + dz) + h - skin * 0.002, z + dz

            grid_shell(
                scene,
                f"SeatCrossrail_{row}_{s}",
                parent,
                np.linspace(0.24 * s, 0.828 * s, 18),
                (
                    (-0.047, 0.002),
                    (-0.038, 0.002),
                    (-0.026, 0.028),
                    (-0.018, 0.034),
                    (0.019, 0.034),
                    (0.027, 0.028),
                    (0.038, 0.002),
                    (0.047, 0.002),
                ),
                rail,
                "flange",
            )


def add_bulkheads(scene, parent, cargo_opening=False):
    # The cowl leans aft; draw beads outline the pedal and passenger side panels.
    def dash(x, t, skin):
        y = floor_height(x, 0.90) * (1 - t) + 1.24 * t
        beads = (
            (
                0.013 * emboss(abs(x) - 0.61, 0.042)
                + 0.011 * emboss(abs(x) - 0.35, 0.046)
            )
            * blend(t / 0.16)
            * blend((1 - t) / 0.19)
        )
        z = 0.90 - 0.030 * t + beads - 0.050 * emboss(x, 0.20) * blend((0.5 - t) / 0.23)
        # At the floor weld seam the dash is continuous across the tunnel.
        z += 0.050 * emboss(x, 0.20) * blend((0.11 - t) / 0.11)
        return (x, y, z + skin * 0.0028)

    grid_shell(
        scene,
        "DashPanel_and_Toeboard",
        parent,
        np.linspace(-0.89, 0.89, 73),
        np.linspace(0, 1, 21),
        dash,
        "primer",
    )

    # Luggage floor narrows between the wheelhouses and rises behind the rear seat.
    def deck(u, z, skin):
        shoulder = blend((z + 1.16) / 0.26)
        width = 0.404 + 0.491 * shoulder
        x = width * u
        y = 0.813 + 0.017 * blend((-1.50 - z) / 0.28)
        ribs = sum(
            emboss(abs(x) - station, 0.021)
            for station in (0.080, 0.175, 0.27, 0.365, 0.53, 0.68, 0.78)
        )
        y += 0.011 * ribs * blend((z + 1.83) / 0.06) * blend((-0.90 - z) / 0.06)
        return x, y - skin * 0.003, z

    grid_shell(
        scene,
        "RearLoadFloor",
        parent,
        np.linspace(-1, 1, 67),
        np.linspace(-1.83, -0.90, 38),
        deck,
        "primer",
    )
    grid_shell(
        scene,
        "RearSeatRiser",
        parent,
        np.linspace(-0.895, 0.895, 59),
        (0.0, 1.0),
        lambda x, t, skin: (
            x,
            (1 - t) * floor_height(x, -0.90) + t * 0.813,
            -0.90 - skin * 0.003,
        ),
        "flange",
    )

    if cargo_opening:
        # The access version carries a low, load-through sill in the cargo module.
        return

    def backpanel(x, t, skin):
        # Outboard lower edges meet the curved rear wheelhouse instead of bisecting it.
        bottom = 0.830 + 0.115 * blend((abs(x) - 0.392) / 0.14)
        bead = (
            0.012
            * sum(emboss(x - c, 0.037) for c in (-0.55, -0.28, 0, 0.28, 0.55))
            * emboss(t - 0.51, 0.43)
        )
        return (x, bottom * (1 - t) + 1.14 * t, -1.83 + bead - 0.003 * skin)

    grid_shell(
        scene,
        "RearBodyClosingPanel",
        parent,
        np.linspace(-0.89, 0.89, 77),
        np.linspace(0, 1, 14),
        backpanel,
        "primer",
    )


def add_wheelhouse(scene, parent, side, front):
    z0 = AXLE_Z if front else -AXLE_Z
    label = ("F" if front else "R") + ("L" if side > 0 else "R")
    root = scene.group("Wheelhouse_" + label, parent)
    # Crown, outboard downturn, hem fold. Coordinates are x from the centreline
    # and radial crown relief; the well is wider around the steering front tyre.
    profile = (
        (0.398, -0.025),
        (0.408, -0.008),
        (0.426, 0.0),
        (0.471, 0.004),
        (0.526, 0.004),
        (0.541, 0.009),
        (0.555, 0.010),
        (0.570, 0.004),
        (0.796, 0.004),
        (0.818, 0.010),
        (0.832, 0.010),
        (0.846, 0.004),
        (0.969, 0.004),
        (1.002, 0.002),
        (1.019, -0.005),
        (1.025, -0.018),
        (1.025, -0.033),
    )
    angles = np.linspace(-1.24, 1.24, 51)

    def arch(angle, section, skin):
        x, rise = section
        radial = 0.637 + rise - 0.0028 * skin
        return (
            side * (x - skin * 0.0018 * blend((x - 0.99) / 0.035)),
            HUB_HEIGHT + radial * cos(angle),
            z0 + (0.550 + rise - 0.0028 * skin) * sin(angle),
        )

    grid_shell(scene, "WheelArch_" + label, root, angles, profile, arch, "primer")

    # Inner splash wall is skirted upward over the frame and differential braces.
    def apron(angle, t, skin):
        _, top, z = arch(angle, profile[0], 0)
        low = min(top - 0.021, 0.744 if front else 0.812)
        height = low + (top - low) * t
        offset = (
            0.008
            * emboss(t - 0.53, 0.38)
            * sum(emboss(angle - a, 0.095) for a in (-0.63, 0, 0.63))
        )
        return side * (0.398 - offset - 0.0027 * skin), height, z

    grid_shell(
        scene,
        "InnerApron_" + label,
        root,
        angles,
        np.linspace(0, 1, 10),
        apron,
        "primer",
    )
    # A raised, hemmed edge defines the outer wheel opening at oblique angles.
    grid_shell(
        scene,
        "ArchReturn_" + label,
        root,
        angles,
        ((1.018, -0.031), (1.025, -0.032), (1.033, -0.028)),
        arch,
        "flange",
    )

    # A curved extension transfers each crown into the cowl or the rear floor riser.
    # Continue the shell's transverse pressing all the way to the adjoining panel.
    join_angle = -0.73 if front else 0.73
    inward_profile = [p for p in profile if p[0] < 0.89] + [(0.89, 0.004)]

    def extension(section, t, skin):
        x, rise = section
        _, ys, zs = arch(join_angle, (x, rise), 0)
        if front:
            t_dash = (0.952 - floor_height(x, 0.90)) / (1.24 - floor_height(x, 0.90))
            _, ye, ze = (side * x, 0.952, 0.90 - 0.030 * t_dash)
        else:
            ye, ze = 0.813, -0.90
        y = ys + (ye - ys) * t + 0.009 * sin(pi * t) * (1.0 + emboss(x - 0.69, 0.047))
        return side * x, y - 0.0028 * skin, zs + (ze - zs) * t

    grid_shell(
        scene,
        "CrownPressExtension_" + label,
        root,
        inward_profile,
        np.linspace(0, 1, 9),
        extension,
        "primer",
    )


def mount_foot(scene, parent, side, z, index):
    x, seat, _ = cabin_mount(side, z)
    # The annular bearing clears the .022 m chassis washer and closes onto
    # the .038 m rubber boss. Its upper flange is welded to the flat floor land.
    top = 0.717
    profile = (
        (0.024, seat),
        (0.036, seat),
        (0.036, seat + 0.003),
        (0.032, seat + 0.008),
        (0.032, top - 0.015),
        (0.040, top - 0.008),
        (0.056, top - 0.004),
        (0.056, top),
        (0.026, top),
        (0.026, seat + 0.008),
        (0.024, seat + 0.005),
    )
    n = 28
    vertices = [
        (x + r * cos(i * 2 * pi / n), y, z + r * sin(i * 2 * pi / n))
        for r, y in profile
        for i in range(n)
    ]
    faces = [
        (
            j * n + i,
            ((j + 1) % len(profile)) * n + i,
            ((j + 1) % len(profile)) * n + (i + 1) % n,
            j * n + (i + 1) % n,
        )
        for j in range(len(profile))
        for i in range(n)
    ]
    scene.mesh(f"BodyMountFoot_{index}", parent, vertices, faces, "flange")


def add_floor(scene, parent, cargo_opening=False):
    body = scene.group("LowerBody", parent)
    pan = scene.group("StampedFloor", body)
    add_pan(scene, pan)
    add_bulkheads(scene, pan, cargo_opening)
    wells = scene.group("Wheelhouses", body)
    for side in (-1, 1):
        for front in (True, False):
            add_wheelhouse(scene, wells, side, front)
        for i, z in enumerate(CAB_MOUNT_Z):
            mount_foot(scene, pan, side, z, ("L" if side > 0 else "R") + str(i))
    return body
