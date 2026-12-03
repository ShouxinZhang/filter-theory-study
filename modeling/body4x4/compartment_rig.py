"""Rigid skinning and reversible glTF animation for a hinged vehicle closure."""

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation


# Fixed intervals keep independent hood and hatch actions in sync with the gallery.
DURATION = 1.55
_TIMES = np.linspace(0.0, DURATION, 61)


def _accessor(glb, values, kind, *, joints=False, time=False):
    """Animation/skin data have distinct glTF types and buffer target requirements."""
    data = np.ascontiguousarray(values, dtype="<u2" if joints else "<f4")
    view = glb.view(data.tobytes(), target=34962 if joints else None)
    item = {
        "bufferView": view,
        "type": kind,
        "count": len(data),
        "componentType": 5123 if joints else 5126,
    }
    if time:
        item.update(min=[float(data.min())], max=[float(data.max())])
    return glb.push("accessors", item)


@dataclass
class _Strut:
    base: np.ndarray
    arm: np.ndarray
    barrel: int
    piston: int


class CompartmentRig:
    """Author meshes in the rest vehicle frame under panel, then call finish once.

    Positive Y is up and positive Z is forward. The signed opening angle rotates
    around the vehicle X axis. Strut base points stay on the body while the
    attachments follow the moving lid.
    """

    def __init__(self, scene, parent, prefix, hinge, tip, angle_deg):
        self.scene = scene
        self.glb = scene.glb
        self.prefix = prefix
        self.hinge = np.array(hinge, dtype=float)
        self.joints = []
        self.positions = {}
        self.struts = []
        self.root = self._bone("BodyAnchor", parent, self.hinge)
        self.panel = self._bone("Hinge", self.root, self.hinge)
        self._bone("LatchTip", self.panel, tip)
        phase = _TIMES / DURATION
        self.rotations = Rotation.from_euler(
            "x", np.deg2rad(angle_deg) * (phase**2 * (3.0 - 2.0 * phase))[:, None]
        )
        self.glb.g["nodes"][self.panel]["extras"] = {
            "openAngleRad": float(np.deg2rad(angle_deg))
        }

    def _bone(self, label, parent, point):
        point = np.asarray(point, dtype=float)
        index = self.scene.group(
            f"{self.prefix}_{label}", parent, point - self.positions.get(parent, 0)
        )
        self.joints.append(index)
        self.positions[index] = point
        return index

    def _strut_arms(self, strut):
        moving = self.rotations.apply(strut.base + strut.arm - self.hinge) + self.hinge
        return moving - strut.base

    def add_strut(self, side, base, attachment):
        """Build a fixed-length barrel and a sliding rod attached by swivel eyes."""
        base, attachment = (
            np.asarray(base, dtype=float),
            np.asarray(attachment, dtype=float),
        )
        barrel = self._bone("StrutBase_" + side, self.root, base)
        piston = self._bone("StrutEnd_" + side, barrel, attachment)
        strut = _Strut(base, attachment - base, barrel, piston)
        self.struts.append(strut)
        lengths = np.linalg.norm(self._strut_arms(strut), axis=1)
        axis = strut.arm / lengths[0]
        # At full extension the rod still overlaps its guide bushing. At full
        # compression it must fit inside the tube without exiting its base cap.
        barrel_end = lengths.min() - 0.035
        rod_length = lengths.max() - barrel_end + 0.016
        if barrel_end < 0.09 or lengths.min() - rod_length < 0.013:
            raise ValueError(
                f"{self.prefix} {side}: insufficient gas-strut insertion length"
            )

        def rod(name, bone, a, b, radius, finish):
            self.scene.rod(
                f"{self.prefix}_{name}_{side}", bone, a, b, radius, finish, 20
            )

        rod(
            "GasCylinder",
            barrel,
            base + 0.010 * axis,
            base + barrel_end * axis,
            0.0125,
            "paint",
        )
        rod(
            "RodGuide",
            barrel,
            base + (barrel_end - 0.009) * axis,
            base + barrel_end * axis,
            0.0134,
            "rubber",
        )
        rod(
            "PistonRod",
            piston,
            attachment - rod_length * axis,
            attachment - 0.008 * axis,
            0.0055,
            "steel",
        )
        pin = np.array([0.012, 0.0, 0.0])
        for name, bone, eye in (
            ("BaseEye", barrel, base),
            ("LidEye", piston, attachment),
        ):
            rod(name, bone, eye - pin, eye + pin, 0.013, "paint")

    def _skin(self):
        # Mesh vertices were authored in the closed vehicle frame; every rest joint
        # has identity orientation. glTF stores inverse bind matrices column-major.
        matrices = np.repeat(np.eye(4)[None, :, :], len(self.joints), axis=0)
        matrices[:, :3, 3] = -np.array([self.positions[b] for b in self.joints])
        inverse = _accessor(self.glb, matrices.transpose(0, 2, 1), "MAT4")
        self.glb.g.setdefault("skins", [])
        return self.glb.push(
            "skins",
            {
                "name": self.prefix + "_MechanicalRig",
                "joints": self.joints,
                "skeleton": self.root,
                "inverseBindMatrices": inverse,
            },
        )

    def _bind_meshes(self, skin):
        g = self.glb.g
        roots = g["scenes"][0]["nodes"]
        weights_cache, indices_cache = {}, {}
        for joint_index, joint in enumerate(self.joints):
            pending = [joint]
            while pending:
                parent = g["nodes"][pending.pop()]
                for index in list(parent.get("children", [])):
                    if index in self.positions:
                        continue
                    node = g["nodes"][index]
                    if any(
                        k in node
                        for k in ("matrix", "scale", "rotation", "translation")
                    ):
                        raise ValueError(
                            f"Author closure geometry in vehicle rest coordinates: {node['name']}"
                        )
                    if "mesh" not in node:
                        pending.append(index)
                        continue
                    # glTF ignores a skinned mesh's parent transform. Publish its
                    # actual geometry at scene root; hierarchy belongs to the bones.
                    parent["children"].remove(index)
                    roots.append(index)
                    node["skin"] = skin
                    for primitive in g["meshes"][node["mesh"]]["primitives"]:
                        attrs = primitive["attributes"]
                        count = g["accessors"][attrs["POSITION"]]["count"]
                        key = (joint_index, count)
                        if key not in indices_cache:
                            ids = np.zeros((count, 4), dtype=np.uint16)
                            ids[:, 0] = joint_index
                            indices_cache[key] = _accessor(
                                self.glb, ids, "VEC4", joints=True
                            )
                        if count not in weights_cache:
                            w = np.zeros((count, 4))
                            w[:, 0] = 1
                            weights_cache[count] = self.glb.acc(w, "VEC4")
                        attrs.update(
                            JOINTS_0=indices_cache[key], WEIGHTS_0=weights_cache[count]
                        )
                if not parent.get("children"):
                    parent.pop("children", None)

    def finish(self):
        """Bind visible meshes and export independently selectable open/close clips."""
        self._bind_meshes(self._skin())
        tracks = [(self.panel, "rotation", self.rotations.as_quat())]
        for strut in self.struts:
            arms = self._strut_arms(strut)
            lengths = np.linalg.norm(arms, axis=1)
            headings = arms / lengths[:, None]
            start = headings[0]
            # Shortest-arc rotations preserve cylinder roll, including struts
            # yawed away from the side plane. These anchors never turn through 180°.
            q = np.column_stack((np.cross(start, headings), 1 + headings @ start))
            q /= np.linalg.norm(q, axis=1)[:, None]
            tracks.extend(
                (
                    (strut.barrel, "rotation", q),
                    (strut.piston, "translation", lengths[:, None] * start),
                )
            )
        times = _accessor(self.glb, _TIMES, "SCALAR", time=True)
        self.glb.g.setdefault("animations", [])
        for action in ("Open", "Close"):
            samplers, channels = [], []
            for joint, path, values in tracks:
                samples = values if action == "Open" else values[::-1]
                kind = "VEC4" if path == "rotation" else "VEC3"
                output = _accessor(self.glb, samples, kind)
                channels.append(
                    {"sampler": len(samplers), "target": {"node": joint, "path": path}}
                )
                samplers.append(
                    {"input": times, "output": output, "interpolation": "LINEAR"}
                )
            self.glb.push(
                "animations",
                {
                    "name": f"{self.prefix}_{action}",
                    "channels": channels,
                    "samplers": samplers,
                },
            )
