"""查询建模源码登记及声明的依赖；只读取文件，不执行配方中的程序。"""
import argparse
import hashlib
import json
import re
import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path, PurePosixPath, PureWindowsPath


def text(value):
    return isinstance(value, str) and bool(value.strip())


def string_list(value):
    return isinstance(value, list) and all(text(item) for item in value)


def check_id(value):
    if not text(value) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value):
        raise ValueError(f"无效标识符 {value!r}")


def local_path(root, relative, *, must_exist=True):
    """同时阻止绝对路径、父目录跳转以及通过符号链接逃离根目录。"""
    if not text(relative):
        raise ValueError(f"缺少相对路径 {relative!r}")
    parts = PurePosixPath(relative)
    if PureWindowsPath(relative).anchor or "\\" in relative or ".." in parts.parts or not parts.parts:
        raise ValueError(f"需要根目录内的相对路径 {relative!r}")
    result = (root / relative).resolve()
    if not result.is_relative_to(root):
        raise ValueError(f"路径越出根目录 {relative!r}")
    if must_exist and not result.is_file():
        raise ValueError(f"找不到文件 {result}")
    return result


def read_object(path):
    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError(f"重复字段 {key}")
            data[key] = value
        return data

    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        if not isinstance(data, dict):
            raise ValueError("需要 JSON 对象")
        return data
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


class SourceRegistry:
    def __init__(self, root):
        self.root = root.resolve()
        index = read_object(local_path(self.root, "modeling/registry.json"))
        if index.get("schema") != "viz3d.sources/1":
            raise ValueError("不支持的源码登记表 schema")
        self.modules = index.get("modules")
        self.paths = index.get("recipes")
        if not isinstance(self.modules, dict) or not isinstance(self.paths, dict):
            raise ValueError("modules 和 recipes 必须是对象")
        graph = {}
        for key, module in self.modules.items():
            check_id(key)
            if not isinstance(module, dict) or not text(module.get("role")):
                raise ValueError(f"{key}: 缺少模块角色 role")
            local_path(self.root, module.get("path"))
            graph[key] = self.references(module.get("dependsOn"), key)
        try:
            self.order = tuple(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            raise ValueError(f"模块依赖循环 {' -> '.join(exc.args[1])}") from exc
        self.recipes = {}
        for asset_id, path in self.paths.items():
            check_id(asset_id)
            recipe = read_object(local_path(self.root, path))
            self.validate_recipe(asset_id, recipe)
            self.recipes[asset_id] = recipe

    def references(self, value, owner):
        if not string_list(value) or len(value) != len(set(value)):
            raise ValueError(f"{owner}: 模块依赖应为不重复的标识符数组")
        for module in value:
            if module not in self.modules:
                raise ValueError(f"{owner}: 未登记的模块 {module}")
        return value

    def validate_recipe(self, asset_id, recipe):
        if recipe.get("assetId") != asset_id:
            raise ValueError(f"{asset_id}: 配方的 assetId 不匹配")
        roots = self.references(recipe.get("modules"), asset_id)
        entry = local_path(self.root, recipe.get("entrypoint"))
        if not any(entry == local_path(self.root, self.modules[key]["path"]) for key in roots):
            raise ValueError(f"{asset_id}: 入口文件不在直接列出的模块中")
        if not string_list(recipe.get("argv")) or not recipe["argv"]:
            raise ValueError(f"{asset_id}: argv 必须是非空参数数组")
        for field in ("release", "units"):
            if not text(recipe.get(field)):
                raise ValueError(f"{asset_id}: 缺少 {field}")
        for field in ("environment", "parameters"):
            if not isinstance(recipe.get(field), dict):
                raise ValueError(f"{asset_id}: {field} 必须是对象")
        output = recipe.get("output")
        if not isinstance(output, dict) or not re.fullmatch("[0-9a-f]{64}", str(output.get("sha256"))):
            raise ValueError(f"{asset_id}: 缺少有效的 output.sha256")
        local_path(self.root, output.get("file"), must_exist=False)

    def dependencies(self, asset_id):
        # 遍历配方的可达子图，然后使用统一拓扑序，保证被依赖者排在调用者前。
        reachable = set()
        pending = list(self.recipes[asset_id]["modules"])
        while pending:
            key = pending.pop()
            if key not in reachable:
                reachable.add(key)
                pending.extend(self.modules[key]["dependsOn"])
        return [key for key in self.order if key in reachable]

    def lookup(self, asset_id):
        if asset_id not in self.recipes:
            return {"assetId": asset_id, "registered": False}
        return {
            "assetId": asset_id, "registered": True, "recipePath": self.paths[asset_id],
            "recipe": self.recipes[asset_id],
            "modules": [dict(self.modules[key], id=key) for key in self.dependencies(asset_id)],
        }

    def consumers(self, key):
        if key not in self.modules:
            raise ValueError(f"未登记的模块 {key}")
        return {"moduleId": key, "assets": sorted(asset for asset in self.recipes if key in self.dependencies(asset))}

    def verify(self, asset_id, output_dir):
        if asset_id not in self.recipes:
            raise ValueError(f"{asset_id}: 该资产尚未登记生成配方")
        output = self.recipes[asset_id]["output"]
        path = local_path(output_dir.resolve(), output["file"])
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual != output["sha256"]:
            raise ValueError(f"{asset_id}: SHA-256 不匹配，预期 {output['sha256']}，实际 {actual}")
        return {"assetId": asset_id, "file": str(path), "sha256": actual, "digestMatches": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="仓库根目录（默认取脚本所属仓库）")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("check", help="检查所有登记和模块依赖")
    commands.add_parser("asset", help="按图鉴资产 ID 查询配方和源码").add_argument("asset_id")
    commands.add_parser("consumers", help="查询直接和间接使用指定模块的资产").add_argument("module_id")
    verify = commands.add_parser("verify", help="按配方核对输出目录中的文件哈希")
    verify.add_argument("asset_id")
    verify.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    root = args.root or next((p for p in Path(__file__).resolve().parents if (p / ".git").exists()), Path.cwd())
    registry = SourceRegistry(root)
    if args.action == "check":
        result = {"modules": len(registry.modules), "recipes": len(registry.recipes), "valid": True}
    elif args.action == "asset":
        result = registry.lookup(args.asset_id)
    elif args.action == "consumers":
        result = registry.consumers(args.module_id)
    else:
        result = registry.verify(args.asset_id, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
