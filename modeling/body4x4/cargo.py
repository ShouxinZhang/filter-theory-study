"""Load-through luggage compartment, perimeter Z-pillar stampings and glazed liftgate."""

import numpy as np

from .compartment_rig import CompartmentRig
from .door_materials import bind_door_finishes
from .shell import skin_x
from .stampings import grid_shell

# Profiles are sampled at body height; positive Z is toward the passenger cabin.
_HEIGHT = (0.85, 1.06, 1.23, 1.30, 1.38, 1.68, 1.88, 1.948)
_DEPTH = (-1.901, -1.916, -1.913, -1.895, -1.845, -1.642, -1.502, -1.457)
_WIDTH = (0.737, 0.785, 0.804, 0.803, 0.797, 0.752, 0.721, 0.707)
HINGE = (0, 1.959, -1.500)


def face_z(x, y):
    """Rear face bows aft at the centre then rakes towards the roof above the belt."""
    return (
        np.interp(y, _HEIGHT, _DEPTH)
        - 0.039 * np.clip((y - 1.42) / 0.22, 0, 1)
        - 0.018 * (1 - (x / 0.84) ** 2)
    )


def width_at(y):
    return np.interp(y, _HEIGHT, _WIDTH)


def contour(y0, y1, inset, radius):
    """A rounded variable-width opening with matching stations for adjacent stampings."""
    ring = []
    w = 0.80
    corners = (
        (w - radius, y0 + radius, -90),
        (w - radius, y1 - radius, 0),
        (-w + radius, y1 - radius, 90),
        (-w + radius, y0 + radius, 180),
    )
    for i, (cx, cy, a) in enumerate(corners):
        angles = np.radians(np.linspace(a, a + 90, 9))
        arc = np.column_stack(
            (cx + radius * np.cos(angles), cy + radius * np.sin(angles))
        )
        ring.extend(arc)
        nx, ny, na = corners[(i + 1) % 4]
        end = (
            nx + radius * np.cos(np.radians(na)),
            ny + radius * np.sin(np.radians(na)),
        )
        ring.extend(np.linspace(arc[-1], end, 22)[1:-1])
    ring = np.asarray(ring)
    ring[:, 0] *= (width_at(ring[:, 1]) - inset) / w
    return ring


def formed_ring(scene, parent, name, outer, inner, front, back, material):
    """Sample both faces of a continuous annular pressing, including the deep lower panel."""
    loops = []
    for t, depth in [(f, front) for f in np.linspace(0, 1, 15)] + [
        (f, back) for f in np.linspace(1, 0, 15)
    ]:
        xy = outer * (1 - t) + inner * t
        x, y = xy.T
        loops.append(np.column_stack((x, y, face_z(x, y) + depth)))
    n = len(outer)
    faces = []
    for k in range(len(loops)):
        a, b = k * n, (k + 1) % len(loops) * n
        for i in range(n):
            j = (i + 1) % n
            faces.append((a + i, b + i, b + j, a + j))
    return scene.mesh(name, parent, np.concatenate(loops), faces, material)


