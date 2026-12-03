"""Fenders, service compartment and rear-hinged bonnet in the vehicle rest frame."""

from math import exp, pi, sin, sqrt

import numpy as np

from modeling.chassis4x4.hardpoints import AXLE_Z, HUB_HEIGHT
from .compartment_rig import CompartmentRig
from .engine_dress import add_engine_dress
from .engine_well import add_engine_well
from .shell import channel
from .stampings import grid_shell


AXIS = (0, 1.329, 0.970)
REAR_Z = 0.979
NOSE_Z = 2.077


def hood_width(t):
    return 0.704 - 0.053 * t - 0.019 * t**4


def hood_y(u, t):
    """Low central plateau and a subtle shoulder running along each tooling line."""
    crown = (1 - u * u) * (0.027 + 0.012 * (1 - t)) * (1 - exp(-((t / 0.125) ** 2)))
    shoulder = 0.010 * exp(-(((abs(u) - 0.69) / 0.105) ** 2)) * sin(pi * t) ** 2
    return 1.328 - 0.151 * t - 0.026 * t**6 + crown + shoulder


def hood_point(u, t, skin):
    z = REAR_Z + (NOSE_Z - REAR_Z) * t
    z += 0.009 * (1 - t) * u * u - 0.039 * t**4 * u**4
    return u * hood_width(t), hood_y(u, t) - 0.0038 * skin, z


def fender_bottom(z):
    d = (z - AXLE_Z) / 0.565
    return max(0.707, HUB_HEIGHT + 0.674 * sqrt(max(0, 1 - d * d)))


def draw_fenders(scene, parent):
    """A crowned shoulder rolls down into the outer wall and over the wheel arch."""
    for side in (-1, 1):
        label = "L" if side > 0 else "R"

        def fender(t, section, skin):
            z = 0.964 + t * 1.119
            h = hood_y(1, t) - 0.003
            outside = 0.950 + 0.046 * sin(pi * t) ** 0.8 - 0.015 * t
            inside = hood_width(t) + 0.007
            # Folded flange at the bonnet seal, convex shoulder, vertical outer skin,
            # and the return that runs over the existing paintable wheel tub.
            profile = [
                (inside - 0.012, h - 0.034),
                (inside - 0.010, h - 0.028),
                (inside, h - 0.025),
                (inside, h - 0.004),
                (inside + 0.008, h),
                ((inside + outside) * 0.5, h - 0.006),
                (outside - 0.029, h - 0.019),
                (outside - 0.009, h - 0.029),
                (outside, h - 0.046),
                (outside, fender_bottom(z) + 0.034),
                (outside - 0.004, fender_bottom(z) + 0.008),
                (outside - 0.017, fender_bottom(z)),
                (outside - 0.036, fender_bottom(z) + 0.003),
            ]
            x, y = profile[section]
            return side * (x - 0.0024 * skin), y - 0.0014 * skin, z

        grid_shell(
            scene,
            "FrontWing_" + label,
            parent,
            np.linspace(0, 1, 75),
            range(13),
            fender,
            "body_camo",
        )

    # Short scuttle ahead of the windshield, with an open gap at the moving heel.
    def scuttle(u, t, skin):
        z = 0.875 + 0.087 * t
        # Local clearance pockets at the two revolving hinge knuckles.
        z -= 0.012 * t * exp(-(((abs(u * 0.92) - 0.55) / 0.080) ** 4))
        return (
            u * 0.92,
            1.321 + 0.003 * (1 - u * u) - 0.008 * (1 - t) - 0.0028 * skin,
            z,
        )

    grid_shell(
        scene,
        "FixedScuttle",
        parent,
        np.linspace(-1, 1, 29),
        np.linspace(0, 1, 5),
        scuttle,
        "body_camo",
    )


def draw_carrier(scene, parent):
    """Slatted part of the front closing panel with a real opening for the cooler."""
    for side in (-1, 1):

        def cheek(u, t, skin):
            z = 2.084 - 0.004 * u - 0.017 * t
            x = 0.524 + u * (0.413 - 0.016 * t)
            y = (0.752 + 0.032 * u) * (1 - t) + (1.141 - 0.013 * u) * t
            return side * x, y, z - 0.0026 * skin

        grid_shell(
            scene,
            "NoseCheek_" + str(side),
            parent,
            np.linspace(0, 1, 10),
            np.linspace(0, 1, 7),
            cheek,
            "body_camo",
        )
    for name, y, height in (
        ("UpperGrilleRail", 1.108, 0.048),
        ("LowerGrilleRail", 0.768, 0.034),
    ):
        scene.box(name, parent, (0, y, 2.081), (1.055, height, 0.014), "body_camo")
    for i in range(7):
        y = 0.800 + i * 0.045
        # The grille slats slope inward and down so the radiator is visible between them.
        path = [
            (-0.526, y, 2.063),
            (-0.33, y + 0.003, 2.078),
            (0, y + 0.005, 2.085),
            (0.33, y + 0.003, 2.078),
            (0.526, y, 2.063),
        ]
        channel(
            scene,
            f"GrilleVane_{i}",
            parent,
            path,
            (0, 0.91, 0.40),
            0.022,
            0.008,
            "paint",
            0.0018,
        )
    for x in (-0.35, 0, 0.35):
        scene.box(
            "GrilleBackStay_" + str(x),
            parent,
            (x, 0.935, 2.051),
            (0.011, 0.301, 0.013),
            "paint",
        )


