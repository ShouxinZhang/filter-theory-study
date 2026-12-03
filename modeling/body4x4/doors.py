"""Side door stampings and regulator geometry in metres, in the body's Y-up frame."""

from math import asin, cos, radians, sin

import numpy as np

from .door_surfaces import clip, offset, panel, rim
from .door_materials import bind_door_finishes
from .weatherstrip import add_weatherstrip
from .shell import OPENINGS, rounded_contour, skin_x

BELT = 1.392
TRACK_RADIUS = 3.8
TRACK_TOP_X = 0.915
TRACK_CENTER_Y = 0.94
GLASS_THICKNESS = 0.0042


def glass_x(z, y):
    """A cylindrical glass surface rolls down its own arc without crossing the skin."""
    return (
        TRACK_TOP_X
        - TRACK_RADIUS
        + np.sqrt(TRACK_RADIUS**2 - (y - TRACK_CENTER_Y) ** 2)
    )


def outer_x(z, y):
    swage = 0.010 * np.exp(-(((y - 1.297) / 0.022) ** 2))
    crown = 0.008 * np.sin(np.pi * np.clip((y - 0.84) / 0.55, 0, 1)) ** 2
    return skin_x(z, y) + swage + crown


def inner_x(z, y):
    pressed = 0.009 * np.exp(-(((y - 1.006 - 0.022 * np.cos(6 * z)) / 0.035) ** 2))
    return skin_x(z, y) - 0.102 + pressed


def glass_and_frame(scene, parent, suffix, side, skin_edge, upper, rear):
    def reveal(inset):
        # Keep all profiles in correspondence even at the small roof corner radii.
        # They share the sill height so the channel ends cleanly on the belt.
        width, height = np.ptp(upper, axis=0)
        center_z = (upper[:, 0].max() + upper[:, 0].min()) * 0.5
        return (upper - [center_z, BELT]) * [
            1 - 2 * inset / width,
            1 - inset / height,
        ] + [center_z, BELT]

    aperture = reveal(0.028)
    rim(
        scene,
        "WindowSurround_" + suffix,
        parent,
        skin_edge,
        aperture,
        side,
        skin_x,
        0.038,
        "door_enamel",
        back_edge=upper,
    )
    pane_edge = reveal(0.049)
    pane_edge[pane_edge[:, 1] < BELT + 1e-6, 1] = BELT - 0.012
    rim(
        scene,
        "GlassRun_" + suffix,
        parent,
        aperture,
        reveal(0.044),
        side,
        lambda z, y: glass_x(z, y) + 0.005,
        0.012,
        "rubber",
    )
    # A separate fixed aft light leaves the rear wheel arch clear of the moving pane.
    if rear:
        divider = -0.780
        fixed = clip(pane_edge, 0, divider - 0.014, -1)
        panel(
            scene,
            "FixedVentPane_" + suffix,
            parent,
            fixed,
            side,
            glass_x,
            GLASS_THICKNESS,
            "side_glass",
        )
        bar = clip(clip(aperture, 0, divider + 0.012, -1), 0, divider - 0.012, 1)
        panel(
            scene,
            "DivisionBar_" + suffix,
            parent,
            bar,
            side,
            lambda z, y: glass_x(z, y) + 0.007,
            0.016,
            "rubber",
        )
        pane_edge = clip(pane_edge, 0, divider + 0.014, 1)
    center = np.array([side * (TRACK_TOP_X - TRACK_RADIUS), TRACK_CENTER_Y, 0])
    regulator = scene.group("WindowGlass_" + suffix, parent, center)
    highest = pane_edge[:, 1].max()
    # The upper edge stops just under the outer belt wipe.
    drop_angle = asin((highest - TRACK_CENTER_Y) / TRACK_RADIUS) - asin(
        (BELT - 0.010 - TRACK_CENTER_Y) / TRACK_RADIUS
    )
    scene.glb.g["nodes"][regulator]["extras"] = {"lowerAngleRad": -side * drop_angle}
    panel(
        scene,
        "MovablePane_" + suffix,
        regulator,
        pane_edge,
        side,
        glass_x,
        GLASS_THICKNESS,
        "side_glass",
        center,
    )


def pocket_contour(contour, rear):
    # Inboard hemming returns turn away from the cowl and jamb during the first
    # few degrees of swing. The exterior shut line stays on the side aperture.
    center = -0.57 if rear else 0.37
    scale = 0.89 if rear else 0.855
    inner = contour.copy()
    inner[:, 0] = center + (contour[:, 0] - center) * scale
    # Turn the inner sill upward to unload the bulb once the door swings out.
    sill = np.clip((1.04 - contour[:, 1]) / 0.195, 0, 1)
    inner[:, 1] += 0.026 * sill**2
    return inner