def add_load_bay(scene, cargo):
    # Removable central cargo mat sits on the steel floor's bead crests.
    def mat(u, z, layer):
        x = u * (0.367 + 0.023 * np.clip((z + 1.16) / 0.24, 0, 1))
        y = 0.836 + 0.017 * np.clip((-1.48 - z) / 0.31, 0, 1)
        grooves = 0.0035 * max(0.0, np.cos(x * 126)) ** 4
        return x, y + grooves * (1 - layer) - 0.006 * layer, z

    grid_shell(
        scene,
        "CargoRibbedLoadMat",
        cargo,
        np.linspace(-1, 1, 119),
        np.linspace(-1.86, -0.914, 16),
        mat,
        "rubber",
    )
    # The sill is below the cargo floor; its raised grip ribs are only on the outer step.
    grid_shell(
        scene,
        "CargoLowLoadingSill",
        cargo,
        np.linspace(-0.778, 0.778, 47),
        np.linspace(-1.925, -1.855, 11),
        lambda x, z, k: (x, 0.851 + 0.002 * np.cos(220 * (z + 1.92)) - 0.038 * k, z),
        "paint",
    )
    for s, label in ((1, "L"), (-1, "R")):
        path = np.linspace(-1.83, -0.914, 39)

        def liner(z, section, k):
            x, t = section
            arch = 0.4025 + 0.677 * np.sqrt(max(0, 1 - ((z + 1.425) / 0.594) ** 2))
            upper = max(0.89, arch)
            return s * (x + 0.003 * k), 0.832 + t * (upper - 0.832) - 0.003 * k, z

        grid_shell(
            scene,
            "CargoTubLiner_" + label,
            cargo,
            path,
            (
                (0.380, 0),
                (0.383, 0.76),
                (0.392, 0.92),
                (0.412, 1),
                (0.75, 1),
                (0.82, 0.99),
            ),
            liner,
            "paint",
        )
        for n, z in enumerate((-1.72, -1.03)):
            x = s * 0.334
            y = mat(x / 0.367, z, 0)[1] + 0.005
            scene.box(
                f"TieDownFoot_{label}_{n}",
                cargo,
                (x, y, z),
                (0.063, 0.007, 0.044),
                "paint",
            )
            # Folded D-ring: hinge barrel and three bent sides.
            scene.rod(
                f"RingPivot_{label}_{n}",
                cargo,
                (x - 0.023, y + 0.008, z),
                (x + 0.023, y + 0.008, z),
                0.006,
                "steel",
            )
            ring = (
                (x - 0.020, y + 0.009, z),
                (x - 0.018, y + 0.025, z + 0.009),
                (x - 0.011, y + 0.032, z + 0.010),
                (x + 0.011, y + 0.032, z + 0.010),
                (x + 0.018, y + 0.025, z + 0.009),
                (x + 0.020, y + 0.009, z),
            )
            for i, (a, b) in enumerate(zip(ring, ring[1:])):
                scene.rod(
                    f"TieDownLoop_{label}_{n}_{i}", cargo, a, b, 0.0035, "steel", 10
                )


def add_portal(scene, cargo):
    outer = contour(0.824, 1.951, -0.038, 0.077)
    inner = contour(0.861, 1.897, 0.033, 0.071)
    formed_ring(
        scene, cargo, "CargoPortalPress", outer, inner, 0.045, 0.072, "body_camo"
    )
    formed_ring(
        scene,
        cargo,
        "CargoApertureSeal",
        contour(0.848, 1.916, 0.012, 0.073),
        contour(0.858, 1.904, 0.026, 0.070),
        0.039,
        0.048,
        "rubber",
    )
    # Corner fillers sweep from the hatch rebate to the splayed quarter panel.
    for s, label in ((1, "L"), (-1, "R")):

        def corner(u, y, k):
            back = width_at(y) + 0.004
            edge_z = np.interp(
                y,
                (0.84, 1.08, 1.32, 1.915, 1.953),
                (-1.875, -1.86, -1.85, -1.46, -1.37),
            )
            outer = skin_x(edge_z, y)
            x = back + u * (outer - back)
            z = (
                (1 - u) * face_z(back, y)
                + u * edge_z
                - 0.014 * np.sin(np.pi * u)
                + k * 0.006
            )
            return s * x, y, z

        grid_shell(
            scene,
            "RearCornerPillar_" + label,
            cargo,
            np.linspace(0, 1, 9),
            np.linspace(0.855, 1.946, 49),
            corner,
            "body_camo",
        )

        # The interior bin side rises from the arched load tub to the belt. The
        # aft return flange joins the portal and covers the wheel well end face.
        def bin_wall(z, section, k):
            x, level = section
            curve = np.sqrt(max(0.0, 1 - ((z + 1.425) / 0.594) ** 2))
            bottom = max(0.868, 0.4025 + 0.677 * curve)
            y = bottom + level * (1.180 - bottom)
            return s * (x + 0.004 * k), y - 0.0025 * k, z

        bin_section = (
            (0.752, 0),
            (0.788, 0.02),
            (0.793, 0.17),
            (0.798, 0.87),
            (0.812, 1.0),
            (0.840, 1.0),
        )
        grid_shell(
            scene,
            "CargoUpperSideBin_" + label,
            cargo,
            np.linspace(-1.829, -1.035, 39),
            bin_section,
            bin_wall,
            "paint",
        )
        grid_shell(
            scene,
            "CargoTubAftReturn_" + label,
            cargo,
            np.linspace(0, 1, 19),
            np.linspace(0, 1, 10),
            lambda u, v, k: (
                s * (0.38 + 0.42 * u),
                0.842 + v * (0.086 + 0.244 * u * u),
                -1.837 + 0.005 * k + 0.009 * u,
            ),
            "paint",
        )
        grid_shell(
            scene,
            "QuarterLinerJambReturn_" + label,
            cargo,
            np.linspace(0, 1, 12),
            np.linspace(0.884, 1.173, 20),
            lambda u, y, k: (
                s * (0.805 + u * 0.040),
                y,
                (1 - u) * (-1.829) + u * (face_z(0.825, y) + 0.080) + 0.004 * k,
            ),
            "paint",
        )


