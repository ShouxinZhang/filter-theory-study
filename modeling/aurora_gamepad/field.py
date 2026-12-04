"""Crystal growth field in the original controller's object space (one unit = 14.6 mm).

One expression graph feeds Cycles, Three.js and a vertex-colour glTF fallback.
All colour constants are linear-light values converted from the art palette.
"""


class Signal:
    def __init__(self, graph, index):
        self.graph = graph
        self.index = index

    def __add__(self, other):
        return self.graph.op("add", self, other)

    __radd__ = __add__

    def __mul__(self, other):
        return self.graph.op("mul", self, other)

    __rmul__ = __mul__

    def __sub__(self, other):
        return self.graph.op("sub", self, other)

    def __rsub__(self, other):
        return self.graph.op("sub", other, self)


def linear(rgb):
    values = [int(rgb[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(
        x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in values
    )


PALETTES = {
    "shell": [
        "ffad38",
        "ff8e9d",
        "b85be2",
        "7397fa",
        "68d8f4",
        "9057df",
        "f47cad",
        "ffac4c",
    ],
    "honey": [
        "d17630",
        "fbbe4f",
        "ffdf81",
        "ffeba0",
        "f7ac43",
        "ffe49b",
        "fdb54f",
        "fff0a9",
    ],
    "rose": [
        "d351a1",
        "f887af",
        "ffb6be",
        "ffd3bc",
        "e887b8",
        "ffb4cc",
        "ffc5ad",
        "ffd4c1",
    ],
}
STOPS = (0.0, 0.13, 0.32, 0.44, 0.52, 0.65, 0.83, 1.0)


class Field:
    def __init__(self):
        self.steps = []
        self.section = "Growth coordinates"
        x, y, z = [self.op(axis) for axis in "xyz"]

        def sin(value):
            return self.op("sin", value)

        # Flow through a solid. A curved band follows the shoulders and can be
        # seen entering the thickness when the piece turns in the light.
        flow = (
            x
            + 1.21 * sin(0.86 * y + 0.53 * z + 0.29 * x)
            + 0.65 * sin(0.95 * x - 0.48 * y + 0.66 * z)
        )
        palette = self.op("ramp", flow * 0.090 + 0.47)
        self.section = "Oblique crystal cleavage"
        bend = 0.18 * sin(1.17 * x - 0.73 * y + 0.58 * z)

        # Shear a triangular lattice with continuous piecewise-linear waves.
        # This breaks repeating squares while keeping flat crystal boundaries.
        def floor(value):
            return self.op("floor", value)

        def wave(value):
            return self.op("abs", value - floor(value) - 0.5)

        u = 0.91 * x + 0.48 * y + 0.82 * z + bend
        v = -0.23 * x + 1.15 * y + 0.48 * z
        u = u + 0.83 * wave(0.82 * v + 0.13 * z) + 0.40 * wave(1.3 * v + 0.29 * x)
        v = v + 0.72 * wave(0.59 * u + 0.36 * z) + 0.33 * wave(1.34 * u - 0.31 * z)
        w = 0.66 * x - 0.43 * y + 1.17 * z + 0.16 * sin(x + 0.55 * y)
        diagonal = u + v
        cell = sin(
            2.38 * floor(u) + 4.69 * floor(v) + 3.81 * floor(diagonal) + 0.83 * floor(w)
        )
        # Internal splinters take a different orientation inside each large pane.
        micro_u = 3.61 * u + 1.72 * v + 1.29 * cell + 0.40 * wave(2.8 * w)
        micro_v = -1.48 * u + 3.19 * v + 0.88 * cell + 0.45 * wave(2.3 * u)
        child = sin(
            2.83 * floor(micro_u)
            + 5.21 * floor(micro_v)
            + 4.13 * floor(micro_u + micro_v)
        )
        shade = 0.91 + 0.205 * cell + 0.091 * child
        rock = self.op("scale", palette, shade)
        self.section = "Mineral boundaries"
        junction = self.op("max", self.op("line", u, 0.012), self.op("line", v, 0.014))
        junction = self.op("max", junction, self.op("line", diagonal, 0.012))
        seams = junction * (0.27 + 0.24 * (0.5 + 0.5 * sin(w * 4.13 + v)))
        chips = self.op("line", micro_u + micro_v, 0.024) * (0.12 + 0.09 * child)
        self.section = "Curved silk and gold inclusions"
        arc = (
            0.35 * x
            + 0.78 * y
            + 0.57 * z
            + 0.53 * sin(0.93 * x + 0.46 * y - 0.51 * z)
            + 0.19 * sin(1.8 * w)
        )
        thread = arc * 12.3 + 0.35 * sin(2.1 * u)
        envelope = self.op("smooth", 0.17, 0.88, sin(1.31 * u - 0.69 * v + 0.64 * z))
        hair = (
            self.op("line", thread, 0.046)
            * envelope
            * (0.12 + 0.25 * self.op("smooth", -0.5, 0.9, sin(2.4 * v)))
        )
        # A second nested scale emerges at macro magnification.
        silk = (
            self.op("line", thread * 5.47 + 0.39 * sin(4.37 * w), 0.043)
            * envelope
            * 0.14
        )
        pin = self.op("line", 19.7 * u + 1.2 * sin(v), 0.088) * self.op(
            "line", 21.3 * v + 0.36 * w, 0.085
        )
        gold = self.op("min", 0.88, seams + chips + hair + silk + 0.62 * pin)
        self.output = self.op("gild", rock, gold)

    def op(self, operation, *args):
        signal = Signal(self, len(self.steps))
        self.steps.append((self.section, operation, args))
        return signal
