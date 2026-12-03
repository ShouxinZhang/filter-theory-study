"""Two-anchor links, telescoping struts and prop shafts for the interactive rig."""

import math

import numpy as np


def rest_position(scene, node, local):
    """Anchors belong to station-relative translating groups at bind pose."""
    return np.asarray(local) + scene.anchor_origins[node]


def anchor(scene, name, parent, translation=(0, 0, 0)):
    node = scene.group(name, parent, translation)
    if not hasattr(scene, "anchor_origins"):
        scene.anchor_origins = {}
    scene.anchor_origins[node] = scene.anchor_origins.get(
        parent, np.zeros(3)
    ) + np.asarray(translation)
    return node


def link(scene, name, station, a_node, a_point, b_node, b_point):
    start = rest_position(scene, a_node, a_point)
    end = rest_position(scene, b_node, b_point)
    delta = end - start
    length = float(np.linalg.norm(delta))
    axis = delta / length
    q = np.array([axis[2], 0, -axis[0], 1 + axis[1]])
    q = q / np.linalg.norm(q) if np.linalg.norm(q) > 1e-9 else np.array([1.0, 0, 0, 0])
    node = scene.group(name, station, (start - scene.anchor_origins[station]).tolist())
    payload = scene.glb.g["nodes"][node]
    payload["rotation"] = q.tolist()

    def reference(idx, point):
        return {"node": scene.glb.g["nodes"][idx]["name"], "point": list(point)}

    payload["extras"] = {
        "chassisLink": {
            "a": reference(a_node, a_point),
            "b": reference(b_node, b_point),
            "restLength": length,
        }
    }
    return node, length


def sleeve(scene, name, group, start, end, radius, finish, sides=20):
    scene.rod(name, group, (0, start, 0), (0, end, 0), radius, finish, sides)


def trailing_link(scene, name, station, a, b, radius, finish="paint"):
    node, length = link(scene, name, station, *a, *b)
    sleeve(scene, name + "_Tube", node, 0.01, length - 0.01, radius, finish)
    for label, y in (("A", 0), ("B", length)):
        scene.rod(
            name + "_Eye" + label,
            node,
            (-0.026, y, 0),
            (0.026, y, 0),
            radius * 1.55,
            "cast",
        )
        scene.rod(
            name + "_Silentbloc" + label,
            node,
            (-0.031, y, 0),
            (0.031, y, 0),
            radius * 1.14,
            "rubber",
        )
        scene.rod(
            name + "_Pin" + label,
            node,
            (-0.034, y, 0),
            (0.034, y, 0),
            radius * 0.58,
            "zinc",
            8,
        )
    return node


def coil(scene, name, parent, length, radius):
    # Tube around a helix. The upper and lower turns are close-wound against their seats.
    turns = 6.25
    segments = 125
    section = 8
    vertices, faces = [], []
    for i in range(segments + 1):
        t = i / segments
        angle = t * math.tau * turns
        ease = t - math.sin(math.tau * t) * 0.071
        center = np.array(
            (
                radius * math.cos(angle),
                0.022 + (length - 0.044) * ease,
                radius * math.sin(angle),
            )
        )
        radial = np.array((math.cos(angle), 0, math.sin(angle)))
        advance = (length - 0.044) * (1 - 0.071 * math.tau * math.cos(math.tau * t))
        tangent = np.array(
            (
                -radius * math.sin(angle) * math.tau * turns,
                advance,
                radius * math.cos(angle) * math.tau * turns,
            )
        )
        cross = np.cross(tangent / np.linalg.norm(tangent), radial)
        for j in range(section):
            phi = math.tau * j / section
            vertices.append(
                center + 0.0068 * (math.cos(phi) * radial + math.sin(phi) * cross)
            )
        if i:
            start = i * section
            for j in range(section):
                h = (j + 1) % section
                a, b, c, d = (
                    start - section + j,
                    start - section + h,
                    start + h,
                    start + j,
                )
                faces.extend(((a, b, c), (a, c, d)))
    scene.mesh(name, parent, vertices, faces, "spring")


def strut(scene, name, station, a, b):
    node, length = link(scene, name, station, *a, *b)
    sleeve(scene, name + "_Rod", node, 0.012, length - 0.012, 0.011, "steel")
    sleeve(scene, name + "_Damper", node, 0.012, length * 0.66, 0.023, "damper")
    sleeve(
        scene, name + "_Scraper", node, length * 0.64, length * 0.68, 0.024, "rubber"
    )
    for y in (0.012, length - 0.018):
        sleeve(
            scene,
            name + f"_SpringSeat{y:.3f}",
            node,
            y - 0.006,
            y + 0.006,
            0.058,
            "paint",
        )
    coil(scene, name + "_Coil", node, length, 0.047)


def axle_shaft(scene, code, station, a, b):
    node, length = link(scene, "Link_Halfshaft_" + code, station, *a, *b)
    sleeve(scene, "Spline_" + code, node, 0.009, length - 0.009, 0.019, "steel")
    for i, sign in ((0.035, 1), (length - 0.035, -1)):
        for j in range(5):
            center = i + sign * j * 0.012
            sleeve(
                scene,
                f"CVFold_{code}_{i:.2f}_{j}",
                node,
                center - 0.005,
                center + 0.005,
                0.042 - j * 0.0038,
                "rubber",
            )
        sleeve(
            scene, f"CVClamp_{code}_{i:.2f}", node, i - 0.004, i + 0.004, 0.043, "zinc"
        )


def prop(scene, name, station, a, b, tag):
    node, length = link(scene, name, station, *a, *b)
    spin = scene.group("PropSpin_" + tag, node)
    sleeve(scene, name + "_Tube", spin, 0.035, length - 0.035, 0.033, "paint")
    sleeve(scene, name + "_Slip", spin, length * 0.49, length * 0.67, 0.039, "cast")
    for i, y in enumerate((0.028, length - 0.028)):
        sleeve(scene, name + f"_Flange{i}", spin, y - 0.013, y + 0.013, 0.056, "cast")
        scene.rod(
            name + f"_Cross{i}", spin, (-0.04, y, 0), (0.04, y, 0), 0.013, "steel", 12
        )
