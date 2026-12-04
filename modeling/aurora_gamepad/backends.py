"""Map the shared field operations to Blender sockets, GLSL and NumPy."""

from field import PALETTES, STOPS, Signal, linear

GOLD = linear("ffe8af")


def evaluate(field, backend):
    values = []
    for section, op, args in field.steps:
        args = [values[a.index] if isinstance(a, Signal) else a for a in args]
        values.append(backend.emit(section, op, args))
    return values[field.output.index]


class Samples:
    """Linear vertex colours for viewers that only understand standard glTF."""

    def __init__(self, coordinates, role):
        self.xyz = coordinates.T
        self.palette = [linear(c) for c in PALETTES[role]]

    def emit(self, section, op, a):
        import numpy as np

        if op in ("x", "y", "z"):
            return self.xyz["xyz".index(op)]
        if op == "ramp":
            q = np.clip(a[0], 0, 1)
            i = np.minimum(np.searchsorted(STOPS, q, side="right") - 1, len(STOPS) - 2)
            stops = np.asarray(STOPS)
            t = (q - stops[i]) / (stops[i + 1] - stops[i])
            t = (t * t * (3 - 2 * t))[:, None]
            colors = np.asarray(self.palette)
            return colors[i] * (1 - t) + colors[i + 1] * t
        if op == "gild":
            t = a[1][:, None]
            return a[0] * (1 - t) + np.asarray(GOLD) * t
        if op == "scale":
            return a[0] * a[1][:, None]
        if op == "line":
            distance = np.abs(np.mod(a[0] + 0.5, 1) - 0.5)
            return np.clip(1 - distance / a[1], 0, 1)
        if op == "smooth":
            t = np.clip((a[2] - a[0]) / (a[1] - a[0]), 0, 1)
            return t * t * (3 - 2 * t)
        fn = {
            "add": np.add,
            "sub": np.subtract,
            "mul": np.multiply,
            "sin": np.sin,
            "abs": np.abs,
            "floor": np.floor,
            "min": np.minimum,
            "max": np.maximum,
        }
        return fn[op](*a)


class GLSL:
    def __init__(self):
        self.lines = []

    def emit(self, section, op, args):
        a = [str(float(v)) if isinstance(v, (int, float)) else v for v in args]
        dtype = "vec3" if op in ("ramp", "gild", "scale") else "float"
        if op in ("x", "y", "z"):
            return "p." + op
        if op in ("add", "sub", "mul", "scale"):
            token = {"add": "+", "sub": "-", "mul": "*", "scale": "*"}[op]
            expr = f"{a[0]} {token} {a[1]}"
        elif op == "gild":
            expr = f"mix({a[0]}, vec3({', '.join(map(str, GOLD))}), {a[1]})"
        else:
            fn = {
                "smooth": "smoothstep",
                "line": "crystalLine",
                "ramp": "crystalRamp",
            }.get(op, op)
            expr = f"{fn}({', '.join(a)})"
        name = f"s{len(self.lines)}"
        self.lines.append(f"    {dtype} {name} = {expr};")
        return name

    def shader(self, field):
        output = evaluate(field, self)
        ramp = ["    vec3 c = growthPalette[0];"]
        for i, (low, high) in enumerate(zip(STOPS, STOPS[1:])):
            ramp.append(
                f"    c = mix(c, growthPalette[{i + 1}], smoothstep({low}, {high}, t));"
            )
        # Integrate the triangular line profile over a pixel footprint. As a
        # whole number of periods becomes subpixel the exact mean is its width.
        return (
            """uniform vec3 growthPalette[8];
varying vec3 vGrowthP;
float crystalPrimitive(float t, float w) {
    float phase = fract(t + 0.5) - 0.5;
    float edge = min(abs(phase), w);
    return floor(t + 0.5)*w + sign(phase)*(edge - edge*edge/(2.0*w));
}
float crystalLine(float t, float w) {
    float span = max(fwidth(t), 0.0001);
    return clamp((crystalPrimitive(t+0.5*span,w)-crystalPrimitive(t-0.5*span,w))/span,0.0,1.0);
}
vec3 crystalRamp(float t) {
"""
            + "\n".join(ramp)
            + "\n    return c;\n}\nvec3 crystalGrowth(vec3 p) {\n"
            + "\n".join(self.lines)
            + f"\n    return {output};\n}}"
        )


