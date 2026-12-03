"""Fixed engine compartment lining, accessory shelves and drivetrain mounts."""

from math import exp, sqrt

import numpy as np

from modeling.chassis4x4.hardpoints import AXLE_Z, HUB_HEIGHT
from .stampings import grid_shell


def _wheel_crown(z):
    # Stand above the underlying suspension tub through its painted outer radius.
    q = (z - AXLE_Z) / 0.566
    return max(0.730, HUB_HEIGHT + 0.656 * sqrt(max(0, 1 - q * q)))


def add_engine_well(scene, parent):
    well = scene.group("EngineWell", parent)

    # The service well is bowl-shaped; engine mounts bridge the sides and the
    # transmission exits toward the raised centre of the firewall.
    def floor(u, t, skin):
        z = 0.960 + t * 0.991
        y = 0.686 + 0.017 * u * u + 0.004 * exp(-(((abs(u) - 0.53) / 0.07) ** 2))
        return 0.361 * u, y - 0.0035 * skin, z

    grid_shell(
        scene,
        "ServiceWellLowerShield",
        well,
        np.linspace(-1, 1, 27),
        np.linspace(0, 1, 19),
        floor,
        "paint",
    )
    for side in (-1, 1):
        label = "Left" if side > 0 else "Right"

        def apron(t, section, skin):
            z = 0.960 + t * 0.991
            h = _wheel_crown(z)
            upper = 1.259 - 0.157 * t
            profile = (
                (0.359, 0.704),
                (0.367, 0.715),
                (0.370, h - 0.025),
                (0.38, h),
                (0.405, h + 0.006),
                (0.664, h + 0.010),
                (0.681, h + 0.020),
                (0.688, upper - 0.018),
                (0.699, upper),
            )
            x, y = profile[section]
            return side * (x + 0.002 * skin), y - 0.0015 * skin, z

        grid_shell(
            scene,
            "ServiceApron" + label,
            well,
            np.linspace(0, 1, 57),
            range(9),
            apron,
            "paint",
        )
        # Two cast mounting arms transfer block weight to isolators over the rails.
        scene.rod(
            "BlockMountArm" + label,
            well,
            (side * 0.153, 0.832, 1.405),
            (side * 0.339, 0.766, 1.402),
            0.031,
            "cast",
            16,
        )
        scene.rod(
            "BlockMountIsolator" + label,
            well,
            (side * 0.339, 0.712, 1.402),
            (side * 0.339, 0.761, 1.402),
            0.044,
            "rubber",
            16,
        )
        scene.box(
            "BlockMountFoot" + label,
            well,
            (side * 0.339, 0.705, 1.402),
            (0.095, 0.012, 0.118),
            "flange",
        )

    def firewall(u, v, skin):
        x = 0.685 * u
        y = 0.704 + v * (0.615 - 0.002 * u * u)
        # Ribs run vertically in the bulkhead and fade into the perimeter.
        bead = 0.009 * exp(-(((abs(u) - 0.62) / 0.09) ** 2)) * 4 * v * (1 - v)
        return x, y, 0.956 + bead - 0.016 * v**4 - 0.003 * skin

    grid_shell(
        scene,
        "ServiceBulkhead",
        well,
        np.linspace(-1, 1, 35),
        np.linspace(0, 1, 19),
        firewall,
        "paint",
    )
    for name, x, z, width, length in (
        ("Battery", -0.468, 1.445, 0.194, 0.254),
        ("Filter", 0.458, 1.288, 0.183, 0.268),
    ):
        scene.box(name + "Tray", well, (x, 1.065, z), (width, 0.007, length), "paint")
        for sign in (-1, 1):
            zz = z + sign * length * 0.39
            y = _wheel_crown(zz) + 0.010
            scene.box(
                name + "Support" + str(sign),
                well,
                (x, (y + 1.063) / 2, zz),
                (width * 0.74, max(0.003, 1.063 - y), 0.018),
                "paint",
            )
