"""Composition v1 files and their GLB preview contracts."""
from __future__ import annotations

import json
import struct
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from urllib.parse import urlsplit


def read_glb_json(path):
    with path.open("rb") as file:
        magic, version, length = struct.unpack("<4sII", file.read(12))
        if magic != b"glTF" or version != 2 or length != path.stat().st_size:
            raise ValueError(f"Invalid GLB v2 header or length: {path}")
        size, kind = struct.unpack("<I4s", file.read(8))
        if kind != b"JSON" or size > length - 20:
            raise ValueError(f"Invalid GLB JSON chunk: {path}")
        return json.loads(file.read(size))


def nonempty(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Expected nonempty {field}")
    return value


def local_file(base, reference, site_root, suffixes):
    ref = nonempty(reference, "resource path")
    url = urlsplit(ref)
    if (url.scheme or url.netloc or ref.startswith("/") or any(c in ref for c in "\\?#%")
            or ref != ref.strip() or any(ord(c) < 32 for c in ref)):
        raise ValueError(f"Expected relative local path: {ref!r}")
    path = (base / ref).resolve()
    if not path.is_relative_to(site_root):
        raise ValueError(f"Resource escapes site root: {ref}")
    if path.suffix.lower() not in suffixes or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing, empty or unsupported resource: {path}")
    return path


def entry(items, index, field):
    if type(index) is not int or not 0 <= index < len(items):
        raise ValueError(f"Invalid glTF {field} index: {index!r}")
    return items[index]


class Geometry:
    """Index renderable subtrees in the GLB's default scene once per file."""

    def __init__(self, path):
        data = read_glb_json(path)
        self.nodes = data.get("nodes", [])
        self.names = {}
        for index, node in enumerate(self.nodes):
            if name := node.get("name"):
                self.names.setdefault(name, []).append(index)
        self.renderable = set()
        meshes = data.get("meshes", [])
        accessors = data.get("accessors", [])
        parents = {}
        scene = entry(data.get("scenes", []), data.get("scene", 0), "scene")
        self.scene_roots = scene.get("nodes", [])
        pending = list(self.scene_roots)
        visited = set()
        while pending:
            index = pending.pop()
            node = entry(self.nodes, index, "node")
            if index in visited:
                continue
            visited.add(index)
            for child in node.get("children", []):
                parents.setdefault(child, []).append(index)
                pending.append(child)
            if "mesh" in node:
                mesh = entry(meshes, node["mesh"], "mesh")
                for primitive in mesh.get("primitives", []):
                    position = primitive.get("attributes", {}).get("POSITION")
                    if position is None:
                        continue
                    vertices = entry(accessors, position, "POSITION").get("count", 0)
                    count = vertices
                    if "indices" in primitive:
                        count = entry(accessors, primitive["indices"], "indices").get("count", 0)
                    minimum = entry((1, 2, 2, 2, 3, 3, 3), primitive.get("mode", 4), "primitive mode")
                    if vertices > 0 and count >= minimum:
                        self.renderable.add(index)
                        break
        pending = list(self.renderable)
        while pending:
            for parent in parents.get(pending.pop(), []):
                if parent not in self.renderable:
                    self.renderable.add(parent)
                    pending.append(parent)

    def check(self, preview):
        if "node" in preview:
            name = nonempty(preview["node"], "preview.node")
            matches = self.names.get(name, [])
            if len(matches) != 1:
                raise ValueError(f"Expected one glTF node named {name!r}, found {len(matches)}")
            roots = matches
        else:
            roots = self.scene_roots
        if not any(root in self.renderable for root in roots):
            raise ValueError(f"No geometry below preview {preview!r}")


def check_composition(reference, assets_dir, geometry_cache):
    site_root = assets_dir.parent
    path = local_file(assets_dir, reference, site_root, {".json"})
    graph = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(graph, dict) or type(graph.get("version")) is not int or graph["version"] != 1:
        raise ValueError(f"Unsupported composition version in {path}")
    root = nonempty(graph.get("root"), "root")
    nodes = graph.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("Expected nodes array")

    glbs, thumbnails = set(), set()
    children_by_id = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("Expected prototype object")
        key = nonempty(node.get("id"), "prototype ID")
        if key in children_by_id:
            raise ValueError(f"Duplicate prototype ID: {key}")
        nonempty(node.get("label"), f"{key}.label")
        slots = set()
        child_ids = children_by_id[key] = set()
        children = node.get("children", [])
        if not isinstance(children, list):
            raise ValueError(f"Expected {key}.children array")
        for child in children:
            if not isinstance(child, dict):
                raise ValueError(f"Expected child object under {key}")
            slot = nonempty(child.get("slot"), f"{key} instance slot")
            if slot in slots:
                raise ValueError(f"Duplicate instance slot under {key}: {slot}")
            slots.add(slot)
            nonempty(child.get("label"), f"{key}/{slot}.label")
            child_ids.add(nonempty(child.get("ref"), f"{key}/{slot}.ref"))

        if "preview" in node:
            preview = node["preview"]
            if not isinstance(preview, dict):
                raise ValueError(f"Expected {key}.preview object")
            file = local_file(path.parent, preview.get("file"), site_root, {".glb"})
            if file not in geometry_cache:
                geometry_cache[file] = Geometry(file)
            geometry_cache[file].check(preview)
            glbs.add(file)
        elif not children:
            raise ValueError(f"Leaf {key} requires a geometry preview")
        if "thumbnail" in node:
            thumbnails.add(local_file(path.parent, node["thumbnail"], site_root, {".png", ".jpg", ".jpeg", ".webp", ".avif"}))

    referenced = {root}.union(*children_by_id.values())
    unknown = referenced.difference(children_by_id)
    if unknown:
        raise ValueError(f"Unknown prototype references: {sorted(unknown)}")
    try:
        TopologicalSorter(children_by_id).prepare()
    except CycleError as error:
        raise ValueError(f"Composition cycle: {' → '.join(error.args[1])}") from error
    reachable = set()
    pending = [root]
    while pending:
        key = pending.pop()
        if key not in reachable:
            reachable.add(key)
            pending.extend(children_by_id[key])
    if unreachable := children_by_id.keys() - reachable:
        raise ValueError(f"Unreachable prototypes from {root}: {sorted(unreachable)}")
    return glbs, thumbnails
