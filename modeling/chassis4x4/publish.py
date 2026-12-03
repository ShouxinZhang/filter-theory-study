"""在已有图鉴中发布四驱滚动底盘及可独立预览的前后桥和车架。"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile

from .publication_catalog import (
    ASSEMBLY,
    MEDIA,
    PRODUCTS,
    SUBCATEGORY,
    WHEEL,
    WHEEL_SLOTS,
)

MANIFEST = Path("assets/manifest.json")
REGISTRY = Path("assets/registry.json")
CATEGORIES = Path("items/_categories.json")
GRAPH = MEDIA / "composition.json"


def slug(key):
    return key.split(".", 1)[1]


def shard_file(key):
    return Path("items/vehicles") / slug(key) / "asset.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def link_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    os.link(source, target)


def visible_triangles(gltf):
    """计算默认场景中实际可见实例的三角面数，包含共用网格的四个车轮。"""
    total = 0
    pending = list(gltf["scenes"][gltf.get("scene", 0)]["nodes"])
    while pending:
        node = gltf["nodes"][pending.pop()]
        pending.extend(node.get("children", []))
        if "mesh" in node:
            for primitive in gltf["meshes"][node["mesh"]]["primitives"]:
                if primitive.get("mode", 4) != 4:
                    raise ValueError("底盘发布物要求使用三角面")
                acc = primitive.get("indices", primitive["attributes"]["POSITION"])
                total += gltf["accessors"][acc]["count"] // 3
    if total == 0:
        raise ValueError("成品缺少渲染几何")
    return total


def stage(root, tmp, wheel, pipeline, composition, sources):
    """在私有目录核验全部文件，并调用图鉴原生聚合器产生新记录。"""
    entries = {}
    nodes = []
    outputs = [GRAPH]
    for key in (*PRODUCTS, WHEEL):
        shard = shard_file(key)
        if key == WHEEL:
            entry = wheel
            geom = Path("assets") / wheel["path"]
        else:
            geom = MEDIA / f"{slug(key)}.glb"
            checked = sources.verify(key, root / MEDIA)
            if Path(checked["file"]) != root / geom:
                raise ValueError(f"{key} 源码配方的成品文件与图鉴不符")
            gltf = composition.read_glb_json(root / geom)
            title, description = PRODUCTS[key]
            entry = dict(
                id=key,
                name=title,
                category="vehicles",
                subcategory=SUBCATEGORY,
                path=geom.relative_to("assets").as_posix(),
                url=f"./{geom}?rev={checked['sha256'][:12]}",
                description=description,
                tags=["越野车", "底盘"],
                sourceRecipe=sources.paths[key],
                bytes=(root / geom).stat().st_size,
                meshes=len(gltf["meshes"]),
                triangles=visible_triangles(gltf),
                presentation={
                    "camera": {"azimuth": 44, "elevation": 22, "distanceFactor": 1.05}
                },
            )
            if key == ASSEMBLY:
                entry["composition"] = GRAPH.relative_to("assets").as_posix()
                entry["capabilities"] = {
                    "playtest": True,
                    "recommendedWorlds": ["empty-lab-stage"],
                }
                entry["defaultWorld"] = "empty-lab-stage"
                actor = shard.with_name("playtest.js")
                link_file(root / actor, tmp / actor)
        link_file(root / geom, tmp / geom)
        node = {
            "id": key,
            "label": entry["name"],
            "preview": {"file": os.path.relpath(geom, MEDIA)},
        }
        portrait = Path("renders/vehicles") / f"{slug(key)}.png"
        if (root / portrait).is_file():
            link_file(root / portrait, tmp / portrait)
            node["thumbnail"] = os.path.relpath(portrait, MEDIA)
            if key != WHEEL:
                entry["showcase"] = portrait.as_posix()
        nodes.append(node)
        entries[key] = entry
        dump(
            tmp / shard, pipeline.build_shard_payload(entry, (tmp / shard).parent, tmp)
        )
        if key != WHEEL:
            outputs.append(shard)
    nodes[0]["children"] = [
        {"slot": slug(key), "ref": key, "label": PRODUCTS[key][0]}
        for key in PRODUCTS
        if key != ASSEMBLY
    ] + [
        {"slot": slot, "ref": WHEEL, "label": label}
        for slot, label in WHEEL_SLOTS.items()
    ]
    dump(tmp / GRAPH, {"version": 1, "root": ASSEMBLY, "nodes": nodes})
    composition.check_composition(entries[ASSEMBLY]["composition"], tmp / "assets", {})
    dump(tmp / MANIFEST, {"assets": entries, "categories": []})
    if pipeline.cmd_sync(tmp):
        raise ValueError("底盘分片与清单不一致")
    return entries, {row["id"]: row for row in read(tmp / REGISTRY)["assets"]}, outputs


def add_category(categories):
    subs = next(cat for cat in categories if cat["id"] == "vehicles")["subcategories"]
    if SUBCATEGORY not in subs:
        subs.append(SUBCATEGORY)


def merge(root, tmp, manifest, registry, entries, records):
    """仅替换本次发布的资产以及既有车轮的底盘反向引用。"""
    by_id = {row["id"]: row for row in registry["assets"]}
    if len(by_id) != len(registry["assets"]):
        raise ValueError("图鉴总表中存在重复资产 ID")
    before = json.dumps(registry, sort_keys=True)
    for key in (*PRODUCTS, WHEEL):
        original = by_id.get(key, {})
        parents = [p for p in original.get("usedBy", []) if p["id"] not in PRODUCTS]
        incoming = records[key]["usedBy"]
        if key != WHEEL:
            by_id[key] = records[key]
            manifest["assets"][key] = entries[key]
        record = by_id[key]
        record["usedBy"] = sorted(
            parents + incoming, key=lambda p: (-p["count"], p["id"])
        )
        record["compositionMeta"]["usedByCount"] = len(record["usedBy"])
        if record["usedBy"] and record["compositionMeta"]["role"] == "standalone":
            record["compositionMeta"]["role"] = "atomic_part"
    registry["assets"] = list(by_id.values())
    for doc in (manifest, registry):
        add_category(doc["categories"])
        doc["totalAssets"] = len(doc["assets"])
    if before != json.dumps(registry, sort_keys=True):
        registry["generatedAt"] = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    dump(tmp / MANIFEST, manifest)
    dump(tmp / REGISTRY, registry)
    outputs = [MANIFEST, REGISTRY]
    if (root / CATEGORIES).exists():
        categories = read(root / CATEGORIES)
        add_category(categories)
        dump(tmp / CATEGORIES, categories)
        outputs.insert(0, CATEGORIES)
    return outputs


@contextmanager
def gallery_lock(root):
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def run(root, publish):
    repo = next(
        p
        for p in Path(__file__).resolve().parents
        if (p / "modeling/registry.json").is_file()
    )
    sys.path.insert(
        0, str(repo / ".agents/skills/chores/3d-viz/asset-pipeline/scripts")
    )
    import build_registry
    import composition
    from source_recipes import SourceRegistry

    with (
        gallery_lock(root),
        tempfile.TemporaryDirectory(dir=root, prefix=".chassis-stage-") as work,
    ):
        tmp = Path(work)
        paths = [
            GRAPH,
            MANIFEST,
            REGISTRY,
            CATEGORIES,
            *(shard_file(key) for key in PRODUCTS),
        ]
        originals = {
            p: (root / p).read_bytes() if (root / p).exists() else None for p in paths
        }
        manifest, registry = (json.loads(originals[p]) for p in (MANIFEST, REGISTRY))
        if WHEEL not in manifest["assets"] or not any(
            row["id"] == WHEEL for row in registry["assets"]
        ):
            raise ValueError("请先登记轮胎与钢轮辋组成的车轮总成")
        entries, records, payloads = stage(
            root,
            tmp,
            manifest["assets"][WHEEL],
            build_registry,
            composition,
            SourceRegistry(repo),
        )
        indexes = merge(root, tmp, manifest, registry, entries, records)
        changed = [
            p for p in payloads + indexes if originals[p] != (tmp / p).read_bytes()
        ]
        if publish:
            for p in paths:
                current = (root / p).read_bytes() if (root / p).exists() else None
                if current != originals[p]:
                    raise RuntimeError(f"发布过程中 {p} 被修改，请重试")
            for p in changed:
                (root / p).parent.mkdir(parents=True, exist_ok=True)
                os.replace(tmp / p, root / p)
        print(
            f"{'已发布' if publish else '预检通过'}，{'更新' if publish else '待更新'} {len(changed)} 个文件"
        )
        return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--publish", action="store_true", help="写入图鉴，默认只预检")
    args = parser.parse_args()
    run(args.root.resolve(), args.publish)
