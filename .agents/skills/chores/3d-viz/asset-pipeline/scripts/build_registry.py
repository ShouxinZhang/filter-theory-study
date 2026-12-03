#!/usr/bin/env python3
"""
build_registry.py — 单资产自治分片初始化与只读 registry.json (v3.0.0) 自动聚合器

用法:
  python3 build_registry.py --web-dir <dir> --bootstrap          # 从 assets/manifest.json 初始化 items/<cat>/<slug>/asset.json
  python3 build_registry.py --web-dir <dir> --sync               # (默认) 扫描 items/**/asset.json 聚合生成只读 assets/registry.json
  python3 build_registry.py --web-dir <dir> --bootstrap --sync   # 初始化并同步校验
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_ID = "viz3d.registry/3.0.0"
SCHEMA_VERSION = "3.0.0"
ASSET_SCHEMA_ID = "viz3d.asset/3.0.0"
EXTRA_META_KEYS = ("credits", "sourceUrl", "sourceRecipe", "buildingTour", "palaceTour", "taiheTour", "orbitalScene")


def atomic_write(target: Path, content: str) -> None:
    """Atomically write UTF-8 text via sibling temporary file + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp.{os.getpid()}"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, target)


def resolve_composition_file(raw_comp: str | None, web_root: Path) -> Path | None:
    """Resolve a composition manifest path declared in `entries.composition`."""
    if not raw_comp or not isinstance(raw_comp, str):
        return None
    if raw_comp.startswith("../"):
        candidate = (web_root / "assets" / raw_comp).resolve()
        return candidate if candidate.is_file() else None
    candidate = (web_root / raw_comp.lstrip("./")).resolve()
    if candidate.is_file():
        return candidate
    if not raw_comp.startswith("./"):
        fallback = (web_root / "assets" / raw_comp).resolve()
        if fallback.is_file():
            return fallback
    return None


def resolve_root_thumbnail(comp_file: Path, comp_data: dict[str, Any], web_root: Path) -> str | None:
    """Extract and validate root node thumbnail from a composition manifest."""
    nodes = comp_data.get("nodes")
    if not isinstance(nodes, list):
        return None
    root_id = comp_data.get("root")
    root_node = next((n for n in nodes if isinstance(n, dict) and n.get("id") == root_id), None)
    if not root_node:
        return None
    raw_thumb = root_node.get("thumbnail")
    if not raw_thumb or not isinstance(raw_thumb, str):
        return None
    if raw_thumb.startswith(("http://", "https://", "data:")):
        return raw_thumb
    resolved = (comp_file.parent / raw_thumb).resolve()
    if not resolved.is_file():
        return None
    try:
        return "./" + resolved.relative_to(web_root.resolve()).as_posix()
    except ValueError:
        return None