class BlenderNodes:
    def __init__(self, tree, role):
        self.tree, self.role = tree, role
        self.frames = {}
        self.depths = {}
        self.row = {}
        self.group_input = tree.nodes.new("NodeGroupInput")
        self.section = ""
        self.coords = self.node(
            "ShaderNodeSeparateXYZ", [self.group_input.outputs["Position"]]
        )
        self.wire(self.coords.inputs[0], self.group_input.outputs["Position"])

    def node(self, kind, inputs):
        section = self.section or "Growth coordinates"
        if section not in self.frames:
            frame = self.tree.nodes.new("NodeFrame")
            frame.label = section
            frame.location = (len(self.frames) * 2400, 0)
            self.frames[section] = frame
        n = self.tree.nodes.new(kind)
        n.parent = self.frames[section]
        depth = 1 + max(
            (
                self.depths.get(v.node, 0)
                for v in inputs
                if hasattr(v, "node") and v.node.parent == n.parent
            ),
            default=-1,
        )
        key = (section, depth)
        n.location = (depth * 180, -self.row.get(key, 0) * 155)
        self.row[key] = self.row.get(key, 0) + 1
        self.depths[n] = depth
        return n

    def wire(self, socket, value):
        if hasattr(value, "node"):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, operation, *args):
        n = self.node("ShaderNodeMath", args)
        n.operation = operation
        for socket, value in zip(n.inputs, args):
            self.wire(socket, value)
        return n.outputs[0]

    def emit(self, section, op, a):
        self.section = section
        if op in ("x", "y", "z"):
            return self.coords.outputs[op.upper()]
        if op == "ramp":
            n = self.node("ShaderNodeValToRGB", a)
            self.wire(n.inputs[0], a[0])
            ramp = n.color_ramp
            ramp.interpolation = "EASE"
            for i, (pos, c) in enumerate(zip(STOPS, PALETTES[self.role])):
                elem = (
                    ramp.elements[0]
                    if i == 0
                    else ramp.elements[-1]
                    if i == len(STOPS) - 1
                    else ramp.elements.new(pos)
                )
                elem.color = (*linear(c), 1)
            return n.outputs[0]
        if op == "gild":
            n = self.node("ShaderNodeMixRGB", a)
            self.wire(n.inputs[0], a[1])
            self.wire(n.inputs[1], a[0])
            n.inputs[2].default_value = (*GOLD, 1)
            return n.outputs[0]
        if op == "scale":
            n = self.node("ShaderNodeVectorMath", a)
            n.operation = "SCALE"
            self.wire(n.inputs[0], a[0])
            self.wire(n.inputs["Scale"], a[1])
            return n.outputs[0]
        if op == "line":
            # Cycles integrates this profile by sampling the pixel.
            phase = self.math("FRACT", self.math("ADD", a[0], 0.5))
            distance = self.math("ABSOLUTE", self.math("SUBTRACT", phase, 0.5))
            return self.math(
                "MAXIMUM",
                0,
                self.math("SUBTRACT", 1, self.math("DIVIDE", distance, a[1])),
            )
        if op == "smooth":
            n = self.node("ShaderNodeMapRange", a)
            n.interpolation_type = "SMOOTHSTEP"
            for key, v in zip(("From Min", "From Max", "Value"), a):
                self.wire(n.inputs[key], v)
            return n.outputs[0]
        names = {
            "add": "ADD",
            "sub": "SUBTRACT",
            "mul": "MULTIPLY",
            "abs": "ABSOLUTE",
            "floor": "FLOOR",
            "sin": "SINE",
            "min": "MINIMUM",
            "max": "MAXIMUM",
        }
        return self.math(names[op], *a)
