"""Shared chassis-frame mounting coordinates in metres; positive Z is forward."""

AXLE_Z = 1.425
HALF_TRACK = 0.85
HUB_HEIGHT = 0.4025
PANHARD_MOUNT = (0.420, 0.590, -1.505)


def front_mounts(side):
    """Control arm A is the forward pivot; B is its aft partner."""
    return {
        "lower_a": (side * 0.390, 0.325, AXLE_Z + 0.159),
        "lower_b": (side * 0.390, 0.325, AXLE_Z - 0.159),
        "upper_a": (side * 0.390, 0.527, AXLE_Z + 0.117),
        "upper_b": (side * 0.390, 0.527, AXLE_Z - 0.117),
        "spring": (side * 0.465, 0.830, AXLE_Z - 0.030),
        "rack": (side * 0.380, 0.408, AXLE_Z - 0.200),
    }


def rear_mounts(side):
    return {
        "lower": (side * 0.410, 0.410, -0.80),
        "upper": (side * 0.310, 0.580, -0.94),
        "spring": (side * 0.445, 0.750, -AXLE_Z),
    }
