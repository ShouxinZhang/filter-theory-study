#!/usr/bin/env python3
"""
split_atomic_glbs.py — 无损将 14 份合包 GLB 拆分为 39 份单物种/单道具原子 GLB，
并自动计算精确三角面数、包围盒尺寸 (W x H x D, minY) 与节点契约，生成 manifest.json v2.0.0。

运行方式:
  /home/wudizhe001/.local/opt/blender-5.3.0-linux-x64/blender --background --python pipeline/split_atomic_glbs.py
"""
from __future__ import annotations

import json
import math
import os
import shutil
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector

TASK_ROOT = Path("/home/wudizhe001/Documents/GitHub/filter-theory-study/.agents/.tmp/task/2026-11-22_2026-11-28/2026-11-22_11-11_heavy-uav-urban-flight-sim")
ASSETS_DIR = TASK_ROOT / "outputs" / "web" / "assets"
MANIFEST_PATH = ASSETS_DIR / "manifest.json"

# 39 份单物种 / 单道具原子资产定义表
# (asset_id, name_zh, category, subcategory, target_rel_path, source_bundle_rel, root_node_names, tags, pipeline_rel, showcase_rel, desc)
ATOMIC_SPECS = [
    # 1. Vehicles (1)
    (
        "vehicles.heavy_uav_h8", "重型共轴八旋翼 H-8", "vehicles", "uav",
        "vehicles/heavy_uav_h8.glb", "vehicles/heavy_uav_h8.glb", None,
        ["uav", "drone", "coaxial-8", "turret", "hero"],
        None, None, "重型共轴八旋翼 H-8 机体、光电吊舱与云台机枪总成"
    ),
    # 2. Campus Trees (4)
    (
        "campus.trees.banyan", "岭南大榕树", "campus", "trees",
        "campus/trees/banyan.glb", "campus/utsz_trees.glb",
        ["UT_Tree_Banyan_Trunk", "UT_Tree_Banyan_Foliage"],
        ["tree", "campus", "lingnan", "foliage"],
        "pipeline/campus/trees/banyan.py", "outputs/renders/campus/utsz_trees_showcase.png",
        "深圳大学城标志性宽冠大榕树（独立树干与树冠网格）"
    ),
    (
        "campus.trees.flame", "凤凰木", "campus", "trees",
        "campus/trees/flame.glb", "campus/utsz_trees.glb",
        ["UT_Tree_Flame_Trunk", "UT_Tree_Flame_Foliage"],
        ["tree", "campus", "flowering", "foliage"],
        "pipeline/campus/trees/flame.py", "outputs/renders/campus/utsz_trees_showcase.png",
        "盛花期橙红冠幅凤凰木（独立树干与花冠网格）"
    ),
    (
        "campus.trees.royal_palm", "大王椰子树", "campus", "trees",
        "campus/trees/royal_palm.glb", "campus/utsz_trees.glb",
        ["UT_Tree_RoyalPalm_Trunk", "UT_Tree_RoyalPalm_Foliage"],
        ["tree", "campus", "palm", "avenue"],
        "pipeline/campus/trees/royal_palm.py", "outputs/renders/campus/utsz_trees_showcase.png",
        "笔直环纹树干大王椰行道树（独立树干与羽状叶冠）"
    ),
    (
        "campus.trees.shrub", "校园观赏灌木", "campus", "trees",
        "campus/trees/shrub.glb", "campus/utsz_trees.glb",
        ["UT_Tree_Shrub_Foliage"],
        ["shrub", "campus", "hedge", "foliage"],
        "pipeline/campus/trees/shrub.py", "outputs/renders/campus/utsz_trees_showcase.png",
        "低矮修剪灌木球与林缘灌丛"
    ),
    # 3. Campus Lawn (3)
    (
        "campus.lawn.grass_cluster", "3D 动态草簇", "campus", "lawn",
        "campus/lawn/grass_cluster.glb", "campus/utsz_lawn_tufts.glb",
        ["UT_Lawn_GrassCluster"],
        ["grass", "lawn", "downwash", "campus"],
        "pipeline/campus/lawn/grass_cluster.py", "outputs/renders/campus/utsz_lawn_showcase.png",
        "支持 H-8 旋翼下洗实时弯曲的 3D 细草簇"
    ),
    (
        "campus.lawn.clover_patch", "三叶草斑块", "campus", "lawn",
        "campus/lawn/clover_patch.glb", "campus/utsz_lawn_tufts.glb",
        ["UT_Lawn_CloverPatch"],
        ["clover", "lawn", "groundcover"],
        "pipeline/campus/lawn/clover_patch.py", "outputs/renders/campus/utsz_lawn_showcase.png",
        "草坪浅层三叶草与野花贴地斑块"
    ),
    (
        "campus.lawn.stepping_stone", "草坪花岗岩汀步石", "campus", "lawn",
        "campus/lawn/stepping_stone.glb", "campus/utsz_lawn_tufts.glb",
        ["UT_Lawn_SteppingStone"],
        ["stone", "lawn", "path"],
        "pipeline/campus/lawn/stepping_stone.py", "outputs/renders/campus/utsz_lawn_showcase.png",
        "嵌入式花岗岩草坪步石"
    ),
    # 4. Campus Flora (3)
    (
        "campus.flora.bougainvillea", "勒杜鹃花丛", "campus", "flora",
        "campus/flora/bougainvillea.glb", "campus/utsz_flora.glb",
        ["UT_Flora_Bougainvillea"],
        ["flower", "bougainvillea", "shenzhen"],
        "pipeline/campus/flora/bougainvillea.py", "outputs/renders/campus/utsz_flora_showcase.png",
        "深圳市花洋红勒杜鹃盛开花丛"
    ),
    (
        "campus.flora.flowerbed", "校园绣球花圃", "campus", "flora",
        "campus/flora/flowerbed.glb", "campus/utsz_flora.glb",
        ["UT_Flora_Flowerbed"],
        ["flower", "hydrangea", "flowerbed"],
        "pipeline/campus/flora/flowerbed.py", "outputs/renders/campus/utsz_flora_showcase.png",
        "多色绣球与景观花境组合簇"
    ),
    (
        "campus.flora.water_lily", "镜湖睡莲", "campus", "flora",
        "campus/flora/water_lily.glb", "campus/utsz_flora.glb",
        ["UT_Flora_WaterLily"],
        ["flower", "aquatic", "lily"],
        "pipeline/campus/flora/water_lily.py", "outputs/renders/campus/utsz_flora_showcase.png",
        "大沙河浅滩与镜湖浮叶睡莲"
    ),
    # 5. Campus Fish (3)
    (
        "campus.fish.koi_red_white", "红白锦鲤", "campus", "fish",
        "campus/fish/koi_red_white.glb", "campus/utsz_fish.glb",
        ["UT_Fish_KoiRedWhite"],
        ["fish", "koi", "aquatic", "animated"],
        "pipeline/campus/fish/koi_red_white.py", "outputs/renders/campus/utsz_fish_showcase.png",
        "体长 0.58 m 红白丹顶观赏锦鲤（支持 GPU 摆尾着色器）"
    ),
    (
        "campus.fish.koi_gold", "黄金锦鲤", "campus", "fish",
        "campus/fish/koi_gold.glb", "campus/utsz_fish.glb",
        ["UT_Fish_KoiGold"],
        ["fish", "koi", "aquatic", "animated"],
        "pipeline/campus/fish/koi_gold.py", "outputs/renders/campus/utsz_fish_showcase.png",
        "体长 0.52 m 亮金观赏锦鲤（支持 GPU 摆尾着色器）"
    ),
    (
        "campus.fish.silver_carp", "大沙河银鲤", "campus", "fish",
        "campus/fish/silver_carp.glb", "campus/utsz_fish.glb",
        ["UT_Fish_SilverCarp"],
        ["fish", "carp", "aquatic", "animated"],
        "pipeline/campus/fish/silver_carp.py", "outputs/renders/campus/utsz_fish_showcase.png",
        "体长 0.40 m 银白生态游鱼（支持 GPU 摆尾着色器）"
    ),
    # 6. Campus River Props (3)
    (
        "campus.river.bridge", "大沙河深墩拱桥", "campus", "river",
        "campus/river/bridge.glb", "campus/utsz_river_props.glb",
        ["UT_River_Bridge"],
        ["bridge", "river", "architecture"],
        "pipeline/campus/river/bridge.py", "outputs/renders/campus/utsz_river_bridge_showcase.png",
        "桥墩深扎至 -12.20 m 河床的大沙河石拱桥"
    ),
    (
        "campus.river.boardwalk", "亲水木栈道平台", "campus", "river",
        "campus/river/boardwalk.glb", "campus/utsz_river_props.glb",
        ["UT_River_Boardwalk"],
        ["boardwalk", "river", "wood"],
        "pipeline/campus/river/boardwalk.py", "outputs/renders/campus/utsz_river_bridge_showcase.png",
        "大沙河深桩亲水木栈道与护栏平台"
    ),
    (
        "campus.river.reed", "滨河芦苇丛", "campus", "river",
        "campus/river/reed.glb", "campus/utsz_river_props.glb",
        ["UT_River_Reed"],
        ["reed", "river", "foliage"],
        "pipeline/campus/river/reed.py", "outputs/renders/campus/utsz_river_bridge_showcase.png",
        "河岸浅滩湿生芦苇与香蒲丛"
    ),
    # 7. Campus Street Props (5)
    (
        "campus.street.bench", "校园木条长椅", "campus", "street",
        "campus/street/bench.glb", "campus/utsz_street_props.glb",
        ["UT_Prop_Bench"],
        ["street", "bench", "furniture"],
        "pipeline/campus/street/bench.py", "outputs/renders/campus/utsz_street_props_showcase.png",
        "铸铁支架实木人行道休闲长椅"
    ),
    (
        "campus.street.bin", "分类垃圾箱", "campus", "street",
        "campus/street/bin.glb", "campus/utsz_street_props.glb",
        ["UT_Prop_Bin"],
        ["street", "bin", "furniture"],
        "pipeline/campus/street/bin.py", "outputs/renders/campus/utsz_street_props_showcase.png",
        "校园人行道双桶分类垃圾箱"
    ),
    (
        "campus.street.bollard", "花岗岩阻车石球", "campus", "street",
        "campus/street/bollard.glb", "campus/utsz_street_props.glb",
        ["UT_Prop_Bollard"],
        ["street", "bollard", "granite"],
        "pipeline/campus/street/bollard.py", "outputs/renders/campus/utsz_street_props_showcase.png",
        "人行道口与广场边缘花岗岩阻车石球"
    ),
    (
        "campus.street.lamp", "校园双臂路灯", "campus", "street",
        "campus/street/lamp.glb", "campus/utsz_street_props.glb",
        ["UT_Prop_Lamp"],
        ["street", "lamp", "lighting"],
        "pipeline/campus/street/lamp.py", "outputs/renders/campus/utsz_street_props_showcase.png",
        "现代铝合金校园道路照明灯杆"
    ),
    (
        "campus.street.sign", "校园导视路牌", "campus", "street",
        "campus/street/sign.glb", "campus/utsz_street_props.glb",
        ["UT_Prop_Sign"],
        ["street", "sign", "wayfinding"],
        "pipeline/campus/street/sign.py", "outputs/renders/campus/utsz_street_props_showcase.png",
        "大学城绿道与路口导视指示牌"
    ),
    # 8. Mountain Summit (1)
    (
        "mountain.summit.plaza", "莲花山 106 m 山顶广场", "mountain", "summit",
        "mountain/summit/summit_plaza.glb", "mountain/lhs_summit.glb", None,
        ["mountain", "summit", "landmark", "plaza"],
        "pipeline/mountain/summit/summit_plaza.py", "outputs/renders/mountain/lhs_summit_showcase.png",
        "直径 48 m 放射状莲花花岗岩山顶广场、纪念基座雕塑、望远镜与旗杆"
    ),
    # 9. Mountain Architecture (3)
    (
        "mountain.architecture.pavilion_octagonal", "岭南翠瓦八角凉亭", "mountain", "architecture",
        "mountain/architecture/pavilion_octagonal.glb", "mountain/lhs_pavilions.glb",
        ["LHS_Pavilion_Octagonal"],
        ["mountain", "pavilion", "lingnan", "architecture"],
        "pipeline/mountain/architecture/pavilion_octagonal.py", "outputs/renders/mountain/lhs_pavilions_showcase.png",
        "重檐翡翠琉璃瓦岭南八角观景凉亭"
    ),
    (
        "mountain.architecture.gallery_corridor", "山腰杉木曲廊", "mountain", "architecture",
        "mountain/architecture/gallery_corridor.glb", "mountain/lhs_pavilions.glb",
        ["LHS_Gallery_Corridor"],
        ["mountain", "corridor", "lingnan", "architecture"],
        "pipeline/mountain/architecture/gallery_corridor.py", "outputs/renders/mountain/lhs_pavilions_showcase.png",
        "岭南坡顶休憩木廊架与美人靠"
    ),
    (
        "mountain.architecture.north_gate", "莲花山公园北门牌坊", "mountain", "architecture",
        "mountain/architecture/north_gate.glb", "mountain/lhs_pavilions.glb",
        ["LHS_North_Gate"],
        ["mountain", "gate", "landmark", "architecture"],
        "pipeline/mountain/architecture/north_gate.py", "outputs/renders/mountain/lhs_pavilions_showcase.png",
        "可穿飞花岗岩莲花山公园主入口牌坊门楼"
    ),
    # 10. Mountain Trails (4)
    (
        "mountain.trails.deck", "盘山悬挑观景台", "mountain", "trails",
        "mountain/trails/trail_deck.glb", "mountain/lhs_trail_props.glb",
        ["LHS_Trail_Deck"],
        ["mountain", "trail", "deck"],
        "pipeline/mountain/trails/trail_deck.py", "outputs/renders/mountain/lhs_trails_showcase.png",
        "盘山石阶沿途木石悬挑观景平台"
    ),
    (
        "mountain.trails.lamp", "山地庭院石灯", "mountain", "trails",
        "mountain/trails/trail_lamp.glb", "mountain/lhs_trail_props.glb",
        ["LHS_Trail_Lamp"],
        ["mountain", "trail", "lamp"],
        "pipeline/mountain/trails/trail_lamp.py", "outputs/renders/mountain/lhs_trails_showcase.png",
        "花岗岩底座盘山步道照明石灯"
    ),
    (
        "mountain.trails.milestone", "高程里程石碑", "mountain", "trails",
        "mountain/trails/trail_milestone.glb", "mountain/lhs_trail_props.glb",
        ["LHS_Trail_Milestone"],
        ["mountain", "trail", "milestone"],
        "pipeline/mountain/trails/trail_milestone.py", "outputs/renders/mountain/lhs_trails_showcase.png",
        "30/60/90/100 m 登山海拔指示石碑"
    ),
    (
        "mountain.trails.post", "步道石栏杆立柱", "mountain", "trails",
        "mountain/trails/trail_post.glb", "mountain/lhs_trail_props.glb",
        ["LHS_Trail_Post"],
        ["mountain", "trail", "post"],
        "pipeline/mountain/trails/trail_post.py", "outputs/renders/mountain/lhs_trails_showcase.png",
        "盘山石阶双侧护栏花岗岩立柱"
    ),
    # 11. Mountain Forest (4)
    (
        "mountain.forest.mountain_tree", "亚热带山地乔木", "mountain", "forest",
        "mountain/forest/mountain_tree.glb", "mountain/lhs_forest_assets.glb",
        ["LHS_Mountain_Tree_Trunk", "LHS_Mountain_Tree_Canopy"],
        ["mountain", "tree", "forest", "foliage"],
        "pipeline/mountain/forest/mountain_tree.py", "outputs/renders/mountain/lhs_forest_showcase.png",
        "莲花山坡面深绿阔叶乔木（独立树干与树冠）"
    ),
    (
        "mountain.forest.bamboo_clump", "岭南翠竹丛", "mountain", "forest",
        "mountain/forest/bamboo_clump.glb", "mountain/lhs_forest_assets.glb",
        ["LHS_Bamboo_Clump_Culms", "LHS_Bamboo_Clump_Leaves"],
        ["mountain", "bamboo", "forest", "foliage"],
        "pipeline/mountain/forest/bamboo_clump.py", "outputs/renders/mountain/lhs_forest_showcase.png",
        "多竿翠竹丛（独立竹竿与竹叶冠）"
    ),
    (
        "mountain.forest.fern_cluster", "林下蕨类丛", "mountain", "forest",
        "mountain/forest/fern_cluster.glb", "mountain/lhs_forest_assets.glb",
        ["LHS_Fern_Cluster"],
        ["mountain", "fern", "understory", "foliage"],
        "pipeline/mountain/forest/fern_cluster.py", "outputs/renders/mountain/lhs_forest_showcase.png",
        "阴湿林下放射状羽叶蕨类灌丛"
    ),
    (
        "mountain.forest.granite_outcrop", "苔藓花岗岩巨石", "mountain", "forest",
        "mountain/forest/granite_outcrop.glb", "mountain/lhs_forest_assets.glb",
        ["LHS_Granite_Outcrop"],
        ["mountain", "rock", "granite", "boulder"],
        "pipeline/mountain/forest/granite_outcrop.py", "outputs/renders/mountain/lhs_forest_showcase.png",
        "山坡自然风化覆苔花岗岩露头巨石"
    ),
    # 12. Mountain Kite Lawn (5)
    (
        "mountain.kitelawn.kite_delta", "三角特技彩鸢", "mountain", "kitelawn",
        "mountain/kitelawn/kite_delta.glb", "mountain/lhs_kitelawn.glb",
        ["LHS_Kite_Delta"],
        ["mountain", "kite", "animated"],
        "pipeline/mountain/kitelawn/kite_delta.py", "outputs/renders/mountain/lhs_kitelawn_showcase.png",
        "风筝草坪高空盘旋亮色三角彩鸢"
    ),
    (
        "mountain.kitelawn.kite_diamond", "经典菱形风筝", "mountain", "kitelawn",
        "mountain/kitelawn/kite_diamond.glb", "mountain/lhs_kitelawn.glb",
        ["LHS_Kite_Diamond"],
        ["mountain", "kite", "animated"],
        "pipeline/mountain/kitelawn/kite_diamond.py", "outputs/renders/mountain/lhs_kitelawn_showcase.png",
        "带飘带长尾的经典菱形风筝"
    ),
    (
        "mountain.kitelawn.kite_swallow", "沙燕传统风筝", "mountain", "kitelawn",
        "mountain/kitelawn/kite_swallow.glb", "mountain/lhs_kitelawn.glb",
        ["LHS_Kite_Swallow"],
        ["mountain", "kite", "animated"],
        "pipeline/mountain/kitelawn/kite_swallow.py", "outputs/renders/mountain/lhs_kitelawn_showcase.png",
        "传统双翼彩绘沙燕风筝"
    ),
    (
        "mountain.kitelawn.lawn_pergola", "勒杜鹃拱形花架", "mountain", "kitelawn",
        "mountain/kitelawn/lawn_pergola.glb", "mountain/lhs_kitelawn.glb",
        ["LHS_Lawn_Pergola"],
        ["mountain", "pergola", "bougainvillea", "architecture"],
        "pipeline/mountain/kitelawn/lawn_pergola.py", "outputs/renders/mountain/lhs_kitelawn_showcase.png",
        "覆满紫红勒杜鹃的草坪休憩花架廊"
    ),
    (
        "mountain.kitelawn.curved_bench", "草坪弧形景观长椅", "mountain", "kitelawn",
        "mountain/kitelawn/curved_bench.glb", "mountain/lhs_kitelawn.glb",
        ["LHS_Curved_Bench"],
        ["mountain", "bench", "furniture"],
        "pipeline/mountain/kitelawn/curved_bench.py", "outputs/renders/mountain/lhs_kitelawn_showcase.png",
        "风筝草坪环向防腐木石弧形长椅"
    ),
    # 13. Combat (2)
    (
        "combat.characters.commando", "战术突击队员", "combat", "characters",
        "combat/characters/commando.glb", "combat/utsz_commando.glb", None,
        ["combat", "character", "commando", "rigged"],
        "pipeline/combat/characters/commando.py", "outputs/renders/combat/utsz_commando_showcase.png",
        "关节分段美式战术突击队角色（身高 1.80 m，含右手武器挂点）"
    ),
    (
        "combat.weapons.ak47_combat", "AK-47 突击步枪", "combat", "weapons",
        "combat/weapons/ak47_combat.glb", "combat/cmd_ak47_combat.glb", None,
        ["combat", "weapon", "ak47", "rifle"],
        "pipeline/combat/weapons/ak47_combat.py", "outputs/renders/combat/cmd_ak47_showcase.png",
        "仓库完好 AK-47 轻量实战版（长 0.875 m，含枪口焰与抛壳锚点）"
    ),
]


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def collect_hierarchy(objs):
    out = set()
    stack = list(objs)
    while stack:
        o = stack.pop()
        if o in out:
            continue
        out.add(o)
        for ch in o.children:
            stack.append(ch)
    return out