def compute_composition_relations(assets_out: list[dict[str, Any]], web_root: Path) -> tuple[int, int]:
    """
    Scan all assets' `entries.composition` manifests and populate bidirectional indices:
      - `dependsOn`: [{ id, count }] (cross-asset external dependencies in registry, id != self)
      - `usedBy`: [{ id, title, category, count, thumbnail? }] (reverse references from parent assets)
      - `compositionMeta`: { role: 'assembly'|'atomic_part'|'standalone', dependsOnCount, usedByCount }
    Returns (depends_on_non_empty_count, used_by_non_empty_count).
    """
    reg_by_id: dict[str, dict[str, Any]] = {a["id"]: a for a in assets_out}
    dep_counts: dict[str, Counter[str]] = defaultdict(Counter)
    used_by_counts: dict[str, Counter[str]] = defaultdict(Counter)
    asset_thumbs: dict[str, str] = {}

    for record in assets_out:
        aid = record["id"]
        raw_comp = (record.get("entries") or {}).get("composition") or record.get("composition")
        comp_file = resolve_composition_file(raw_comp, web_root)
        if not comp_file:
            continue
        try:
            comp_data = json.loads(comp_file.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"[WARN] Failed to parse composition for {aid} ({comp_file}): {exc}", file=sys.stderr)
            continue

        thumb = resolve_root_thumbnail(comp_file, comp_data, web_root)
        if thumb:
            asset_thumbs[aid] = thumb

        nodes = comp_data.get("nodes")
        if not isinstance(nodes, list):
            continue
        node_map = {n["id"]: n for n in nodes if isinstance(n, dict) and isinstance(n.get("id"), str)}
        root_id = comp_data.get("root")

        local_counts: Counter[str] = Counter()

        def visit(node_id: str, mult: int, stack: tuple[str, ...]) -> None:
            if node_id in stack:
                return
            node = node_map.get(node_id)
            if not node:
                return
            children = node.get("children")
            if not isinstance(children, list):
                return
            next_stack = stack + (node_id,)
            for edge in children:
                if not isinstance(edge, dict):
                    continue
                ref = edge.get("ref")
                if not isinstance(ref, str) or not ref:
                    continue
                raw_qty = edge.get("count", 1)
                qty = raw_qty if isinstance(raw_qty, int) and raw_qty > 0 else 1
                edge_mult = mult * qty
                if ref in reg_by_id and ref != aid:
                    local_counts[ref] += edge_mult
                if ref in node_map:
                    visit(ref, edge_mult, next_stack)

        if isinstance(root_id, str) and root_id in node_map:
            visit(root_id, 1, ())
        else:
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                for edge in node.get("children") or []:
                    if not isinstance(edge, dict):
                        continue
                    ref = edge.get("ref")
                    if isinstance(ref, str) and ref in reg_by_id and ref != aid:
                        raw_qty = edge.get("count", 1)
                        qty = raw_qty if isinstance(raw_qty, int) and raw_qty > 0 else 1
                        local_counts[ref] += qty

        for target_id, cnt in local_counts.items():
            dep_counts[aid][target_id] += cnt
            used_by_counts[target_id][aid] += cnt

    dep_non_empty = 0
    used_non_empty = 0

    for record in assets_out:
        aid = record["id"]
        has_comp = bool((record.get("entries") or {}).get("composition"))

        deps = [
            {"id": dep_id, "count": cnt}
            for dep_id, cnt in sorted(dep_counts.get(aid, {}).items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        used_list: list[dict[str, Any]] = []
        for parent_id, cnt in sorted(used_by_counts.get(aid, {}).items(), key=lambda kv: (-kv[1], kv[0])):
            parent = reg_by_id.get(parent_id)
            if not parent:
                continue
            item: dict[str, Any] = {
                "id": parent_id,
                "title": parent.get("name", parent_id),
                "category": parent.get("category", "uncategorized"),
                "count": cnt,
            }
            if parent_id in asset_thumbs:
                item["thumbnail"] = asset_thumbs[parent_id]
            used_list.append(item)

        if deps:
            dep_non_empty += 1
        if used_list:
            used_non_empty += 1

        if has_comp:
            role = "assembly"
        elif used_list:
            role = "atomic_part"
        else:
            role = "standalone"

        record["compositionMeta"] = {
            "role": role,
            "dependsOnCount": len(deps),
            "usedByCount": len(used_list),
        }
        record["dependsOn"] = deps
        record["usedBy"] = used_list

    return dep_non_empty, used_non_empty


def derive_shard_rel(asset: dict[str, Any], used: set[tuple[str, str]]) -> tuple[str, str]:
    """Derive deterministic `<category>/<slug>` directory pair without collisions."""
    category = str(asset.get("category") or "uncategorized").strip()
    aid = str(asset.get("id") or "unnamed").strip()
    rest = aid[len(category) + 1 :] if aid.startswith(category + ".") else aid
    last_seg = rest.split(".")[-1]
    slug = last_seg if (category, last_seg) not in used else rest.replace(".", "__")
    used.add((category, slug))
    return category, slug


def to_web_rel(path: Path, web_root: Path) -> str:
    return "./" + path.resolve().relative_to(web_root.resolve()).as_posix()


def resolve_manifest_composition(raw_comp: str | None, web_root: Path) -> str | None:
    if not raw_comp:
        return None
    if raw_comp.startswith("./"):
        return raw_comp
    resolved = (web_root / "assets" / raw_comp).resolve()
    try:
        return "./" + resolved.relative_to(web_root.resolve()).as_posix()
    except ValueError:
        return raw_comp


def probe_shard_entries(
    shard_dir: Path,
    web_root: Path,
    fallback_composition: str | None = None,
) -> dict[str, str | None]:
    showcase = shard_dir / "showcase.js"
    playtest = shard_dir / "playtest.js"
    local_comp = shard_dir / "composition.json"
    return {
        "showcase": to_web_rel(showcase, web_root) if showcase.is_file() else None,
        "playtest": to_web_rel(playtest, web_root) if playtest.is_file() else None,
        "composition": to_web_rel(local_comp, web_root) if local_comp.is_file() else fallback_composition,
    }


def build_shard_payload(asset: dict[str, Any], shard_dir: Path, web_root: Path) -> dict[str, Any]:
    """Convert one legacy manifest asset record into a self-contained v3 shard asset.json."""
    rel_path = asset.get("path") or ""
    glb_url = asset.get("url") or (f"./assets/{rel_path}" if rel_path else "")
    fallback_comp = resolve_manifest_composition(asset.get("composition"), web_root)
    entries = probe_shard_entries(shard_dir, web_root, fallback_comp)

    stats: dict[str, Any] = {
        "bytes": asset.get("bytes", 0),
        "meshes": asset.get("meshes", 0),
        "triangles": asset.get("triangles", 0),
    }
    if "bboxMeters" in asset:
        stats["bboxMeters"] = asset["bboxMeters"]

    shard: dict[str, Any] = {
        "schema": ASSET_SCHEMA_ID,
        "id": asset["id"],
        "name": asset.get("name", asset["id"]),
        "category": asset.get("category", "uncategorized"),
        "subcategory": asset.get("subcategory"),
        "glb": glb_url,
        "path": rel_path,
        "description": asset.get("description", ""),
        "tags": asset.get("tags", []),
        "requiredNodes": asset.get("requiredNodes", []),
        "animations": asset.get("animations", []),
        "render": asset.get("presentation"),
        "entries": entries,
        "capabilities": asset.get("capabilities"),
        "stats": stats,
        "pipeline": asset.get("pipeline"),
        "showcase": asset.get("showcase"),
    }

    for extra_key in EXTRA_META_KEYS:
        if extra_key in asset:
            shard[extra_key] = asset[extra_key]
    if "composition" in asset:
        shard["legacyComposition"] = asset["composition"]

    return shard


def cmd_bootstrap(web_root: Path, force: bool = False) -> int:
    manifest_path = web_root / "assets" / "manifest.json"
    items_dir = web_root / "items"
    categories_path = items_dir / "_categories.json"

    if not manifest_path.is_file():
        print(f"[ERROR] Missing legacy manifest: {manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_assets = manifest.get("assets", {})
    if isinstance(raw_assets, dict):
        asset_list = [dict(v, id=v.get("id", k)) for k, v in raw_assets.items()]
    else:
        asset_list = list(raw_assets)

    items_dir.mkdir(parents=True, exist_ok=True)
    categories = manifest.get("categories", [])
    categories_path.write_text(
        json.dumps(categories, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    used: set[tuple[str, str]] = set()
    created = 0
    skipped = 0
    for asset in asset_list:
        cat, slug = derive_shard_rel(asset, used)
        shard_dir = items_dir / cat / slug
        shard_dir.mkdir(parents=True, exist_ok=True)
        shard_file = shard_dir / "asset.json"
        if shard_file.exists() and not force:
            skipped += 1
            continue
        payload = build_shard_payload(asset, shard_dir, web_root)
        shard_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        created += 1

    print(
        f"[bootstrap] Shards ready under {items_dir}: created={created}, skipped={skipped}, total={len(asset_list)}"
    )
    return 0


def load_categories(web_root: Path) -> list[dict[str, Any]]:
    categories_path = web_root / "items" / "_categories.json"
    manifest_path = web_root / "assets" / "manifest.json"
    if categories_path.is_file():
        return json.loads(categories_path.read_text(encoding="utf-8"))
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8")).get("categories", [])
    return []


def load_importmap(web_root: Path) -> dict[str, Any]:
    importmap_path = web_root / "kits" / "importmap.json"
    if importmap_path.is_file():
        return json.loads(importmap_path.read_text(encoding="utf-8"))
    return {"imports": {}}


def cmd_sync(web_root: Path, verify: bool = True) -> int:
    manifest_path = web_root / "assets" / "manifest.json"
    registry_path = web_root / "assets" / "registry.json"
    items_dir = web_root / "items"

    if not items_dir.is_dir():
        print(f"[ERROR] Missing items directory: {items_dir}. Run --bootstrap first.", file=sys.stderr)
        return 1

    categories = load_categories(web_root)
    cat_order = {c["id"]: idx for idx, c in enumerate(categories) if isinstance(c, dict) and "id" in c}
    importmap = load_importmap(web_root)

    manifest_order: dict[str, int] = {}
    manifest_assets: dict[str, dict[str, Any]] = {}
    if manifest_path.is_file():
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        raw = m.get("assets", {})
        if isinstance(raw, dict):
            for idx, (aid, item) in enumerate(raw.items()):
                manifest_assets[aid] = item
                manifest_order[aid] = idx
        elif isinstance(raw, list):
            for idx, item in enumerate(raw):
                if isinstance(item, dict) and "id" in item:
                    manifest_assets[item["id"]] = item
                    manifest_order[item["id"]] = idx

    shard_files = sorted(items_dir.glob("*/*/asset.json"))
    if not shard_files:
        print(f"[ERROR] No asset.json shards found under {items_dir}", file=sys.stderr)
        return 1

    assets_out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for sf in shard_files:
        shard_dir = sf.parent
        data = json.loads(sf.read_text(encoding="utf-8"))
        aid = data.get("id")
        if not aid:
            print(f"[ERROR] Missing 'id' in {sf}", file=sys.stderr)
            return 1
        if aid in seen_ids:
            print(f"[ERROR] Duplicate asset id '{aid}' in {sf}", file=sys.stderr)
            return 1
        seen_ids.add(aid)

        existing_entries = data.get("entries") or {}
        fallback_comp = existing_entries.get("composition") or resolve_manifest_composition(
            data.get("legacyComposition"), web_root
        )
        entries = probe_shard_entries(shard_dir, web_root, fallback_comp)

        if existing_entries != entries:
            data["entries"] = entries
            sf.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        stats = data.get("stats") or {}
        glb_val = data.get("glb") or (f"./assets/{data['path']}" if data.get("path") else "")
        record: dict[str, Any] = {
            "id": aid,
            "name": data.get("name", aid),
            "category": data.get("category", shard_dir.parent.name),
            "subcategory": data.get("subcategory"),
            "shard": to_web_rel(shard_dir, web_root),
            "glb": glb_val,
            "url": glb_val,
            "path": data.get("path", ""),
            "description": data.get("description", ""),
            "tags": data.get("tags", []),
            "requiredNodes": data.get("requiredNodes", []),
            "animations": data.get("animations", []),
            "render": data.get("render"),
            "presentation": data.get("render"),
            "entries": entries,
            "capabilities": data.get("capabilities"),
            "stats": stats,
            "bytes": stats.get("bytes", 0),
            "meshes": stats.get("meshes", 0),
            "triangles": stats.get("triangles", 0),
            "pipeline": data.get("pipeline"),
            "showcase": data.get("showcase"),
        }
        if "bboxMeters" in stats:
            record["bboxMeters"] = stats["bboxMeters"]
        if entries.get("composition"):
            record["composition"] = entries["composition"]
        for extra_key in EXTRA_META_KEYS:
            if extra_key in data:
                record[extra_key] = data[extra_key]

        assets_out.append(record)

    assets_out.sort(
        key=lambda a: (
            manifest_order.get(a["id"], 10_000),
            cat_order.get(a["category"], 999),
            a["id"],
        )
    )

    dep_non_empty, used_non_empty = compute_composition_relations(assets_out, web_root)

    registry = {
        "schema": SCHEMA_ID,
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "readOnly": True,
        "generator": "asset-pipeline/scripts/build_registry.py",
        "totalAssets": len(assets_out),
        "categories": categories,
        "importmap": importmap,
        "assets": assets_out,
    }

    serialized = json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
    atomic_write(registry_path, serialized)

    print(
        f"[sync] Wrote {registry_path} (schema={SCHEMA_ID}, totalAssets={len(assets_out)}, "
        f"dependsOn={dep_non_empty}, usedBy={used_non_empty})"
    )

    if verify and manifest_assets:
        reg_by_id = {a["id"]: a for a in assets_out}
        m_ids = set(manifest_assets.keys())
        r_ids = set(reg_by_id.keys())
        missing = sorted(m_ids - r_ids)
        extra = sorted(r_ids - m_ids)
        mismatches: list[str] = []
        for aid in sorted(m_ids & r_ids):
            ma = manifest_assets[aid]
            ra = reg_by_id[aid]
            for fld in ("name", "category", "path"):
                if ma.get(fld) is not None and ma.get(fld) != ra.get(fld):
                    mismatches.append(f"{aid}.{fld}: manifest={ma.get(fld)!r} vs registry={ra.get(fld)!r}")
            expected_url = ma.get("url") or (f"./assets/{ma['path']}" if ma.get("path") else "")
            if expected_url and expected_url != ra.get("glb"):
                mismatches.append(f"{aid}.glb: manifest={expected_url!r} vs registry={ra.get('glb')!r}")
            if ma.get("capabilities") != ra.get("capabilities"):
                mismatches.append(f"{aid}.capabilities mismatch")
            if "sourceRecipe" in ma and ma["sourceRecipe"] != ra.get("sourceRecipe"):
                mismatches.append(f"{aid}.sourceRecipe mismatch")
        if missing or extra or mismatches:
            print(f"[VERIFY FAIL] missing={missing} extra={extra} mismatches={mismatches[:10]}", file=sys.stderr)
            return 2
        print(f"[verify] 100% consistent with legacy assets/manifest.json ({len(m_ids)} assets verified)")

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap and sync viz3d single-asset shards (items/<cat>/<slug>/) to assets/registry.json (v3.0.0)"
    )
    parser.add_argument(
        "--web-dir",
        default=".",
        help="目标 Web 根目录（包含 assets/、items/、kits/；默认当前目录）",
    )
    parser.add_argument(
        "--bootstrap",
        action="store_true",
        help="从 assets/manifest.json 初始化 items/<category>/<slug>/asset.json",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="扫描 items/*/*/asset.json 并聚合生成只读 assets/registry.json（未指定标志时默认执行）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="--bootstrap 时覆盖已存在的 asset.json",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="跳过与旧版 assets/manifest.json 的一致性比对",
    )
    args = parser.parse_args(argv)

    web_root = Path(args.web_dir).expanduser().resolve()
    if not web_root.is_dir():
        print(f"[ERROR] --web-dir does not exist or is not a directory: {web_root}", file=sys.stderr)
        return 1

    do_bootstrap = args.bootstrap
    do_sync = args.sync or not args.bootstrap

    if do_bootstrap:
        rc = cmd_bootstrap(web_root, force=args.force)
        if rc != 0:
            return rc
    if do_sync:
        rc = cmd_sync(web_root, verify=not args.no_verify)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