def add_gate(scene, panel):
    outer = contour(0.859, 1.937, 0, 0.074)
    glazing = contour(1.300, 1.868, 0.139, 0.058)
    formed_ring(
        scene, panel, "LiftgateOuterStamping", outer, glazing, 0, 0.036, "body_camo"
    )
    formed_ring(
        scene,
        panel,
        "LiftgateBondedWindowGasket",
        glazing,
        contour(1.310, 1.858, 0.149, 0.051),
        0.005,
        0.018,
        "rubber",
    )

    # The glass edge is hidden inside the bonded gasket, with actual sheet thickness.
    def glass(u, y, k):
        r = 0.058
        d = max(0, 1.31 + r - y, y - (1.858 - r))
        w = width_at(y) - 0.144 - r + np.sqrt(max(0, r * r - d * d))
        x = u * w
        return x, y, face_z(x, y) + 0.011 + 0.0044 * k

    grid_shell(
        scene,
        "LiftgateCurvedBackLight",
        panel,
        np.linspace(-1, 1, 31),
        np.linspace(1.306, 1.863, 49),
        glass,
        "side_glass",
    )
    # Fine heater traces follow the glass curvature on its cabin face.
    for i, y in enumerate(np.linspace(1.356, 1.802, 9)):
        grid_shell(
            scene,
            f"BackLightHeaterTrace_{i}",
            panel,
            np.linspace(-1, 1, 25),
            (-0.00048, 0.00048),
            lambda u, h, k: (
                u * (width_at(y) - 0.174),
                y + h,
                face_z(u * (width_at(y) - 0.174), y + h) + 0.0159 + 0.00015 * k,
            ),
            "paint",
        )

    def inner(u, y, k):
        x = u * (width_at(y) - 0.077)
        bead = 0.013 * np.exp(-(((y - 1.085 + 0.012 * np.cos(x * 7)) / 0.025) ** 2))
        return x, y, face_z(x, y) + 0.050 + bead + 0.004 * k

    grid_shell(
        scene,
        "LiftgateInteriorTrim",
        panel,
        np.linspace(-1, 1, 43),
        np.linspace(0.931, 1.285, 25),
        inner,
        "paint",
    )
    z = face_z(0, 1.198)
    scene.box(
        "LiftgateHandleRecess",
        panel,
        (0, 1.197, z - 0.003),
        (0.244, 0.048, 0.012),
        "rubber",
    )
    for s in (-1, 1):
        scene.box(
            "LiftgateGripFoot" + str(s),
            panel,
            (s * 0.094, 1.205, z - 0.012),
            (0.021, 0.024, 0.027),
            "paint",
        )
    scene.rod(
        "LiftgatePull",
        panel,
        (-0.100, 1.206, z - 0.025),
        (0.100, 1.206, z - 0.025),
        0.009,
        "paint",
    )
    scene.box(
        "LiftgateLatch",
        panel,
        (0, 0.874, face_z(0, 0.874) + 0.029),
        (0.052, 0.026, 0.021),
        "steel",
    )