def compute_glb_stats(glb_path: Path):
    """Parse binary glTF 2.0 JSON chunk for exact roots, meshes, triangles, and Y-up bbox."""
    with glb_path.open("rb") as f:
        magic, ver, _length = struct.unpack("<4sII", f.read(12))
        assert magic == b"glTF" and ver == 2, f"Invalid GLB: {glb_path}"
        clen, ctype = struct.unpack("<I4s", f.read(8))
        assert ctype == b"JSON"
        gltf = json.loads(f.read(clen))

    roots = []
    if gltf.get("scenes"):
        for idx in gltf["scenes"][0].get("nodes", []):
            roots.append(gltf["nodes"][idx].get("name", f"node_{idx}"))

    accessors = gltf.get("accessors", [])
    total_tris = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            mode = prim.get("mode", 4)
            if mode != 4:
                continue
            if "indices" in prim:
                total_tris += accessors[prim["indices"]]["count"] // 3
            elif "POSITION" in prim.get("attributes", {}):
                total_tris += accessors[prim["attributes"]["POSITION"]]["count"] // 3

    return {
        "bytes": glb_path.stat().st_size,
        "meshes": len(gltf.get("meshes", [])),
        "triangles": total_tris,
        "requiredNodes": roots,
        "animations": [a.get("name", f"clip_{i}") for i, a in enumerate(gltf.get("animations", []))],
    }


