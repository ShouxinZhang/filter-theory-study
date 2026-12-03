"""Front independent suspension and rear live axle; wheel meshes attach to spin pivots."""

from . import hardpoints as hp
from .axle_parts import add_brake, differential, ellipsoid, turned
from .moving_links import anchor, axle_shaft, prop, strut, trailing_link


def _transfer_case(scene, parent):
    # Split casing and a small rib fan surround the two flanged outputs.
    center = (0, 0.415, -0.06)
    ellipsoid(scene, "TransferCasting", parent, center, (0.13, 0.084, 0.149), "cast")
    ellipsoid(
        scene,
        "TransferGearBulge",
        parent,
        (-0.084, 0.445, -0.055),
        (0.088, 0.092, 0.116),
        "cast",
    )
    for i in range(5):
        z = -0.125 + i * 0.03
        scene.rod(
            f"TransferRib{i}",
            parent,
            (-0.11, 0.488, z),
            (0.065, 0.48, z),
            0.007,
            "paint",
            10,
        )
    for sign in (-1, 1):
        turned(
            scene,
            f"TransferFlange{sign}",
            parent,
            center,
            (0, 0, sign),
            [
                (0.101, 0.039),
                (0.102, 0.055),
                (0.13, 0.044),
                (0.137, 0.063),
                (0.149, 0.063),
                (0.15, 0.035),
            ],
            "steel",
        )


def _front_corner(scene, station, side, code, rack):
    z = hp.AXLE_Z
    center_y = hp.HUB_HEIGHT
    carrier = anchor(scene, "Carrier_" + code, station, (side * 0.72, center_y, z))
    steer = anchor(scene, "Steer_" + code, carrier)
    spin = anchor(scene, "Spin_" + code, steer, (side * 0.13, 0, 0))
    mounts = hp.front_mounts(side)
    for tier, y, radius in [("lower", 0.325, 0.023), ("upper", 0.527, 0.016)]:
        joint = (0, y - center_y, 0)
        # Both branches share the same outboard joint and mount to a common pivot line.
        for end in ("a", "b"):
            point = mounts[f"{tier}_{end}"]
            trailing_link(
                scene,
                f"Link_{tier.title()}_{end}_{code}",
                station,
                (station, point),
                (carrier, joint),
                radius,
            )
            scene.rod(
                f"WishbonePivot_{tier}_{end}_{code}",
                station,
                (point[0], point[1], point[2] - 0.028),
                (point[0], point[1], point[2] + 0.028),
                radius * 1.35,
                "rubber",
            )
        ellipsoid(
            scene,
            f"Balljoint_{tier}_{code}",
            carrier,
            joint,
            (0.03, 0.025, 0.028),
            "rubber",
        )
    ellipsoid(
        scene,
        "Knuckle_" + code,
        steer,
        (side * 0.027, 0.009, 0),
        (0.039, 0.116, 0.045),
        "cast",
    )
    scene.rod(
        "StubBearing_" + code, steer, (0, 0, 0), (side * 0.098, 0, 0), 0.056, "cast"
    )
    # Steering arm and ball joint behind the kingpin give the tie rod a lever arm.
    steering_point = (-side * 0.036, 0.005, -0.131)
    scene.rod(
        "SteeringArm_" + code, steer, (0, 0.002, 0), steering_point, 0.018, "cast"
    )
    trailing_link(
        scene,
        "Link_TieRod_" + code,
        station,
        (rack, mounts["rack"]),
        (steer, steering_point),
        0.010,
        "zinc",
    )
    # Lower coilover eye attaches immediately inboard of the lower ball joint.
    spring_eye = (-side * 0.031, 0.325 - center_y, -0.03)
    scene.rod(
        "FrontShockLug_" + code,
        carrier,
        (0, 0.325 - center_y, 0),
        spring_eye,
        0.022,
        "cast",
    )
    strut(
        scene,
        "Link_Coilover_" + code,
        station,
        (carrier, spring_eye),
        (station, mounts["spring"]),
    )
    axle_shaft(
        scene,
        code,
        station,
        (station, (side * 0.12, center_y, z)),
        (steer, (side * 0.036, 0, 0)),
    )
    add_brake(scene, code, spin, steer, side * 0.13, side)
    return spin