def add_cargo_bay(scene, parent):
    bind_door_finishes(scene)
    cargo = scene.group("RearLoadCompartment", parent)
    add_load_bay(scene, cargo)
    add_portal(scene, cargo)
    rig = CompartmentRig(
        scene,
        cargo,
        "Hatch",
        hinge=HINGE,
        tip=(0, 0.865, face_z(0, 0.865)),
        angle_deg=88,
    )
    add_gate(scene, rig.panel)
    for s, label in ((1, "L"), (-1, "R")):
        x = 0.468 * s
        # The moving hinge eye runs on a body pin with two stationary ears.
        axis_y, axis_z = HINGE[1:]
        scene.rod(
            "LiftgateHingePin_" + label,
            cargo,
            (x - 0.038, axis_y, axis_z),
            (x + 0.038, axis_y, axis_z),
            0.005,
            "steel",
        )
        ring = []
        for radius, dx in (
            (0.012, -0.018),
            (0.012, 0.018),
            (0.0065, 0.018),
            (0.0065, -0.018),
        ):
            for a in np.linspace(0, 2 * np.pi, 24, endpoint=False):
                ring.append(
                    (x + dx, axis_y + radius * np.cos(a), axis_z + radius * np.sin(a))
                )
        quads = []
        for row in range(4):
            for i in range(24):
                j = (i + 1) % 24
                quads.append(
                    (
                        row * 24 + i,
                        row * 24 + j,
                        ((row + 1) % 4) * 24 + j,
                        ((row + 1) % 4) * 24 + i,
                    )
                )
        scene.mesh("HatchHingeEye_" + label, rig.panel, ring, quads, "paint")
        scene.box(
            "RoofHingeShoe_" + label,
            cargo,
            (x, axis_y - 0.007, axis_z + 0.083),
            (0.079, 0.012, 0.116),
            "paint",
        )
        for dx in (-0.028, 0.028):
            scene.box(
                "RoofHingeEar_" + label + str(dx),
                cargo,
                (x + dx, axis_y, axis_z + 0.011),
                (0.009, 0.018, 0.043),
                "paint",
            )
        scene.box(
            "HatchHingeLeaf_" + label,
            rig.panel,
            (x, axis_y - 0.012, axis_z - 0.020),
            (0.029, 0.015, 0.037),
            "paint",
        )
        base = (s * 0.624, 1.107, -1.370)
        attachment = (s * 0.641, 1.640, face_z(s * 0.641, 1.640) + 0.041)
        # Base foot lies on the cargo tub with only the offset upright beside the pin.
        scene.box(
            "HatchStrutFoot_" + label,
            cargo,
            (s * 0.657, 1.078, -1.370),
            (0.073, 0.012, 0.068),
            "paint",
        )
        scene.box(
            "HatchStrutEar_" + label,
            cargo,
            (s * 0.643, 1.098, -1.370),
            (0.008, 0.034, 0.027),
            "paint",
        )
        scene.box(
            "HatchStrutLidTab_" + label,
            rig.panel,
            (s * 0.657, 1.640, face_z(s * 0.641, 1.640) + 0.037),
            (0.010, 0.034, 0.029),
            "paint",
        )
        rig.add_strut(label, base=base, attachment=attachment)
    rig.finish()