def measure_scene_bbox_yup(objs):
    """Measure exact Y-up bounding box from Blender Z-up objects (x, z, -y)."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    found_mesh = False
    for obj in objs:
        if obj.type != "MESH":
            continue
        found_mesh = True
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        mat = obj.matrix_world
        for v in mesh.vertices:
            wp = mat @ v.co
            # Blender Z-up -> glTF Y-up: (x, z, -y)
            gx, gy, gz = wp.x, wp.z, -wp.y
            if gx < min_x: min_x = gx
            if gy < min_y: min_y = gy
            if gz < min_z: min_z = gz
            if gx > max_x: max_x = gx
            if gy > max_y: max_y = gy
            if gz > max_z: max_z = gz
        eval_obj.to_mesh_clear()
    if not found_mesh:
        return {"w": 0.0, "h": 0.0, "d": 0.0, "minY": 0.0}
    return {
        "w": round(max_x - min_x, 3),
        "h": round(max_y - min_y, 3),
        "d": round(max_z - min_z, 3),
        "minY": round(min_y, 3),
    }


def main():
    # Group specs by source bundle to minimize redundant GLB imports
    by_source = {}
    for spec in ATOMIC_SPECS:
        by_source.setdefault(spec[5], []).append(spec)

    manifest_assets = {}
    legacy_bundles_to_clean = set()

    for src_rel, specs in by_source.items():
        src_path = ASSETS_DIR / src_rel
        if not src_path.exists():
            # Fallback: maybe already moved to single target path
            if len(specs) == 1 and (ASSETS_DIR / specs[0][4]).exists():
                src_path = ASSETS_DIR / specs[0][4]
            else:
                raise FileNotFoundError(f"Missing source GLB: {src_path}")

        clear_scene()
        bpy.ops.import_scene.gltf(filepath=str(src_path))

        for spec in specs:
            (
                asset_id, name_zh, cat, subcat, target_rel, _src_rel,
                root_names, tags, pipe_rel, showcase_rel, desc
            ) = spec
            target_path = ASSETS_DIR / target_rel
            target_path.parent.mkdir(parents=True, exist_ok=True)

            if root_names is None:
                # Single-entity GLB: preserve original binary bit-for-bit!
                if src_path.resolve() != target_path.resolve():
                    shutil.copy2(src_path, target_path)
                    legacy_bundles_to_clean.add(src_path)
                selected_objs = list(bpy.context.scene.objects)
            else:
                roots = []
                for rn in root_names:
                    obj = bpy.data.objects.get(rn)
                    if obj is None:
                        raise RuntimeError(f"[{asset_id}] Node '{rn}' not found in {src_path.name}")
                    roots.append(obj)
                selected_objs = list(collect_hierarchy(roots))

                bpy.ops.object.select_all(action="DESELECT")
                for o in selected_objs:
                    o.select_set(True)
                bpy.context.view_layer.objects.active = roots[0]

                bpy.ops.export_scene.gltf(
                    filepath=str(target_path),
                    export_format="GLB",
                    use_selection=True,
                    export_yup=True,
                    export_apply=False,
                    export_texcoords=True,
                    export_normals=True,
                    export_materials="EXPORT",
                    export_cameras=False,
                    export_lights=False,
                )
                legacy_bundles_to_clean.add(src_path)

            bbox = measure_scene_bbox_yup(selected_objs)
            gstats = compute_glb_stats(target_path)

            manifest_assets[asset_id] = {
                "id": asset_id,
                "name": name_zh,
                "category": cat,
                "subcategory": subcat,
                "path": target_rel,
                "url": f"./assets/{target_rel}",
                "bytes": gstats["bytes"],
                "meshes": gstats["meshes"],
                "triangles": gstats["triangles"],
                "bboxMeters": bbox,
                "requiredNodes": gstats["requiredNodes"],
                "animations": gstats["animations"],
                "tags": tags,
                "pipeline": pipe_rel,
                "showcase": showcase_rel,
                "description": desc,
            }
            print(
                f"  [OK] {asset_id:40s} -> {target_rel:44s} "
                f"{gstats['bytes']/1024:6.1f} KB  {gstats['triangles']:6d} tris  "
                f"{bbox['w']:.2f}x{bbox['h']:.2f}x{bbox['d']:.2f}m"
            )

    # Write manifest.json v2.0.0 in deterministic spec order
    ordered = {spec[0]: manifest_assets[spec[0]] for spec in ATOMIC_SPECS}
    manifest = {
        "schemaVersion": "2.0.0",
        "baseUrl": "./assets",
        "totalAssets": len(ordered),
        "categories": [
            {"id": "vehicles", "name": "载具与无人机", "subcategories": ["uav"]},
            {"id": "campus", "name": "深圳大学城生态", "subcategories": ["trees", "lawn", "flora", "fish", "river", "street"]},
            {"id": "mountain", "name": "莲花山 106 m 公园", "subcategories": ["summit", "architecture", "trails", "forest", "kitelawn"]},
            {"id": "combat", "name": "特战兵种与武器", "subcategories": ["characters", "weapons"]},
        ],
        "assets": ordered,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Remove superseded legacy monolithic bundle GLBs (keep vehicles/heavy_uav_h8.glb which was in-place)
    target_paths = {(ASSETS_DIR / spec[4]).resolve() for spec in ATOMIC_SPECS}
    removed = []
    for lp in sorted(legacy_bundles_to_clean):
        if lp.resolve() not in target_paths and lp.exists():
            lp.unlink()
            removed.append(str(lp.relative_to(ASSETS_DIR)))

    print(f"\n[DONE] Split complete: {len(ordered)} atomic GLBs written to manifest.json v2.0.0.")
    print(f"[CLEANED] Removed {len(removed)} legacy bundle GLBs: {removed}")


if __name__ == "__main__":
    main()