def add_front(scene, parent):
    station = anchor(scene, "FrontSuspension", parent)
    differential(scene, "FrontDiff", station, (0, hp.HUB_HEIGHT, hp.AXLE_Z), -1)
    _transfer_case(scene, station)
    prop(
        scene,
        "Link_FrontProp",
        station,
        (station, (0, 0.415, 0.09)),
        (station, (0, hp.HUB_HEIGHT, hp.AXLE_Z - 0.242)),
        "F",
    )
    rack = anchor(scene, "RackSlide", station)
    z = hp.front_mounts(1)["rack"][2]
    scene.rod(
        "SteeringRackHousing",
        station,
        (-0.24, 0.408, z),
        (0.24, 0.408, z),
        0.028,
        "cast",
    )
    scene.rod(
        "SteeringRackBar", rack, (-0.38, 0.408, z), (0.38, 0.408, z), 0.013, "zinc"
    )
    for side in (1, -1):
        for i in range(7):
            x = (0.244 + i * 0.013) * side
            scene.rod(
                f"RackBellows_{side}_{i}",
                rack,
                (x - 0.005, 0.408, z),
                (x + 0.005, 0.408, z),
                0.029 - i * 0.0016,
                "rubber",
            )
    return {
        code: _front_corner(scene, station, side, code, rack)
        for side, code in ((1, "FL"), (-1, "FR"))
    }


def add_rear(scene, parent):
    station = anchor(scene, "RearSuspension", parent)
    axle = anchor(scene, "RearAxle", station, (0, hp.HUB_HEIGHT, -hp.AXLE_Z))
    differential(scene, "RearDiff", axle, (0, 0, 0), 1)
    prop(
        scene,
        "Link_RearProp",
        station,
        (station, (0, 0.415, -0.21)),
        (axle, (0, 0, 0.242)),
        "R",
    )
    panhard_end = (-0.50, 0, -0.080)
    scene.rod("PanhardAxleLug", axle, (-0.50, 0, 0), panhard_end, 0.028, "cast")
    trailing_link(
        scene,
        "Link_Panhard",
        station,
        (station, hp.PANHARD_MOUNT),
        (axle, panhard_end),
        0.017,
    )
    spins = {}
    for side, code in ((1, "RL"), (-1, "RR")):
        fixed_x = side * hp.HALF_TRACK
        spin = anchor(scene, "Spin_" + code, axle, (fixed_x, 0, 0))
        spins[code] = spin
        scene.rod(
            "AxleTube_" + code,
            axle,
            (side * 0.097, 0, 0),
            (side * 0.789, 0, 0),
            0.049,
            "paint",
            32,
        )
        turned(
            scene,
            "AxleEnd_" + code,
            axle,
            (side * 0.72, 0, 0),
            (side, 0, 0),
            [
                (0.002, 0.036),
                (0.005, 0.053),
                (0.062, 0.058),
                (0.078, 0.082),
                (0.092, 0.082),
                (0.092, 0.036),
            ],
            "cast",
        )
        m = hp.rear_mounts(side)
        for label, end, radius in [
            ("Lower", (side * 0.465, -0.04, 0), 0.024),
            ("Upper", (side * 0.29, 0.085, 0), 0.019),
        ]:
            scene.rod(
                f"Rear{label}Ear_" + code, axle, (end[0], 0, 0), end, 0.03, "cast"
            )
            trailing_link(
                scene,
                f"Link_{label}_{code}",
                station,
                (station, m[label.lower()]),
                (axle, end),
                radius,
            )
        strut(
            scene,
            "Link_Coilover_" + code,
            station,
            (axle, (side * 0.445, 0.033, 0)),
            (station, m["spring"]),
        )
        add_brake(scene, code, spin, axle, fixed_x, side)
    return spins