def perimeter_returns(scene, parent, suffix, contour, inside, side):
    # Welded bottom and side returns enclose the pocket. Leave the belt open for glass.
    z, y = contour.T
    inside_z, inside_y = inside.T
    layers = [
        np.column_stack((side * outer_x(z, y), y, z)),
        np.column_stack((side * inner_x(inside_z, inside_y), inside_y, inside_z)),
    ]
    n = len(z)
    faces = []
    for i, j in zip(range(n), np.roll(np.arange(n), -1)):
        if min(y[i], y[j]) < BELT - 0.0001:
            quad = (i, j, j + n, i + n)
            faces.append(quad if side > 0 else quad[::-1])
    scene.mesh("FoldedDoorEdge_" + suffix, parent, np.vstack(layers), faces, "paint")
    # A split top flange gives the pane a real opening. The lips follow its rail.
    belt_z = z[abs(y - BELT) < 1e-6]
    stations = np.linspace(min(belt_z), max(belt_z), 28)
    for name, wall, delta in (("Outside", outer_x, 0.006), ("Inside", inner_x, -0.010)):
        xs = np.broadcast_to(glass_x(stations, BELT) + delta, stations.shape)
        vertices = []
        for height, xx in (
            (BELT, wall(stations, BELT)),
            (BELT, xs),
            (BELT - 0.008, xs),
            (BELT - 0.008, wall(stations, BELT)),
        ):
            vertices.extend(
                np.column_stack((side * xx, np.full_like(stations, height), stations))
            )
        if name == "Inside":
            wall_stations = np.linspace(
                inside_z[abs(inside_y - BELT) < 1e-6].min(),
                inside_z[abs(inside_y - BELT) < 1e-6].max(),
                len(stations),
            )
            for j, zz in enumerate(wall_stations):
                vertices[j] = (side * wall(zz, BELT), BELT, zz)
                vertices[3 * len(stations) + j] = (
                    side * wall(zz, BELT - 0.008),
                    BELT - 0.008,
                    zz,
                )
        count = len(stations)
        faces = []
        for k in range(4):
            a, b = k * count, (k + 1) % 4 * count
            for j in range(count - 1):
                faces.append((a + j, a + j + 1, b + j + 1, b + j))
        faces += [
            (0, count, 2 * count, 3 * count),
            (4 * count - 1, 3 * count - 1, 2 * count - 1, count - 1),
        ]
        if (side > 0) == (name == "Outside"):
            faces = [f[::-1] for f in faces]
        scene.mesh("BeltWiper" + name + "_" + suffix, parent, vertices, faces, "rubber")


def handles(scene, parent, suffix, side, z, inner=False):
    """A rounded escutcheon, two feet and an arched pull with finger clearance."""
    y = 1.216 if inner else 1.260
    surface = inner_x if inner else outer_x
    toward = -1 if inner else 1
    depth = 0.048 if inner else 0.034
    span = 0.178 if inner else 0.145
    corners = [
        (z - span * 0.70, y - 0.032),
        (z + span * 0.70, y - 0.032),
        (z + span * 0.70, y + 0.032),
        (z - span * 0.70, y + 0.032),
    ]
    patch = rounded_contour(corners, 0.027)

    def base(zz, yy):
        return surface(zz, yy) + (0.002 if inner else 0.004)

    label = ("Interior" if inner else "Exterior") + "Pull"
    panel(
        scene,
        label + "Escutcheon_" + suffix,
        parent,
        patch,
        side,
        base,
        0.005,
        "rubber",
    )
    points = []
    faces = []
    segments, sides = 30, 12
    for i in range(segments + 1):
        t = i / segments
        frac = min(t, 1 - t)
        u = min(frac / 0.18, 1)
        bow = sin(u * np.pi / 2)
        zz = z + (t - 0.5) * span
        yy = y + 0.008 * bow
        xx = surface(zz, yy) + toward * (0.004 + depth * bow)
        for angle in 2 * np.pi * np.arange(sides) / sides:
            points.append(
                (side * (xx + 0.009 * cos(angle)), yy + 0.012 * sin(angle), zz)
            )
    for i in range(segments):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    faces.extend(
        (
            tuple(reversed(range(sides))),
            tuple(range(segments * sides, (segments + 1) * sides)),
        )
    )
    scene.mesh(
        label + "Grip_" + suffix,
        parent,
        points,
        faces if side > 0 else [f[::-1] for f in faces],
        "paint",
    )


