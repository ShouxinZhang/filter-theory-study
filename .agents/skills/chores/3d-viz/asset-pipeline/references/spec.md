# L2 单物种原子 GLB 资产管线与 v3.0.0 分片注册表规范

## 原子粒度原则

- **单物种 / 单道具独立落盘**：拒绝将多个无关物种打成单一巨型 GLB；按 `assets/<domain>/<subcategory>/<species>.glb` 原子存放（例如 `assets/campus/trees/{banyan,flame,royal_palm,shrub}.glb`）。
- **多部件同物种保留子根节点**：同一物种若需区分材质或风动着色器（如树干 `*_Trunk` 与树冠 `*_Foliage`），保留在同一原子 GLB 内的独立根节点名，确保前端 `extractMeshPart` 与 `InstancedMesh` 零改动兼容。
- **跨引擎中立**：统一导出标准 glTF 2.0 二进制 `.glb`（`export_yup=True`），原点贴地（`minY ≈ 0.0 m`），同时兼容 Three.js 实时加载与 UE5 无损导入。

## 单资产自治分片目录（`items/<cat>/<slug>/`）与 `registry.json` v3.0.0

为杜绝高频资产 CRUD 导致总清单或宿主代码膨胀，Web 端实行**单资产分片自治 + 只读自动汇总索引**：

```text
<web-dir>/
├── items/
│   ├── _categories.json                # 分类元信息与顺序
│   └── <category>/<slug>/              # 单个资产的完整自治目录（CRUD 仅改此目录）
│       ├── asset.json                  # 声明元数据（schema: "viz3d.asset/3.0.0"）
│       ├── showcase.js                 # 可选：图鉴专属展陈入口（IShowcaseActor）
│       ├── playtest.js                 # 可选：试玩专属互动入口（IPlaytestActor）
│       └── composition.json            # 可选：子模型 DAG 依赖图
├── kits/importmap.json                 # 原生 ESM @viz3d/kit-* 映射清单
└── assets/
    ├── manifest.json                   # v2.0.0 底层 GLB 契约清单（向后兼容）
    └── registry.json                   # v3.0.0 只读生成总索引（绝不手改！）
```

### `asset.json`（`viz3d.asset/3.0.0`）字段契约

- **核心标识**：`schema`（`"viz3d.asset/3.0.0"`）、`id`（全局唯一点分 ID）、`name`、`category`、`subcategory`、`glb`（相对站点根 URL）、`path`（相对 `assets/` 路径）。
- **几何与契约**：`requiredNodes`、`animations`、`stats`（`bytes`/`meshes`/`triangles`/`bboxMeters`）、`render`（棚拍相机/材质/光照展示配置）、`capabilities`（能力徽章与推荐试玩配置）。
- **自动探测超链接 `entries`**：`{ showcase, playtest, composition }` 由 `build_registry.py --sync` 实时探测同目录是否存在 `showcase.js`、`playtest.js`、`composition.json` 自动回写，普通静态资产保持 `null`（宿主自动回退默认检视器）。

### `registry.json`（`viz3d.registry/3.0.0`）只读总表规范

- 顶层字段：`schema`（`"viz3d.registry/3.0.0"`）、`schemaVersion`（`"3.0.0"`）、`generatedAt`（UTC ISO-8601）、`readOnly: true`、`generator`、`totalAssets`、`categories`、`importmap`、`assets`（按确定性顺序排列的完整资产数组，每条附 `shard` 与 `entries`）。
- **零主文件 CRUD 铁律**：严禁手工编辑 `assets/registry.json`；任何单资产增删改仅操作对应 `items/<cat>/<slug>/` 目录，随后运行聚合命令刷新只读总表：

```bash
# 从旧 manifest.json 一次性初始化分片并生成 registry.json v3.0.0
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py registry \
  --web-dir <target-web> --bootstrap --sync

# 增改单资产 asset.json / showcase.js / playtest.js 后增量同步只读 registry.json
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py registry \
  --web-dir <target-web> --sync
```

## `manifest.json` v2.0.0 单一真相源校验

每份原子资产在 `assets/manifest.json` 中登记：`id`、`name`、`category`、`subcategory`、`path`、`url`、`bytes`、`meshes`、`triangles`、`bboxMeters`（`w/h/d/minY`）、`requiredNodes`、`animations`、`tags`、`pipeline`、`showcase`、`description`。

使用黑盒校验器确保清单、二进制 GLB 与离线脚本零漂移：

```bash
python3 .agents/skills/chores/3d-viz/scripts/viz3d.py sync \
  --manifest <web>/assets/manifest.json \
  --pipeline-dir <project>/pipeline \
  --renders-dir <project>/outputs/renders
```

## 双轨微调策略

- **批量参数化资产**：修改对应原子 `.py` 脚本并单独重跑（默认跳过 Cycles 全图，1–3 秒覆盖导出 `.glb`，传 `--render` 按需出图）。
- **主角模型局部精修**：可保留 `.blend` 工程文件，局部精修目标网格/材质后重新导出同名 `.glb`，保持 `requiredNodes` 不变即可前端零改动生效。