def draw_hood(scene, parent):
    grid_shell(
        scene,
        "BonnetOuterSkin",
        parent,
        np.linspace(-1, 1, 39),
        np.linspace(0, 1, 37),
        hood_point,
        "body_camo",
    )

    # Open webs leave the reverse of the exterior skin visible between stampings.
    # Each web's flanges touch the skin, its deeper centre is a hat section.
    def web(name, path):
        channel(scene, name, parent, path, (1, 0, 0), 0.052, 0.014, "primer", 0.002)

    for sign in (-1, 1):
        for idx, curve in enumerate((lambda t: 0.89, lambda t: 0.20 + 0.59 * t)):
            path = []
            for t in np.linspace(0.044, 0.945, 20):
                x, y, z = hood_point(sign * curve(t), t, 1)
                path.append((x, y - 0.009, z))
            web(f"BonnetPressing_{sign}_{idx}", path)
    for label, t in (("Heel", 0.038), ("Nose", 0.956)):
        path = []
        for u in np.linspace(-0.92, 0.92, 25):
            x, y, z = hood_point(u, t, 1)
            path.append((x, y - 0.010, z))
        channel(
            scene,
            "BonnetInnerRail_" + label,
            parent,
            path,
            (0, 0, 1),
            0.046,
            0.019,
            "primer",
            0.002,
        )
    # A turned-down edge avoids a paper-thin silhouette under an open lid.
    for side in (-1, 1):

        def lip(t, v, skin):
            x, y, z = hood_point(side, t, 1)
            return x - side * 0.0016 * skin, y - 0.0001 - 0.011 * v, z

        grid_shell(
            scene,
            "BonnetRolledEdge_" + str(side),
            parent,
            np.linspace(0, 1, 32),
            (0, 1),
            lip,
            "body_camo",
        )
    scene.rod(
        "BonnetLatchLoopBase",
        parent,
        (-0.024, 1.132, 2.021),
        (0.024, 1.132, 2.021),
        0.004,
        "steel",
    )
    for x in (-0.024, 0.024):
        scene.rod(
            "BonnetLatchLoopLeg_" + str(x),
            parent,
            (x, 1.132, 2.021),
            (x, 1.174, 2.021),
            0.004,
            "steel",
        )


def add_front_bay(scene, parent):
    bay = scene.group("EngineCompartment", parent)
    moving = CompartmentRig(
        scene, bay, "Hood", hinge=AXIS, tip=hood_point(0, 1, 0), angle_deg=-64
    )
    draw_fenders(scene, bay)
    draw_carrier(scene, bay)
    add_engine_well(scene, bay)
    add_engine_dress(scene, bay)
    draw_hood(scene, moving.panel)
    for side, label in ((1, "L"), (-1, "R")):
        y, z = AXIS[1:]
        x = side * 0.55
        scene.rod(
            "HoodHingePin_" + label,
            bay,
            (x - 0.029, y, z),
            (x + 0.029, y, z),
            0.006,
            "steel",
        )
        # The feet of the fixed and rotating strap attach at different Z stations.
        scene.box(
            "BonnetHingeBase_" + label,
            bay,
            (x, 1.300, 0.956),
            (0.041, 0.009, 0.042),
            "paint",
        )
        scene.rod(
            "BonnetJambEar_" + label,
            bay,
            (x + 0.026, 1.305, 0.950),
            (x + 0.026, y, z),
            0.008,
            "paint",
        )
        # A bored rotating knuckle surrounds the pin with running clearance.
        points = []
        faces = []
        sides = 28
        for xx, r in (
            (x - 0.014, 0.012),
            (x + 0.009, 0.012),
            (x + 0.009, 0.0067),
            (x - 0.014, 0.0067),
        ):
            for a in np.linspace(0, 2 * pi, sides, endpoint=False):
                points.append((xx, y + r * np.cos(a), z + r * sin(a)))
        for k in range(4):
            for j in range(sides):
                n = (j + 1) % sides
                faces.append(
                    (
                        k * sides + n,
                        ((k + 1) % 4) * sides + n,
                        ((k + 1) % 4) * sides + j,
                        k * sides + j,
                    )
                )
        scene.mesh("BonnetHingeSleeve_" + label, moving.panel, points, faces, "steel")
        scene.rod(
            "BonnetHingeStrap_" + label,
            moving.panel,
            (x, y - 0.007, z + 0.012),
            (x, 1.314, 1.039),
            0.005,
            "paint",
        )
        scene.box(
            "BonnetHingeShoe_" + label,
            moving.panel,
            (x, 1.315, 1.038),
            (0.042, 0.009, 0.049),
            "primer",
        )
        t = (1.58 - REAR_Z) / (NOSE_Z - REAR_Z)
        at = hood_point(side * 0.63 / hood_width(t), t, 1)
        anchor = (at[0], at[1] - 0.017, at[2])
        fixed = (side * 0.63, 1.145, 1.15)
        moving.add_strut(label, base=fixed, attachment=anchor)
        scene.box(
            "StrutApronFoot_" + label,
            bay,
            (side * 0.713, 1.122, 1.15),
            (0.142, 0.012, 0.034),
            "paint",
        )
        scene.rod(
            "BonnetStrutPivot_" + label,
            bay,
            (side * 0.639, 1.145, 1.15),
            (side * 0.651, 1.145, 1.15),
            0.006,
            "steel",
        )
        scene.rod(
            "BonnetStrutPedestal_" + label,
            bay,
            (side * 0.651, 1.122, 1.15),
            (side * 0.651, 1.145, 1.15),
            0.007,
            "paint",
        )
        scene.box(
            "StrutBallPlate_" + label,
            moving.panel,
            (at[0], at[1] - 0.006, at[2]),
            (0.038, 0.012, 0.046),
            "paint",
        )
    moving.finish()
    return bay