def hinge_hardware(scene, jamb, leaf, suffix, side, pivot_x, pivot_z, y):
    # The pin runs through three separate annuli; the center knuckle swings while
    # the two end eyes and jamb shoe remain attached to the pillar.
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    n = len(angles)

    def sleeve(label, parent, lo, hi):
        vertices = []
        for radius, height in ((0.011, lo), (0.011, hi), (0.0063, hi), (0.0063, lo)):
            vertices.extend(
                np.column_stack(
                    (
                        pivot_x + radius * np.cos(angles),
                        np.full(n, y + height),
                        pivot_z + radius * np.sin(angles),
                    )
                )
            )
        faces = []
        for k in range(4):
            a, b = k * n, (k + 1) % 4 * n
            for i in range(n):
                j = (i + 1) % n
                faces.append((a + i, b + i, b + j, a + j))
        scene.mesh(label + "_" + suffix, parent, vertices, faces, "paint")

    sleeve("HingeKnuckle", leaf, -0.016, 0.016)
    sleeve("JambUpperEye", jamb, 0.018, 0.029)
    sleeve("JambLowerEye", jamb, -0.029, -0.018)
    scene.rod(
        "JambPin_" + suffix,
        jamb,
        (pivot_x, y - 0.031, pivot_z),
        (pivot_x, y + 0.031, pivot_z),
        0.0055,
        "steel",
        24,
    )

    for fixed in (False, True):
        # Fold back to the skin only after the plate has cleared the shut line.
        # Near the axis the sheet is tangential to the wall of its bearing.
        direction = 1 if fixed else -1
        parent = jamb if fixed else leaf
        height = y + 0.0235 if fixed else y
        half_span = 0.004 if fixed else 0.0135
        vertices = []
        skin = skin_x if fixed else outer_x
        stations = (0.0085, 0.022, 0.043, 0.068)
        for distance in stations:
            z = pivot_z + direction * distance
            if distance <= 0.022:
                x = abs(pivot_x) - 0.002
            else:
                x = skin(z, height) + 0.0025
            vertices.extend(
                [
                    (side * (x + dx), height + dy, z)
                    for dx, dy in (
                        (-0.0025, -half_span),
                        (0.0025, -half_span),
                        (0.0025, half_span),
                        (-0.0025, half_span),
                    )
                ]
            )
        faces = [(3, 2, 1, 0), (12, 13, 14, 15)]
        for j in range(3):
            for i in range(4):
                a, b = 4 * j + i, 4 * j + (i + 1) % 4
                faces.append((a, b, b + 4, a + 4))
        if side * direction < 0:
            faces = [f[::-1] for f in faces]
        label = "JambLeaf_" if fixed else "HingeDoorLeaf_"
        scene.mesh(
            label + suffix, parent, vertices, faces, "flange" if fixed else "paint"
        )


def add_door(scene, parent, position, side):
    if position not in ("front", "rear") or side not in (-1, 1):
        raise ValueError("Door position must be front/rear and side must be +1/-1")
    rear = position == "rear"
    suffix = ("R" if rear else "F") + ("L" if side > 0 else "R")
    name = "RearDoor" if rear else "FrontDoor"
    opening = rounded_contour(OPENINGS[name], 0.064)
    # Only the finished outer skin overlaps the opening lip. Keep the original
    # inner tooling and glass geometry to preserve the validated regulator travel.
    outline = offset(opening, 0.01445)
    inner_outline = offset(opening, 0.020)
    bind_door_finishes(scene)
    add_weatherstrip(scene, parent, suffix, side, opening)
    hinge_z = -0.122 if rear else 0.875
    pivot = np.array([side * 0.963, 1.055, hinge_z])
    hinge = scene.group("DoorHinge_" + suffix, parent, pivot)
    scene.glb.g["nodes"][hinge]["extras"] = {
        "openAngleRad": -side * radians(66 if rear else 70)
    }
    local = scene.group("DoorStampings_" + suffix, hinge, -pivot)
    lower = clip(outline, 1, BELT, -1)
    panel(
        scene, "OuterSkin_" + suffix, local, lower, side, outer_x, 0.002, "door_enamel"
    )
    inside = pocket_contour(clip(inner_outline, 1, BELT, -1), rear)
    panel(
        scene, "InnerStamping_" + suffix, local, inside, side, inner_x, 0.002, "primer"
    )
    perimeter_returns(scene, local, suffix, lower, inside, side)
    glass_and_frame(
        scene,
        local,
        suffix,
        side,
        clip(outline, 1, BELT, 1),
        clip(inner_outline, 1, BELT, 1),
        rear,
    )
    handle_z = -0.826 if rear else 0.134
    handles(scene, local, suffix, side, handle_z)
    handles(scene, local, suffix, side, -0.56 if rear else 0.39, inner=True)
    for count, y in enumerate((0.969, 1.175)):
        hinge_hardware(
            scene, parent, local, f"{suffix}_{count}", side, pivot[0], hinge_z, y
        )
    # The rotary latch sits flush in the trailing return, accessible when opened.
    latch_y = 1.125
    boundary = clip(lower, 1, latch_y, 1)
    latch_z = min(z for z, y in boundary if abs(y - latch_y) < 1e-8)
    inner_boundary = clip(inside, 1, latch_y, 1)
    inside_z = min(z for z, y in inner_boundary if abs(y - latch_y) < 1e-8)
    latch_z = 0.45 * latch_z + 0.55 * inside_z
    scene.box(
        "LatchFace_" + suffix,
        local,
        (side * 0.885, latch_y, latch_z),
        (0.034, 0.051, 0.003),
        "steel",
    )
    scene.box(
        "LatchThroat_" + suffix,
        local,
        (side * 0.885, latch_y, latch_z - 0.002),
        (0.017, 0.018, 0.002),
        "rubber",
    )
    return hinge
